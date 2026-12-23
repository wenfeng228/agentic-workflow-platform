# Relay · 多 Agent 代码工作流

[English](README.md) | 简体中文

多个执行器可以同时修改不同文件。同一个文件由谁写、失联后谁接手、审批时看到的版本还能不能发布，由数据库事务和文件级租约决定。

## 本地运行

需要 Python 3.12、uv、Node.js 24、npm、Make 和 Bash。首次安装需要联网，运行示例不需要 Docker 或云账号。

```sh
make init
make up
```

打开 [127.0.0.1:8100](http://127.0.0.1:8100)，点击「Run example」。两个任务分别修正免运费边界和优惠取整。检查差异，刷新页面后继续审批。批准后下载 ZIP，解压后使用项目 Python 环境运行 `python verify.py --bundle`（需 quickjs-ng）；拒绝则保留原版本。`make down` 停止服务，保留 `.local/` 中的状态。

示例用固定规则生成修改，实际执行调度、MCP 调用、JavaScript 测试和发布事务。发布目标是数据库中的版本化工作区，不会写入宿主仓库。处理自定义项目时可显式启用 [Bedrock](docs/runtime.md)，不会自动回退到规则模式。

## 复验一次发布

在控制台展开文件下的测试表。订单金额为 5,000 美分时运费应为 0，15 美分的订单优惠应为 2 美分。批准后，复制 Run details 中的 SHA-256 到环境变量 `RECEIPT`，将压缩包解压到空目录 `release`。从可信的项目根目录运行下面的命令。

```sh
backend/.venv/bin/python backend/workflow/sandbox.py --check ./release "$RECEIPT"
```

工具先比对路径、基线版本、源码和有序用例，再执行测试。只给源码追加一个换行，原用例依然能通过，发布摘要却会失配。[回归用例](backend/tests/test_snapshots.py)覆盖这两种结果的区别。旧版数据的迁移限制见[运行说明](docs/runtime.md#checking-an-export)。

## 源码入口

| 问题 | 实现 |
| --- | --- |
| 旧 worker 恢复后还能写吗？ | [领取、栅栏校验与原子发布](backend/workflow/service.py) |
| 审批中断与失败重试如何恢复？ | [LangGraph 状态图](backend/workflow/graph.py) · [任务与副作用账本](backend/workflow/models.py) |
| 模型能调用哪些工具？ | [调用约束](backend/workflow/gateway.py) · [租户配额](backend/workflow/quota.py) · [MCP 沙箱](backend/workflow/sandbox.py) |
| 租约、重试与配额参数在哪里？ | [运行时配置](backend/control/settings.py) · [Redis 原子限额](backend/workflow/quota.py) |
| AWS 基础设施如何组织？ | [Terraform](infra/terraform/main.tf) · [Helm workloads](infra/k8s/templates/workloads.yaml) · [发布工作流](.github/workflows/delivery.yml) |
| 前后端如何对齐？ | [Django API](backend/workflow/api.py) · [OpenAPI 类型](frontend/src/contract.d.ts) · [React 控制台](frontend/src/main.tsx) |

## 验证

```sh
make check                        # 本地后端、类型、构建、迁移与契约
cd frontend && npx playwright install chromium && cd ..
make e2e                          # 浏览器审批、下载复测、移动端拒绝
bash scripts/integration.sh       # 需要 initdb、pg_ctl、redis-server；仅使用临时 Unix socket
```

[治理回归](backend/tests/test_governance.py)覆盖过期拒写、失联接管、中断续跑、重复执行、越权调用和参数畸形。[集成测试](backend/tests/test_boundaries.py)补充跨租户访问、并发审批和 Redis 原子限额。默认 SQLite 路径跳过依赖 PostgreSQL、Redis 的测试。

生产环境 EKS、Aurora、ElastiCache 由 Terraform 定义；本地与 CI 运行真实 PostgreSQL/Redis 集成测试，但不声称已部署 AWS 或运行真实模型。

[运行与安全边界](docs/runtime.md) · [AWS 部署](docs/deploy.md) · [GitHub Actions](.github/workflows/delivery.yml)
