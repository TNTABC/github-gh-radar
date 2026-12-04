"""gh-radar 本地服务

一份进程干三件事：
1. 把当前文件夹当网页根目录（localhost 打开，浏览器才允许跨域调用本机模型）；
2. /api/projects —— 服务端把 GitHub 搜索按 star 区间分段抓取，拼成 800+ 条，
   存磁盘缓存并定时刷新，浏览器只读本地，既快又不浪费 API 额度；
3. /api/news —— 抓取三个圈子的 RSS，解析后统一成 JSON 给前端用。

只监听 127.0.0.1。可选：把 GitHub Token 写进同目录 .github_token（或环境变量
GITHUB_TOKEN），匿名 60 次/小时会提升到 5000 次/小时。
"""

import json
import os
import html as htmlmod
import re
import socket
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(ROOT, ".cache")
HOST = "127.0.0.1"
PORTS = range(8899, 8911)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"

# 分段抓取：单次 search 最多 1000 条（第 11 页就 422），只能靠多个 star 区间拼接。
# 每段取 1 页 100 条，9 段 ≈ 800+ 条。
SEGMENTS = [
    "stars:>100000",
    "stars:50000..100000",
    "stars:20000..50000",
    "stars:10000..20000",
    "stars:5000..10000",
    "stars:2000..5000",
    "stars:1000..2000",
    "stars:500..1000",
]
RISING_Q = "created:>{} stars:>300"

# 新闻源：name 会显示在卡片上
NEWS_FEEDS = {
    "ai": [
        ("量子位", "https://www.qbitai.com/feed"),
        ("InfoQ 中文", "https://www.infoq.cn/feed"),
        ("Solidot", "https://www.solidot.org/index.rss"),
        ("TechCrunch", "https://techcrunch.com/feed/"),
    ],
    "game": [
        ("机核", "https://www.gcores.com/rss"),
        ("indienova", "https://indienova.com/feed/"),
        ("游研社", "https://www.yystv.cn/rss/feed"),
    ],
    "politics": [
        ("中新网·国内", "http://www.chinanews.com.cn/rss/china.xml"),
        ("中新网·国际", "http://www.chinanews.com.cn/rss/world.xml"),
    ],
}

PROJECT_TTL = 20 * 60      # 缓存 20 分钟
NEWS_TTL = 10 * 60
AUTO_REFRESH = 25 * 60     # 后台自动刷新的间隔

_lock = threading.Lock()
_projects = {"data": None, "ts": 0, "busy": False, "remaining": None, "error": None}
_news = {k: {"data": None, "ts": 0, "busy": False, "error": None} for k in NEWS_FEEDS}
_last_auto_refresh = 0
STOP = threading.Event()      # 桌面版关窗时会置位，让后台线程尽快收手


# ---------------------------------------------------------------- 工具

def log(msg):
    try:
        print(msg, flush=True)
    except Exception:
        pass


def ensure_cache_dir():
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
    except Exception:
        pass


def cache_path(name):
    return os.path.join(CACHE_DIR, name)


