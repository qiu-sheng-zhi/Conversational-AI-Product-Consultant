# 智能产品咨询推荐系统

这是一个可运行的客服智能助手：使用 LangGraph 编排 Agent 工作流，融合产品说明书、技术规格书和应用解决方案，通过 Hybrid Search + Reranker 完成可溯源问答、参数对比、场景分析、个性化推荐和方案生成。

项目默认可在无模型 API Key 的情况下以本地规则与哈希向量模式运行；配置 DashScope 后切换为通义千问生成与 Embedding，配置 Docker Compose 后使用 MySQL、三节点 Redis Cluster 与 Milvus。

## 架构

```mermaid
flowchart LR
    U[用户 / API] --> F[FastAPI]
    F --> G[LangGraph 工作流]
    G --> M[滑动窗口 + Summary 记忆]
    G --> I[结构化意图识别]
    I --> T[产品查询/对比/推荐工具]
    I --> R[自适应 Top-K 检索]
    R --> H[Milvus Dense + BM25 Sparse]
    H --> B[DashScope qwen3-rerank]
    B --> A[受约束答案生成 + 引用]
    T --> A
    M --> RC[(Redis Cluster)]
    T --> DB[(MySQL)]
    A --> DB
```

LangGraph 节点顺序：`load_memory → rewrite_query → identify_intent → validate → route → capability/retrieve → generate → persist`。

## 已实现能力

- 两阶段意图链路：LLM 强制 JSON 输出并由 Pydantic 校验，失败时回退规则分类；随后按意图路由到专用节点。
- 多轮问答：Redis 保留最多 16 条未摘要消息，每满 16 条将“旧 Summary + 本批消息”压缩为新 Summary；预算、场景、产品等 Slots 按轮合并为结构化 Profile，并参与后续问题改写和工具调用。
- RAG：PDF/TXT/Markdown 加载、零宽断言智能分块、DashScope Embedding、Milvus 存储、BM25 混合召回。
- 分块陷阱修复：显式使用 `is_separator_regex=True`、零宽后向断言和 `keep_separator=False`，句号不会被移动到下一 chunk 开头。
- 自适应 Top-K：根据问题长度、多产品、多参数和方案型问题动态扩大召回范围。
- 两阶段精排：Milvus + BM25 通过 RRF 融合，再由 DashScope `qwen3-rerank` 精排；API 不可用时保持融合排序。
- 幻觉抑制：资料约束、`temperature=0`、逐条引用；无依据时明确拒答并建议人工确认。
- 产品工具：结构化产品检索、参数矩阵对比、按品类/预算/场景/标签加权推荐。
- 数据隔离与幂等：Redis key 包含 `user_id + session_id`；Lua 原子获取请求执行权，防止任务重复执行。
- 历史持久化：MySQL 会话—消息双表，复合索引与基于 `id` 的游标分页，避免深分页 OFFSET 扫描。
- 服务降级：Redis、Milvus、DashScope 不可用时分别回退到进程内会话、内存向量库和本地规则模式。

## 快速启动

```bash
# 重新构建
docker compose up --build
# 启动
docker compose up -d
# 查看状态
docker compose ps
```

## 停止服务

```bash
docker compose down
```

## 接入 DashScope

PowerShell：

```powershell
$env:LLM_PROVIDER="dashscope"
$env:DASHSCOPE_API_KEY="API Key"
$env:RERANK_MODEL="qwen3-rerank"
$env:VECTOR_BACKEND="milvus"
```

不设置时使用本地模式，仍能使用完整工作流、检索、引用和接口。

## API 示例

普通问答：

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id":"u-1001","message":"HT-A100 和 HT-A200 的续航、防护等级有什么区别？","request_id":"req-001"}'
```

使用第一次响应里的 `session_id` 继续追问：

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id":"u-1001","session_id":"替换为会话ID","message":"那它适合冷链仓库吗？"}'
```

其他接口：

- `GET /api/v1/products?keyword=A200`：产品检索与游标分页。
- `POST /api/v1/products`：新增产品。
- `GET /api/v1/chat/{session_id}/history?user_id=u-1001`：隔离后的历史记录。
- `POST /api/v1/admin/knowledge/ingest`：上传 PDF/TXT/Markdown 并增量索引。

## 本地开发与验证

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
python scripts/evaluate.py
uvicorn app.main:app --reload
```


## 目录

```text
app/api           FastAPI 路由
app/graph         LangGraph 状态与工作流
app/rag           加载、分块、向量化、Milvus、混合检索、精排
app/services      LLM 与 Redis Cluster 会话服务
app/tools         Agent 产品工具
app/models        MySQL ORM 模型
app/repositories  会话与产品数据访问
data/knowledge    样例多源知识
deploy            MySQL/Redis 初始化配置
scripts           文档入库与离线评估
tests             核心链路测试
```

