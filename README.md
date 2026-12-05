# GH 雷达

**一个跑在自己电脑上的 GitHub 项目雷达。** 把 GitHub 搜索按 star 区间分段抓取，在本地聚合成 800+ 个项目的榜单——中文简介、四维筛选、跨榜搜索、收藏。不装模型、不用账号、不传任何数据。

<sub>GH Radar — a local-first GitHub project radar. 800+ repos with Chinese descriptions, filters, search and favorites. No account, no model weights, no data uploaded. MIT.</sub>

| ⬇ **[下载 v1.2.0（zip）](https://github.com/TNTABC/github-gh-radar/releases/download/v1.2.0/gh-radar-v1.2.0.zip)** | ▶ **[30 秒跑起来](#30-秒跑起来)** | ✎ **[想改点什么](#想改点什么)** |
| :---: | :---: | :---: |

<sub>点按钮直接下 zip（不到 1 MB），不用再在页面里找 Download。下不动或者只想拿源码，还有三条路：[Release 页面](https://github.com/TNTABC/github-gh-radar/releases)里同名附件、仓库首页 **Code → Download ZIP**、`git clone https://github.com/TNTABC/github-gh-radar.git`。</sub>

<sub>国内网络访问 GitHub 慢的话，走 [Gitee 镜像](https://gitee.com/WSTNT/gh-project-radar)，点「克隆/下载」→ 下载 ZIP，内容一样。</sub>

解压后**文件夹里只有一个启动器：双击 `START-HERE.cmd`**，出来就是一个独立窗口，本地服务聚合 800+ 条。已经开着一个时再双击，只会把那个窗口叫到前面，不会开第二个。

没装 Python 也能直接双击 `index.html`：先铺 120 条离线快照，联网后浏览器自己分段抓 700 条左右（页面顶部有一行提示说明两者差别）。

![界面预览](preview.png)

> **仓库里不含任何模型文件**，整包不到 1 MB（大半是预览图和图标），拷到 U 盘、发微信都能带走。

---

## 30 秒跑起来

| 方式 | 需要什么 | 你会得到 |
| --- | --- | --- |
| 双击 **`START-HERE.cmd`**（推荐） | Python 3.9+；想开原生窗口再装 `pywebview` | 独立窗口、无地址栏、800+ 项目 |
| 直接双击 **`index.html`** | 只要浏览器 | 页面可用、直连 GitHub 抓 700 条左右、在线翻译可用；受匿名搜索限额影响，不如本地服务稳 |
| `python server.py` 后打开 `http://127.0.0.1:8899` | Python 3.9+ | 和第一种一样，只是开在浏览器标签里 |

macOS / Linux 用 `python3 server.py`，然后访问 `http://127.0.0.1:8899`。

想装原生窗口（可选，Windows 10/11 自带 WebView2）：

```bash
pip install pywebview
```

不装也能跑：`app.py` 会自动退回 Edge / Chrome 的「应用窗口」模式，同样是独立窗口、无地址栏。

---

## 它有什么

**榜单**
- 总榜 / 新星 / 全部 / 收藏 四个榜单，每页 60 条（20 排 × 3 列），底部数字翻页；
- 数据由本地服务定时刷新（默认 25 分钟），也可手动「刷新」。

**筛选**
四个玻璃下拉：语言 / 平台 / 类型 / 排序（Star、Fork、最近更新、**最新发布**）。
平台和类型是按「名字 + 简介 + topics + 主语言」推断的，用来快速收窄，不是权威标注。

**搜索**
跨全部榜单搜索，空格分词、多词同时满足，命中项目名 / 作者 / topics / 简介 / 已译中文 / 语言，
按命中位置打分排序、命中的字高亮；中文查询会尝试翻译成英文关键词再搜。

**详情**
点卡片右下角「详情」：中文译文 + 英文原文、全部 topics、STAR / FORK / 创建 / 更新 / 平台 / 类型，
底部 `打开仓库`、`Releases`、`复制 clone 命令`、`收藏`。

**数据源**
标题里的 `Hub` 是可点的，能在 `Hub`（GitHub）和 `EE`（Gitee）之间切换，整页数据跟着换。
Gitee 没有公开榜单接口，必须填自己的私人令牌（设置里贴，抓一次缓存 6 小时）。

**外观**
磨砂玻璃 + 米白暖棕（深色是暖黑），右上角切换；切换视图时有一小段圆环 + 卡片扩散的过渡，
`prefers-reduced-motion` 下自动关掉。

**快捷键**：`/` 聚焦搜索，`Esc` 关闭弹层。

---

## 翻译：默认不装模型

卡片上的英文简介显示中文，按三层依次尝试：

| 顺序 | 来源 | 说明 |
| --- | --- | --- |
| 1 | 内置词表 `zh-cache.js` | 122 条常见项目，打开瞬间就是中文，零成本 |
| 2 | **你自己配的模型** | 本机 Ollama 或任何 OpenAI 兼容接口（OpenAI / DeepSeek / 硅基流动 / LM Studio / vLLM…） |
| 3 | MyMemory 在线接口 | 免费、免注册，额度约 5000 字符/天，量大容易被限 |

**默认档位是「不用模型」**，也就是第 1 + 3 层，装好就能用，不需要任何前置条件。
翻译结果缓存在浏览器 localStorage，翻过一次就永久命中（超过 3200 条自动裁掉最旧的）。

### 接本机 Ollama（可选，最省钱）

```bash
# 1. 装 Ollama：https://ollama.com
# 2. 拉一个小模型（3~8B 足够翻译）
ollama pull qwen3:8b
```

打开界面 → 左下角 ⚙ → 翻译模型 → 类型选 `Ollama` → 点 `↻` 读出模型 → 选中 → 点「测试」。
成功会在按钮右边显示一句试翻结果。

### 接云接口（可选，最省事）

类型选 `OpenAI 兼容接口`，地址填服务的 `/v1`（如 `https://api.deepseek.com/v1`），
模型填 `deepseek-chat`，密钥填自己的 key。密钥只存在本机 localStorage，不会发到别处。

> 小细节：Ollama 请求会带 `think: false`（关掉推理模型的思考过程）和 `keep_alive: 30m`（避免反复冷启动）；
> 一批几条按类型自适应（Ollama 4 条、云接口 8 条），模型返回段数对不上会自动拆成单条重译；
> 模型把英文原样吐回来时不会写进缓存，否则那张卡就永远不翻了。

---

## 数据从哪来、会不会撞限额

一次聚合要打 9 次 GitHub **搜索**接口（8 段 star 区间 + 新星榜），而搜索接口的限额和普通接口不是一套：

| 接口 | 匿名 | 填 Token |
| --- | --- | --- |
| 搜索 `/search/repositories` | 每分钟 10 次 | 每分钟 30 次 |
| 普通接口 | 每小时 60 次 | 每小时 5000 次 |

所以没 Token 时服务端给请求排队（每次至少隔 6.2 秒，一轮约 55 秒），填了 Token 就不排队。
撞上限流会按响应里的重置时间等待重试，不会把半截结果写进缓存。

抓到的结果写在 `.cache/projects.json`，删掉就会重新抓。

**离线兜底**：连不上时页面显示 `snapshot.js` 里的 120 个真实项目快照。

---

## 目录结构

```
github-gh-radar/
├─ START-HERE.cmd         唯一的启动器：双击就开窗口（找 pythonw → python → py → 开网页兜底）
├─ app.py                桌面窗口：起服务 + 原生窗口 + 单实例 + 记住窗口尺寸
├─ server.py             本地服务：静态文件 + 项目聚合 + 定时刷新
├─ index.html            整个界面（HTML + CSS + JS 都在里面，单文件）
├─ glass-picks.css       连体玻璃控件：形状 / 透明 / 动画变量 + 本项目适配层
├─ glass-picks.js        连体玻璃控件行为层，无依赖
├─ zh-cache.js           内置中文词表（"英文原文": "中文"）
├─ snapshot.js           离线快照（120 个项目）
├─ radar.ico             应用图标
├─ requirements.txt      可选依赖（只列了 pywebview）
├─ tools/build-snapshot.js  重新抓快照（node tools/build-snapshot.js）
└─ .cache/               运行时自动生成：projects.json / window.json / app.log
```

---

## 想改点什么

| 想改 | 去哪 |
| --- | --- |
| 配色 / 圆角 / 阴影 | `index.html` 顶部 `:root`（深色在同一段 `html[data-theme="dark"]`），改 `--bg`、`--accent`、`--text` |
| 每页显示多少条 | `index.html` 搜 `const PAGE = 60` |
| 榜单分段、抓多少 | `server.py` 的 `SEGMENTS`、`RISING_Q` |
| 平台 / 类型的判定词 | `index.html` 的 `PLAT_RULES`、`CAT_RULES`、`CROSS_RE`、`LANG_PLAT` |
| 内置译文 | `zh-cache.js`，按 `"English": "中文"` 加一行 |
| 玻璃控件的尺寸 / 手感 | `glass-picks.css` 末尾「gh-radar 适配层」，或在标签上改 `--gp-w` / `--gp-h` |
| 刷新频率 | `server.py` 里的 `AUTO_REFRESH`（默认 25 分钟；填了 Token 时写死 10 分钟，搜 `interval = 10 * 60`） |
| 界面文案 | `index.html`，全是大白话，直接搜文字 |

改完不用编译：关掉窗口重开，或 `Ctrl+R` 刷新页面即可（`.cache/` 里的数据会保留）。

想把它当自己的项目发出去：改个名字（`index.html` 的 `<h1>`、`app.py` 的 `APP_TITLE`）和图标（`radar.ico`）就行。

---

## 常见问题

**只显示 120 条 / 直连抓取失败**
说明打开的是 `index.html`，没走本地服务，而且浏览器直连 GitHub 被限流或断网。用 `START-HERE.cmd`，或 `python server.py` 后访问 `127.0.0.1:8899`；本地服务有缓存，不受浏览器匿名搜索限额影响。

**窗口白屏**
看 `.cache/app.log`；多半是 8899 端口被占，`server.py` 会自动往 8909 试，都占了就换一个。

**翻译很慢或者额度用完**
MyMemory 免费额度就那么多。配个本机 Ollama 最省心；也可以把工具栏「中文说明」关掉。

**端口被占**
`server.py` 从 8899 往上试到 8910，占用会自动换端口。

**杀毒软件报毒**
包里没有 exe，全是 `.py` / `.html` / `.js` 明文；`radar.ico` 只是图标。可以自己看代码再放行。

**想打包成单文件 exe**
`pip install pyinstaller`，然后 `pyinstaller -w -i radar.ico app.py`。注意把 `index.html`、`*.js`、`*.css`、`server.py` 一起带上（`--add-data`），否则窗口里没有界面。

---

## 许可

MIT License，见 `LICENSE`。可以自由使用、修改、商用、二次分发，保留版权声明即可。

项目数据来自 GitHub 与 Gitee 的公开接口，使用请遵守各站点条款；
界面里的玻璃控件 `glass-picks` 随本项目一起提供，同样按 MIT 授权。