def read_json(name, default=None):
    try:
        with open(cache_path(name), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(name, obj):
    ensure_cache_dir()
    tmp = cache_path(name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, cache_path(name))
    except Exception as exc:
        log(f"[gh-radar] 写缓存失败 {name}: {exc}")


def iso_now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def github_token():
    for key in ("GITHUB_TOKEN", "GH_TOKEN"):
        v = os.environ.get(key)
        if v:
            return v.strip()
    p = os.path.join(ROOT, ".github_token")
    try:
        with open(p, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def http_get(url, timeout=25, headers=None, tries=2):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    last = None
    for _ in range(tries):
        try:
            with urlopen(Request(url, headers=h), timeout=timeout) as r:
                return r.read(), dict(r.headers)
        except (HTTPError, URLError, socket.timeout, OSError) as exc:
            last = exc
            time.sleep(0.6)
    raise last


# ---------------------------------------------------------------- GitHub 项目

def slim(r, tab):
    return {
        "name": r.get("full_name") or "",
        "url": r.get("html_url") or "",
        "desc": (r.get("description") or "").strip(),
        "stars": r.get("stargazers_count") or 0,
        "forks": r.get("forks_count") or 0,
        "lang": r.get("language") or "",
        "topics": (r.get("topics") or [])[:5],
        "updated": r.get("updated_at") or "",
        "created": r.get("created_at") or "",
        "tab": tab,
    }


def gh_search(q, sort="stars"):
    """返回 (items, remaining, reset_ts)。失败抛异常。

    注意：搜索接口的限流和核心接口不是一回事——匿名时是「每分钟 10 次」，
    所以 remaining 只有 0~10，不能用核心接口那套「60 次/小时」的阈值来判断。
    """
    url = ("https://api.github.com/search/repositories?q=" + q.replace(" ", "%20")
           + f"&sort={sort}&order=desc&per_page=100&page=1")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": UA}
    tok = github_token()
    if tok:
        headers["Authorization"] = "Bearer " + tok
    raw, hdrs = http_get(url, timeout=25, headers=headers)
    j = json.loads(raw.decode("utf-8"))
    lower = {k.lower(): v for k, v in hdrs.items()}
    remain = lower.get("x-ratelimit-remaining")
    reset = lower.get("x-ratelimit-reset")
    try:
        reset = float(reset)
    except (TypeError, ValueError):
        reset = 0.0
    return j.get("items") or [], remain, reset


_gh_gate = threading.Lock()
_gh_last_call = [0.0]


def gh_throttle():
    """匿名搜索接口是「每分钟 10 次」，9 个分段一起打会被拒。
    这里给请求起点排队：没 Token 时每次至少隔 6.2 秒，一轮聚合约 55 秒，一次过；有 Token 就不限。"""
    if github_token():
        return
    with _gh_gate:
        wait = 6.2 - (time.time() - _gh_last_call[0])
        if wait > 0:
            time.sleep(wait)
        _gh_last_call[0] = time.time()


def build_projects(force=False):
    """分段并发抓取，合并去重。"""
    with _lock:
        if _projects["busy"]:
            return
        _projects["busy"] = True
    started = time.time()
    try:
        since = (datetime.now(timezone.utc).timestamp() - 180 * 86400)
        since_date = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%d")
        jobs = [(q, "top") for q in SEGMENTS] + [(RISING_Q.format(since_date), "rising")]

        results, error, remaining = [], None, None

        def run(job):
            q, tab = job
            last = None
            for attempt in range(3):
                try:
                    gh_throttle()
                    items, rem, reset = gh_search(q)
                    return tab, items, rem, None
                except HTTPError as exc:
                    body = ""
                    try:
                        body = exc.read().decode("utf-8", "ignore")[:160]
                    except Exception:
                        pass
                    last = f"HTTP {exc.code} {body}"
                    # 撞上「每分钟 10 次」：等到额度重置再重试，而不是直接放弃
                    if exc.code in (403, 429) and attempt < 2:
                        try:
                            wait = float(exc.headers.get("X-RateLimit-Reset") or 0) - time.time()
                        except Exception:
                            wait = 0
                        if wait <= 0:
                            wait = 20 * (attempt + 1)
                        time.sleep(min(max(wait, 4), 75) + 1)
                        continue
                    return tab, [], None, last
                except Exception as exc:
                    return tab, [], None, f"{type(exc).__name__}: {exc}"
            return tab, [], None, last

        with ThreadPoolExecutor(max_workers=4) as pool:
            for tab, items, rem, err in pool.map(run, jobs):
                if rem is not None and remaining is None:
                    remaining = rem
                if err and not error:
                    error = err
                for r in items:
                    results.append(slim(r, tab))

        seen, merged = set(), []
        for r in results:                      # top 在前，rising 补充新面孔
            if not r["name"] or r["name"] in seen:
                continue
            seen.add(r["name"])
            merged.append(r)

        if not merged:
            raise RuntimeError(error or "全部查询都失败了")

        # 有分段失手时，把上一次的结果并回来：宁可多留几条旧的，也别让榜单突然缩水
        if error:
            with _lock:
                prev = _projects["data"] or read_json("projects.json")
            if prev and prev.get("items"):
                for r in prev["items"]:
                    if r["name"] and r["name"] not in seen:
                        seen.add(r["name"])
                        merged.append(r)

        counts = {"top": sum(1 for r in merged if r["tab"] == "top"),
                  "rising": sum(1 for r in merged if r["tab"] == "rising")}
        payload = {
            "generated": iso_now(),
            "items": merged,
            "counts": counts,
            "remaining": remaining,
            "requested": len(jobs),
            "ok_count": sum(1 for r in merged),
            "took": round(time.time() - started, 1),
        }
        write_json("projects.json", payload)
        with _lock:
            _projects["data"] = payload
            _projects["ts"] = time.time()
            _projects["remaining"] = remaining
            _projects["error"] = error
        log(f"[gh-radar] 项目已更新：{len(merged)} 条（top {counts['top']} / 新星 {counts['rising']}），"
            f"耗时 {payload['took']}s，剩余额度 {remaining}" + (f"，部分失败：{error}" if error else ""))
    except Exception as exc:
        with _lock:
            _projects["error"] = str(exc)
        log(f"[gh-radar] 抓取项目失败：{exc}")
    finally:
        with _lock:
            _projects["busy"] = False


def get_projects(force=False, max_age=PROJECT_TTL):
    now = time.time()
    with _lock:
        data, ts, busy = _projects["data"], _projects["ts"], _projects["busy"]
    if data is None:
        disk = read_json("projects.json")
        if disk and disk.get("items"):
            with _lock:
                _projects["data"] = disk
                _projects["ts"] = os.path.getmtime(cache_path("projects.json"))
            data = disk
            ts = _projects["ts"]
    if force or data is None or (now - ts) > max_age:
        if not busy:
            build_projects(force)
        with _lock:
            data = _projects["data"] or data
            ts = _projects["ts"] or ts
    if not data:
        return {"ok": False, "warming": _projects["busy"],
                "error": _projects["error"] or "暂无数据", "items": []}
    fresh = (time.time() - ts) < max_age
    return {
        "ok": True,
        "generated": data.get("generated"),
        "items": data.get("items", []),
        "counts": data.get("counts", {}),
        "remaining": data.get("remaining"),
        "cached": not fresh,
        "stale": (time.time() - ts) > 3 * 3600,
        "error": _projects["error"],
        "age_sec": int(time.time() - ts),
    }


# ---------------------------------------------------------------- Gitee 项目
# Gitee 的仓库搜索必须带私人令牌（匿名返回空数组），官网探索页还会弹验证码，
# 所以这里只走官方 API + 令牌，并代理掉跨域；没令牌就明确告诉前端去设置里填。

GITEE_SEEDS = [
    "后台管理系统", "微信小程序", "springboot", "vue", "python",
    "android", "linux", "rust", "人工智能", "docker",
]
GITEE_TTL = 6 * 3600
_gitee = {"data": None, "ts": 0, "busy": False, "error": None}


def gitee_token():
    for key in ("GITEE_TOKEN", "GITEE_ACCESS_TOKEN"):
        v = os.environ.get(key)
        if v:
            return v.strip()
    try:
        with open(os.path.join(ROOT, ".gitee_token"), "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def gitee_search(q, per_page=50):
    tok = gitee_token()
    if not tok:
        raise RuntimeError("NO_TOKEN")
    from urllib.parse import quote
    url = ("https://gitee.com/api/v5/search/repositories?q=" + quote(q)
           + f"&sort=stars_count&order=desc&per_page={per_page}&page=1"
           + "&access_token=" + quote(tok))
    raw, _ = http_get(url, timeout=25)
    j = json.loads(raw.decode("utf-8"))
    if not isinstance(j, list):
        raise RuntimeError(str(j)[:120])
    return j


def slim_ge(r, tab):
    url = (r.get("html_url") or "").strip()
    if url.endswith(".git"):
        url = url[:-4]
    topics = r.get("topics") or []
    if isinstance(topics, str):
        topics = [topics]
    if r.get("gvp"):
        topics = list(topics) + ["GVP"]
    return {
        "name": r.get("full_name") or "",
        "url": url,
        "desc": (r.get("description") or "").strip(),
        "stars": r.get("stargazers_count") or 0,
        "forks": r.get("forks_count") or 0,
        "lang": r.get("language") or "",
        "topics": list(topics)[:5],
        "updated": r.get("updated_at") or "",
        "created": r.get("created_at") or "",
        "tab": tab,
        "src": "gitee",
    }


def build_gitee(force=False):
    with _lock:
        if _gitee["busy"]:
            return
        _gitee["busy"] = True
    started = time.time()
    try:
        if not gitee_token():
            raise RuntimeError("还没有填 Gitee 私人令牌")
        results, error = [], None

        def run(q):
            try:
                return gitee_search(q)
            except Exception as exc:
                return exc

        with ThreadPoolExecutor(max_workers=4) as pool:
            for q, got in zip(GITEE_SEEDS, pool.map(run, GITEE_SEEDS)):
                if isinstance(got, Exception):
                    error = error or f"{q}: {got}"
                    continue
                results.extend(got)

        seen, merged = set(), []
        for r in results:
            name = r.get("full_name")
            if not name or name in seen:
                continue
            seen.add(name)
            merged.append(r)

        if not merged:
            raise RuntimeError(error or "Gitee 没有返回任何项目")

        top = sorted(merged, key=lambda x: x.get("stargazers_count") or 0, reverse=True)[:400]
        items = [slim_ge(r, "top") for r in top]
        # 新星：一年内建仓、star 还不多但已经有人用
        cutoff = time.time() - 400 * 86400
        fresh = []
        for r in merged:
            try:
                created = datetime.fromisoformat((r.get("created_at") or "")[:19]).timestamp()
            except Exception:
                continue
            if created < cutoff:
                continue
            fresh.append(r)
        fresh.sort(key=lambda x: (x.get("created_at") or ""), reverse=True)
        items += [slim_ge(r, "rising") for r in fresh[:120]]

        payload = {
            "generated": iso_now(),
            "items": items,
            "counts": {"top": len(top), "rising": len(fresh[:120])},
            "took": round(time.time() - started, 1),
            "error": error,
        }
        write_json("gitee.json", payload)
        with _lock:
            _gitee["data"] = payload
            _gitee["ts"] = time.time()
            _gitee["error"] = error
        log(f"[gh-radar] Gitee 已更新：{len(items)} 条，耗时 {payload['took']}s"
            + (f"，部分失败：{error}" if error else ""))
    except Exception as exc:
        with _lock:
            _gitee["error"] = str(exc)
        log(f"[gh-radar] 抓取 Gitee 失败：{exc}")
    finally:
        with _lock:
            _gitee["busy"] = False


def get_gitee(force=False, max_age=GITEE_TTL):
    now = time.time()
    with _lock:
        data, ts, busy = _gitee["data"], _gitee["ts"], _gitee["busy"]
    if data is None:
        disk = read_json("gitee.json")
        if disk and disk.get("items"):
            data = disk
            ts = os.path.getmtime(cache_path("gitee.json"))
            with _lock:
                _gitee["data"] = disk
                _gitee["ts"] = ts
    if not gitee_token():
        return {"ok": False, "need_token": True, "error": "Gitee 搜索需要私人令牌", "items": []}
    if force or data is None or (now - ts) > max_age:
        if not busy:
            build_gitee(force)
        with _lock:
            data = _gitee["data"] or data
            ts = _gitee["ts"] or ts
    if not data:
        return {"ok": False, "warming": _gitee["busy"], "need_token": False,
                "error": _gitee["error"] or "暂无数据", "items": []}
    return {
        "ok": True,
        "src": "gitee",
        "generated": data.get("generated"),
        "items": data.get("items", []),
        "counts": data.get("counts", {}),
        "cached": (time.time() - ts) > max_age,
        "error": _gitee["error"],
        "age_sec": int(time.time() - ts),
    }


# ---------------------------------------------------------------- RSS 新闻

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"[\s\u3000]+")


def plain(html, limit=150):
    """HTML 片段 → 纯文本。顺序很关键：先反转义再去标签，否则 &lt;div&gt; 会漏出来。"""
    if not html:
        return ""
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    t = re.sub(r"(?is)<br\s*/?>", " ", t)
    t = htmlmod.unescape(t)         # 实体统一交给标准库，&#038; &#8216; 这类才不会漏
    t = TAG_RE.sub(" ", t)          # 反转义后可能又冒出标签，这里再清一次
    t = SPACE_RE.sub(" ", t).strip()
    # 去掉「中新网/中新社XX月XX日电 (记者 xxx)」这类电头，摘要更好读
    t = re.sub(r"^\s*中新(?:网|社)[^。]{0,14}?电\s*(?:\([^)）]*\))?\s*", "", t)
    return t[:limit]


def pick(block, tag):
    """取 <tag>…</tag> 或 <tag attr='…'/> 的内容（宽松，兼容 CDATA）。"""
    m = re.search(rf"(?is)<{tag}[^>]*>(.*?)</{tag}>", block)
    if m:
        return m.group(1).strip()
    return ""


def pick_link(block):
    m = re.search(r"(?is)<link[^>]*href=[\"']([^\"']+)[\"']", block)   # Atom
    if m:
        return m.group(1).strip()
    m = re.search(r"(?is)<link[^>]*>(.*?)</link>", block)              # RSS 2.0
    if m:
        return m.group(1).strip()
    return ""


def strip_cdata(s):
    s = s.strip()
    if s.startswith("<![CDATA[") and s.endswith("]]>"):
        s = s[9:-3]
    return s.strip()


def parse_time(s):
    s = strip_cdata(s or "").strip()
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[:len(fmt) + 8], fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def parse_feed(xml_text, source):
    """不依赖 XML 解析器：很多中文站点的 feed 并不严格合法，正则更耐操。"""
    out = []
    now_ts = datetime.now(timezone.utc).timestamp()
    blocks = re.findall(r"(?is)<item\b.*?</item>", xml_text) or \
             re.findall(r"(?is)<entry\b.*?</entry>", xml_text)
    for b in blocks:
        title = plain(strip_cdata(pick(b, "title")), 160)
        if not title:
            continue
        url = pick_link(b)
        if not url:
            continue
        when = parse_time(pick(b, "pubDate") or pick(b, "published")
                          or pick(b, "updated") or pick(b, "dc:date"))
        summ = plain(pick(b, "description") or pick(b, "summary")
                     or pick(b, "content:encoded") or pick(b, "content"), 150)
        if summ and summ[:20] == title[:20]:
            summ = summ[len(title):].strip() or ""
        # 有些源（InfoQ）的 description 只有一句“点击查看原文”，没有信息量，直接丢掉
        if len(summ) < 8 or any(k in summ for k in ("点击查看原文", "阅读全文", "查看全文", "原文链接")):
            summ = ""

        ts = when.timestamp() if when else 0
        # 少数源把本地时间当 GMT 发，会算到未来；钳到当前时间，免得显示“未来发布的新闻”
        if ts > now_ts + 600:
            ts = now_ts
        out.append({
            "title": title,
            "url": url,
            "source": source,
            "time": datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else "",
            "ts": ts,
            "summary": summ,
        })
    return out


def build_news(cat):
    feeds = NEWS_FEEDS.get(cat)
    if not feeds:
        return
    with _lock:
        if _news[cat]["busy"]:
            return
        _news[cat]["busy"] = True
    try:
        items, errors = [], []

        def run(feed):
            name, url = feed
            try:
                raw, _ = http_get(url, timeout=20, headers={"Accept": "application/rss+xml,application/xml,text/xml,*/*"})
                txt = raw.decode("utf-8", "ignore")
                if "<item" not in txt.lower() and "<entry" not in txt.lower():
                    return [], f"{name}: 不是 RSS"
                return parse_feed(txt, name), None
            except HTTPError as exc:
                return [], f"{name}: HTTP {exc.code}"
            except Exception as exc:
                return [], f"{name}: {type(exc).__name__} {exc}"

        # 串行抓：同域并发容易被反爬挡（中新网就是这样），源不多，串行慢不了多少
        for feed in feeds:
            got, err = run(feed)
            items.extend(got)
            if err:
                errors.append(err)

        seen, merged = set(), []
        per_source = {}
        for it in sorted(items, key=lambda x: x["ts"], reverse=True):
            key = it["title"][:40]
            if key in seen:
                continue
            # 单个来源最多 18 条，免得多产号把整页刷满
            src = it["source"]
            if per_source.get(src, 0) >= 18:
                continue
            seen.add(key)
            per_source[src] = per_source.get(src, 0) + 1
            it.pop("ts", None)
            merged.append(it)

        # 全部源都失手时（常见于被临时反爬），不要用空结果覆盖上一次的好数据
        if not merged:
            with _lock:
                prev = _news[cat]["data"] or read_json(f"news-{cat}.json")
            if prev and prev.get("items"):
                with _lock:
                    _news[cat]["error"] = "; ".join(errors) or "抓取为空，沿用上次结果"
                log(f"[gh-radar] 资讯[{cat}]本次全败，沿用上次 {len(prev['items'])} 条：{errors}")
                return

        payload = {"generated": iso_now(), "cat": cat, "items": merged[:60],
                   "errors": errors, "feeds": len(feeds)}
        write_json(f"news-{cat}.json", payload)
        with _lock:
            _news[cat]["data"] = payload
            _news[cat]["ts"] = time.time()
            _news[cat]["error"] = "; ".join(errors) or None
        log(f"[gh-radar] 资讯[{cat}]已更新：{len(merged)} 条" + (f"，失败：{errors}" if errors else ""))
    except Exception as exc:
        with _lock:
            _news[cat]["error"] = str(exc)
        log(f"[gh-radar] 抓取资讯[{cat}]失败：{exc}")
    finally:
        with _lock:
            _news[cat]["busy"] = False


def get_news(cat, force=False, max_age=NEWS_TTL):
    feeds = NEWS_FEEDS.get(cat)
    if not feeds:
        return {"ok": False, "error": "未知分类", "items": []}
    now = time.time()
    with _lock:
        data, ts, busy = _news[cat]["data"], _news[cat]["ts"], _news[cat]["busy"]
    if data is None:
        disk = read_json(f"news-{cat}.json")
        if disk and disk.get("items"):
            with _lock:
                _news[cat]["data"] = disk
                _news[cat]["ts"] = os.path.getmtime(cache_path(f"news-{cat}.json"))
            data, ts = disk, _news[cat]["ts"]
    if force or data is None or (now - ts) > max_age:
        if not busy:
            build_news(cat)
        with _lock:
            data = _news[cat]["data"] or data
            ts = _news[cat]["ts"] or ts
    if not data:
        return {"ok": False, "error": _news[cat]["error"] or "暂无数据", "items": []}
    return {"ok": True, "cat": cat, "generated": data.get("generated"),
            "items": data.get("items", []), "errors": data.get("errors", []),
            "age_sec": int(time.time() - ts),
            "cached": (time.time() - ts) > max_age}


# ---------------------------------------------------------------- 后台
def auto_loop():
    """启动后预热，之后定时刷新项目与资讯，让页面永远是新的。"""
    global _last_auto_refresh
    time.sleep(1.5)
    try:
        get_projects()
    except Exception:
        pass
    if gitee_token():
        try:
            get_gitee()
        except Exception:
            pass
    for cat in NEWS_FEEDS:
        try:
            get_news(cat)
        except Exception:
            pass
    while not STOP.wait(60):
        try:
            with _lock:
                remain = _projects["remaining"]
            low_quota = remain is not None and str(remain).isdigit() and int(remain) <= 1 \
                and (time.time() - _projects["ts"]) < 3600
            # 填了 Token 额度充足，可以刷得更勤（10 分钟）；匿名就放慢到 25 分钟
            interval = 10 * 60 if github_token() else AUTO_REFRESH
            if time.time() - _last_auto_refresh > interval and not low_quota:
                _last_auto_refresh = time.time()
                threading.Thread(target=build_projects, daemon=True).start()
            for cat in NEWS_FEEDS:
                get_news(cat)
            if gitee_token():
                try:
                    get_gitee()
                except Exception:
                    pass
        except Exception:
            pass


# ---------------------------------------------------------------- HTTP
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def json_out(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        force = qs.get("force", ["0"])[0] in ("1", "true", "yes")

        if u.path == "/api/projects":
            try:
                age = int(qs.get("max_age", ["0"])[0] or 0)
            except ValueError:
                age = 0
            data = get_projects(force=force, max_age=age if age > 0 else PROJECT_TTL)
            return self.json_out(data)

        if u.path == "/api/gitee/projects":
            return self.json_out(get_gitee(force=force))

        if u.path == "/api/news":
            cat = qs.get("cat", ["ai"])[0]
            return self.json_out(get_news(cat, force=force))

        if u.path == "/api/status":
            with _lock:
                return self.json_out({
                    "ok": True,
                    "projects": {"ts": _projects["ts"], "count": len((_projects["data"] or {}).get("items", [])),
                                 "busy": _projects["busy"], "remaining": _projects["remaining"],
                                 "error": _projects["error"]},
                    "news": {k: {"ts": v["ts"], "error": v["error"],
                                 "count": len((v["data"] or {}).get("items", []))} for k, v in _news.items()},
                    "token": bool(github_token()),
                    "gitee_token": bool(gitee_token()),
                    "gitee": {"ts": _gitee["ts"], "busy": _gitee["busy"],
                              "count": len((_gitee["data"] or {}).get("items", [])),
                              "error": _gitee["error"]},
                })

        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/token":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                if "gitee" in body:
                    gtok = (body.get("gitee") or "").strip()
                    path = os.path.join(ROOT, ".gitee_token")
                    if gtok:
                        with open(path, "w", encoding="utf-8") as f:
                            f.write(gtok)
                        with _lock:
                            _gitee["data"] = None
                            _gitee["ts"] = 0
                    else:
                        try:
                            os.remove(path)
                        except OSError:
                            pass
                    return self.json_out({"ok": True, "has_gitee": bool(gtok)})
                tok = (body.get("token") or "").strip()
                if tok:
                    with open(os.path.join(ROOT, ".github_token"), "w", encoding="utf-8") as f:
                        f.write(tok)
                else:
                    try:
                        os.remove(os.path.join(ROOT, ".github_token"))
                    except OSError:
                        pass
                return self.json_out({"ok": True, "has_token": bool(tok)})
            except Exception as exc:
                return self.json_out({"ok": False, "error": str(exc)}, 400)
        return self.json_out({"ok": False, "error": "not found"}, 404)


def pick_port():
    for port in PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, port))
            except OSError:
                continue
            return port
    return None


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass

    port = pick_port()
    if port is None:
        log("[gh-radar] 8899-8910 端口都被占用了，请关掉占用的程序后重试。")
        input("按回车退出...")
        return 1

    url = f"http://{HOST}:{port}/index.html"
    try:
        httpd = ThreadingHTTPServer((HOST, port), Handler)
        httpd.daemon_threads = True
    except OSError as exc:
        log(f"[gh-radar] 启动失败：{exc}")
        input("按回车退出...")
        return 1

    log(f"[gh-radar] 已启动：{url}")
    log("[gh-radar] 翻译默认用内置词表 + 在线接口；想更准可在界面左下角设置里接 Ollama / 云端接口。")
    log("[gh-radar] 项目数据由本服务后台抓取并缓存，可在页面里点击刷新。")
    log("[gh-radar] 这个窗口别关；关掉它就停止服务（页面本身已经加载好，可以继续看）。")
    log("")

    threading.Thread(target=auto_loop, daemon=True).start()

    if os.environ.get("GHRADAR_NO_OPEN") != "1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log("\n[gh-radar] 已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
