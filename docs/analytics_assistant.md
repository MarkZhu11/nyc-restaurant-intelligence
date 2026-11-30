# Analytics assistant（RAG 分析助手，beta）

用一句话提问（任何语言），助手查询最新发布快照的只读数据、检索方法文档和 NYC 官方评级规则，
回答里每句话都标注来源（`[Q1]` 数据查询、`[D1]` 文档段落），可以复制或下载成 Markdown 简报。

- 页面：`sites/market-trend-dashboard/assistant/` → `dist/tools/assistant/`
- Edge Function：`supabase/functions/analytics-assistant/`
- 文档语料：`python -m src.build_assistant_corpus`（`make assistant-corpus`）→ `corpus.json`

## 架构

```
浏览器 ──POST {question, history, lang}──▶ analytics-assistant (Edge Function)
                                              │  LLM_API_KEY 只在这里
                                              ├─▶ OpenAI 兼容的 chat/completions（默认 Groq 免费层）
                                              │     工具调用：query_data / search_docs
                                              ├─▶ query_data → catalog.ts 校验 → PostgREST 只读视图（service_role）
                                              └─▶ search_docs → BM25（corpus.json，随函数打包）
```

- **不让模型写 SQL。** "NL-to-SQL" 的做法是：模型只能选 `catalog.ts` 里的 10 个数据集，给出过滤条件、
  排序和行数；`buildQuery()` 逐项对照白名单校验后才拼成 PostgREST 参数。未列出的视图、列、运算符，
  以及带逗号、括号、引号、星号的值都会被拒绝，错误信息返回给模型让它改正。每次最多 15 行。
- **检索不需要向量模型。** 文档按标题切块（≤1,400 字符），英文按词、中日韩文按相邻两字切分后做 BM25，
  中文问题也能匹配中文方法文档。语料来源：`docs/reference/inspection_grading_guide.md`（NYC Health
  "How We Score and Grade" 的摘要）、`docs/reference/kpi_glossary.md`（KPI 定义），以及风险分数、
  数据语义、数据字典、餐厅比较、社区分诊与 311、户外用餐、社区机会的方法文档。改了这些文档要重新生成
  语料，`tests/test_assistant_corpus.py` 会检查提交的 `corpus.json` 是否过期。
- **工具循环**（`agent.ts`）：最多 4 轮、6 次工具调用；用完后强制模型只根据已有结果作答。回答里引用了
  不存在的来源编号会被删掉；返回的来源列表标明哪些被引用。
- **能回答的问题**：某家餐厅的风险分数和组成、检查历史、重复违规；社区之间比较（风险结构、311 投诉、
  户外用餐、开店机会排名、菜系缺口）；评级规则和 KPI 定义。**不能**做全市汇总或自定义聚合（视图不提供），
  也没有租金、评论、客流数据。

## 模型服务商

默认用 **Groq 免费层**上的开源权重模型 `openai/gpt-oss-120b`（Groq 已于 2026 年 8 月对免费层下线
`llama-3.3-70b-versatile`，官方推荐用它替代）。函数只认下面几个配置，
任何 OpenAI 兼容接口都能换上：

| Secret | 默认 | 说明 |
|---|---|---|
| `LLM_API_KEY` | （必填） | 服务商密钥。本地 Ollama/vLLM 可以不填 |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | 接口地址 |
| `LLM_MODEL` | `openai/gpt-oss-120b` | 模型名，需要支持 tool calling |
| `LLM_FALLBACK_MODEL` | gpt-oss-120b 为 `openai/gpt-oss-20b`；Gemini 为 `gemini-2.5-flash` | 主模型被限流（429）或过载（5xx，先等 1.5 秒重试一次）时改用这个模型，并在这个问题剩下的轮次里继续用它。免费层额度按模型计算，所以第二个模型通常还有余量；填 `off` 关闭 |
| `LLM_REASONING_EFFORT` | gpt-oss 和 Gemini 为 `low`，其他模型不发送 | 推理模型的思考 token 也算进 `max_tokens` 和免费额度，`low` 让它少想；填 `off` 则不发送 |
| `LLM_MAX_TOKENS` | `2048` | 单次回复上限 |

