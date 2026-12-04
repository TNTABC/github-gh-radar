// 抓取 GitHub 排行快照，生成 snapshot.js（供本地面板离线使用）
const fs = require('fs');

const H = { 'User-Agent': 'gh-radar-builder', 'Accept': 'application/vnd.github+json' };

async function search(q, sort = 'stars', per = 60) {
  const url = `https://api.github.com/search/repositories?q=${encodeURIComponent(q)}&sort=${sort}&order=desc&per_page=${per}`;
  const res = await fetch(url, { headers: H, signal: AbortSignal.timeout(30000) });
  if (!res.ok) throw new Error('HTTP ' + res.status + ' ' + (await res.text()).slice(0, 120));
  const j = await res.json();
  return j.items || [];
}

function slim(r) {
  return {
    name: r.full_name,
    url: r.html_url,
    desc: r.description || '',
    stars: r.stargazers_count,
    forks: r.forks_count,
    issues: r.open_issues_count,
    lang: r.language || '',
    topics: (r.topics || []).slice(0, 6),
    updated: r.updated_at,
    created: r.created_at,
    license: r.license ? r.license.spdx_id : '',
  };
}

(async () => {
  const out = { generated: new Date().toISOString(), top: [], rising: [] };
  try {
    const top = await search('stars:>20000', 'stars', 60);
    out.top = top.map(slim);
    console.log('top:', out.top.length);
  } catch (e) { console.log('top ERR', e.message); }
  await new Promise(r => setTimeout(r, 1500));
  try {
    const since = new Date(Date.now() - 180 * 86400000).toISOString().slice(0, 10);
    const rising = await search(`created:>${since} stars:>800`, 'stars', 60);
    out.rising = rising.map(slim);
    console.log('rising:', out.rising.length);
  } catch (e) { console.log('rising ERR', e.message); }
  fs.writeFileSync('snapshot.js', 'window.__SNAPSHOT__ = ' + JSON.stringify(out) + ';\n');
  console.log('written snapshot.js', (fs.statSync('snapshot.js').size / 1024).toFixed(0) + ' KB');
})();
