# 发布到 Cloudflare Pages（免费）

整个网站是静态文件，构建好的版本就在仓库的 `sites/market-trend-dashboard/dist`。
Cloudflare Pages 直接读取这个目录，不需要在 Cloudflare 上安装 Python 或运行构建。

## 为什么选 Cloudflare Pages

- 免费计划没有带宽上限，每月 500 次部署；本项目每天一次数据更新，约 30 次。
- 可以连接**私有** GitHub 仓库（GitHub Pages 的免费版需要公开仓库）。
- 自带 HTTPS 和全球 CDN，送一个 `*.pages.dev` 域名，也能绑定自己的域名。
- Vercel 的免费 Hobby 计划只允许非商业用途，客户演示有风险。

## 一次性设置（约 5 分钟，在 Cloudflare 网页上操作）

1. 登录 <https://dash.cloudflare.com>，左侧选 **Workers & Pages**，点 **Create**，选 **Pages**，再选
   **Connect to Git**。
2. 授权 GitHub，选择本仓库（交接后是新组织下的同名仓库）。
3. 构建设置：
   - Project name：例如 `nyc-restaurant-intelligence`（决定网址 `https://<name>.pages.dev`）
   - Production branch：`main`
   - Framework preset：`None`
   - Build command：留空
   - Build output directory：`sites/market-trend-dashboard/dist`
4. 点 **Save and Deploy**。一两分钟后网站就在 `https://<name>.pages.dev` 上线。

## 如果建成了 Worker（网址是 `*.workers.dev`）

Cloudflare 现在默认把 "Import a repository" 建成 Worker，而不是 Pages。这也可以，仓库根目录的
`wrangler.jsonc` 已经指定发布 `sites/market-trend-dashboard/dist`：

- Worker 名称要和 `wrangler.jsonc` 里的 `name` 一致（即 `config/deployment.json` 的 `worker_name`）。
  换名称或网址用 `make configure`，见 [HANDOFF.md](HANDOFF.md)。
- **Settings → Build**：Build command 留空（或删掉 `npm run build:web` 之类），
  Deploy command 用默认的 `npx wrangler deploy`。
- 没有 `wrangler.jsonc` 时，Cloudflare 会自己猜目录，结果只发布了旧的单工具页面，
  其他页面都是 404。
- `.html` 地址会被 307 跳转到不带后缀的地址（例如 `/about.html` → `/about`），页面照常打开。

## 之后怎么更新

- `main` 分支每次有新提交，Cloudflare 自动重新发布。
- GitHub Actions 的 **Market trend board** 每天 11:00 UTC 抓取免费数据，把新的
  `market_trend_board.json` 和 `dist` 提交到 `main`，于是网站每天自动刷新。
- 其他分支的提交会生成预览网址，方便验收，不影响正式站。

## 需要注意的地方

- 工具 01–03、05–07 在浏览器里调用 Supabase Edge Functions。它们的 CORS 设置是
  `Access-Control-Allow-Origin: *`，新域名不需要改后端。
- 免费 Supabase 数据库上限 0.5 GB。旧的 Supabase 周更流程（`weekly-market-trends.yml`）已改成只能手动运行，
  不会再往数据库写数据；市场趋势页不再依赖 Supabase。
- 绑定自己的域名：在 Pages 项目的 **Custom domains** 里添加，按提示在 DNS 里加一条 CNAME。
- 旧网址 `*.chatgpt.site` 不在我们控制范围内，无法自动跳转；把新网址更新到 README、报告和客户材料里即可。
- `sites/market-trend-dashboard/portal/_headers` 会被复制到网站根目录，给所有页面加上基础安全响应头，
  并让每天更新的数据文件最多缓存 5 分钟。