**Groq 免费层额度**（第三方汇总，以 console.groq.com 的 Limits 页为准）：gpt-oss-120b 和 gpt-oss-20b
各自大约每天 1,000 次请求、每分钟 8,000 tokens。估计一次提问用 6–9k tokens，所以主模型大约每分钟能答 1 个
问题，被限流时自动切到 gpt-oss-20b，合起来大约每分钟 2 个；都用完时页面提示稍后再试。

错误处理：模型输出了格式错误的工具调用（Groq 的 `tool_use_failed`）会自动重试一次；密钥无效会提示
"密钥缺失或无效"；其他错误会带上服务商返回的状态码和简短原因（已去掉任何像密钥的字符串）。

其他可选方案（只改配置）：

| 服务商 | `LLM_BASE_URL` | 模型示例 | 备注 |
|---|---|---|---|
| Google Gemini 免费层 | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-3.8-flash` | AI Studio 密钥。额度较宽，但新模型高峰时常返回 503 "high demand"（会自动重试并切到 `gemini-2.5-flash`）；免费层数据可能被用于改进产品。Gemini 3 工具调用带的 thought signature（`tool_calls[].extra_content`）会原样回传 |
| OpenRouter 免费模型 | `https://openrouter.ai/api/v1` | 带 `:free` 后缀的模型 | 一个密钥切换多个开源模型，免费模型限流更严 |
| 自建 Ollama / vLLM | `http://<host>:11434/v1` | `qwen2.5:14b` 等 | 完全免费，但需要一台常开、Supabase 能访问到的服务器 |

## 部署（需要生产环境权限）

```bash
# 1. 打开 https://console.groq.com/keys ，登录后点 "Create API Key"
# 2. 写入 Supabase secrets（不会进前端代码或仓库）
supabase secrets set LLM_API_KEY=<Groq key>
# 旧部署若仍指向已下线的 Llama：supabase secrets set LLM_MODEL=openai/gpt-oss-120b
# 换回 Gemini：supabase secrets set LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/ LLM_MODEL=gemini-3.8-flash
# 3. 部署函数（config.toml 已设 verify_jwt = false）
supabase functions deploy analytics-assistant
# 4. 检查：返回 configured: true 和模型名
curl https://<project>.supabase.co/functions/v1/analytics-assistant
```

函数只读已有的 service_role 视图，**不需要新的数据库迁移**。社区机会、户外用餐等视图如果生产环境还没
发布，对应查询会返回 "not published yet"，助手会说明缺这部分数据。

## 限流与隐私

- 每个 IP 每分钟 4 个、每天 40 个问题；每个函数实例每天合计 400 个
  （`ASSISTANT_PER_IP_PER_MINUTE`、`ASSISTANT_PER_IP_PER_DAY`、`ASSISTANT_GLOBAL_PER_DAY` 可调）。
  计数在内存里，实例重启会清零，服务商自己的免费额度才是硬上限；额度用尽时页面提示稍后再试。
- 同一个首问题（例如示例问题）10 分钟内直接返回缓存答案，不再消耗额度。
- 问题不落库；只把问题和查询结果发给模型服务商。

## 测试

- `node --test web/tests/assistant.test.mjs`：查询白名单与注入拒绝、中英文检索、工具循环（脚本化假模型）、
  引用清理、服务商错误映射、Groq 默认配置、限流时切换备用模型、Gemini 兼容（thought signature 回传、`tool_choice: none` 回退、无效密钥、过载重试）、
  页面渲染和 Markdown 报告。
- `pytest tests/test_assistant_corpus.py`：语料与源文档一致、切块规则。
- `deno check supabase/functions/analytics-assistant/index.ts`（CI 已加）。
