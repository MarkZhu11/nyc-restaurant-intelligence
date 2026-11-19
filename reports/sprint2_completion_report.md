# Sprint 2 completion report

**Completed:** 2026-11-16 (America/New_York)

## Outcome

Restaurant Comparison 已从本地 Sprint 1 原型提升为公开、可测试、可观测的生产 beta：

- Production Site: <https://nyc-restaurant-comparison.exoticskink4.chatgpt.site>
- Git branch: `codex/sprint-2-productization`
- Product commit: `6a547a746b7c973743264cb1a32bedcd24485263`
- Sites version: 1, public deployment succeeded
- Supabase Edge Function: `restaurant-comparison`, version 2, active
- Database migration: `20261116025454_optimize_comparison_history_scope`

浏览器只访问公开只读 Edge Function。`SUPABASE_SERVICE_ROLE_KEY` 仍只存在于托管函数环境，
没有进入静态构建或浏览器响应。

## Delivered

1. 将 inspection history view 改成以已选 CAMIS 为起点的 indexed lateral lookup，每家只读取
   计算五条趋势所需的六个事件；不再为两家餐厅的请求预聚合整个 violation snapshot。
2. Edge Function 增加 `Server-Timing`、`X-Request-ID`、结构化无敏感数据日志、上游 timeout
   和公开缓存头。
3. 增加确定性的 production build、favicon、CSP、15 秒前端 timeout 和可读错误状态。
4. 增加 desktop/mobile Playwright workflow、失败重试测试、GitHub Actions 和 Deno type check。
5. 通过 Sites 保存版本化源码与 archive，并发布为 public production Site。

## Performance evidence

同一组 CAMIS `50043922,50061281`：

| Check | Before | After |
|---|---:|---:|
| Cold comparison request | 6.122 s | 1.703 s immediately after migration |
| Warm comparison request | 0.495–0.809 s | 0.135–0.504 s |
| Production Browser workflow | — | 0.897 s from compare click to visible result |
| Final Edge probe | — | `app;dur=254.4 ms`, HTTP 200 |

The deployed static page returned HTTP 200 in 0.128 seconds during the final probe.

## Verification

- `make verify`: 71 tests passed; Ruff check and format check passed.
- Frontend unit tests: 5 passed.
- Playwright: 4 passed across 1440×1000 desktop and 390×844 mobile.
- Live production workflow: search, select, compare, current data-version render all passed.
- Browser console: zero warning/error entries.
- Page-level horizontal overflow: none at desktop (`1440 = 1440`) or mobile (`390 = 390`).
- Live API: HTTP 200 with `Server-Timing`, `X-Request-ID`, CORS exposure, and `us-east-1` edge region.
- Supabase database health advisor: zero findings.
- Remote GitHub commit was verified through the connected repository integration.

Local QA screenshots are intentionally ignored by Git and remain at:

- `artifacts/browser/sprint2-production-desktop.png`
- `artifacts/browser/sprint2-production-mobile.png`

## Advisory review

The security advisor reports 17 INFO-only `rls_enabled_no_policy` findings. These tables are
backend-only by design: RLS is enabled and browser roles have no grants or policies. The narrow
serving views are service-role-only and are reached through the input-validating Edge Function.
See the [Supabase RLS advisor remediation](https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy).

The performance advisor reports ten INFO-only unused indexes. They are new enrichment/market-trend
indexes whose usage statistics are not yet representative; none should be deleted based on this
single early sample. See the [Supabase unused-index advisor remediation](https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index).

## Known verification limit

The workflow file is committed and the branch push triggers GitHub Actions. The connected GitHub
integration verified the remote commit, but the available workflow-run endpoint only exposes
pull-request-triggered runs and the Browser/API session was not authenticated to this private
repository. Therefore this report does not claim an observed remote CI conclusion; local commands
cover the same Python, frontend unit, build, and Playwright jobs. The Deno check remains represented
in CI and was validated by the successful hosted Edge Function deployment.
