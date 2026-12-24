# Relay · JavaScript 规则变更审核

[English](README.md) | 简体中文

把自己、同事或编程 Agent 的改动交给 Relay。每个文件单独验证，审核人对照差异和测试用例决定是否整组发布。批准后可下载 Git 补丁，或带复验脚本的源码包。

每批处理 1 至 8 个独立的 JavaScript 文件，入口为 `calculate(整数)`。执行器可以并行工作，无需安装目标仓库的依赖。已写好的改动可以离线审核，也可以显式启用 [Amazon Bedrock](docs/runtime.md#custom-projects) 生成候选代码。

![审核运费门槛与折扣取整](docs/review.png)

## 本地运行

需要 Python 3.12、uv、Node.js 24、npm、Make 和 Bash。首次安装需要联网，运行示例不需要 Docker 或云账号。

```sh
make init
make up
```

打开 [127.0.0.1:8100](http://127.0.0.1:8100)，点击「Run example」。两个任务分别修正免运费边界和优惠取整。检查差异，刷新页面后继续审批。批准后下载 ZIP，解压后使用项目 Python 环境运行 `python verify.py --bundle`（需 quickjs-ng）；拒绝则保留原版本。`make down` 停止服务，保留 `.local/` 中的状态。

示例用固定规则生成修改，实际执行调度、MCP 调用、JavaScript 测试和发布事务。发布目标是数据库中的版本化工作区，不会写入宿主仓库。处理自定义项目时可显式启用 [Bedrock](docs/runtime.md)，不会自动回退到规则模式。

## 审核自己的 Git 改动

例如要把手续费限制在 50 美分以内。修改 Git 已跟踪的 `fee.js`，在同目录下写好 `cases.json`。只列出有变化的文件，数组中的每一对数分别表示输入和期望值。

```json
{"fee.js": [[49, 49], [50, 50], [51, 50]]}
```

```sh
python /path/to/relay/scripts/pack.py cases.json --goal "Cap fees at 50 cents" > review.json
```

[打包脚本](scripts/pack.py)读取 HEAD 与工作区里的对应文件，包含未暂存的修改。检查 JSON 中没有敏感信息，再进入 **New run → Review file → Verify changes**。验证失败时页面指出首个失败输入。全数通过后，由审核人决定是否批准。

点击 **Download patch**。在基线提交的另一份干净检出目录中，从仓库根目录运行以下命令。若打包时位于子目录，给两条 apply 命令都加上 `--directory=相对目录`。

```sh
git apply --check /path/to/relay-ID.patch
git apply --index /path/to/relay-ID.patch
git diff --cached
```

基线提交号由提交人提供，Relay 不连接远程仓库核验。[回归测试](backend/tests/test_git_review.py)从真实提交打包改动，批准后还原文件、应用补丁，再逐字节比对结果。

## 复验一次发布

在控制台展开文件下的测试表。订单金额为 5,000 美分时运费应为 0，15 美分的订单优惠应为 2 美分。批准后，复制 Run details 中的 SHA-256 到环境变量 `RECEIPT`，将压缩包解压到空目录 `release`。从可信的项目根目录运行下面的命令。

```sh
backend/.venv/bin/python backend/workflow/sandbox.py --check ./release "$RECEIPT"
```

工具先比对路径、基线版本、源码和有序用例，再执行测试。只给源码追加一个换行，原用例依然能通过，发布摘要却会失配。[回归用例](backend/tests/test_snapshots.py)覆盖这两种结果的区别。旧版数据的迁移限制见[运行说明](docs/runtime.md#checking-an-export)。

## 只记住示例也能全对吗

每份文件只给生成器四个例子。[独立评测](backend/tests/test_rule_quality.py)另取免运费门槛附近的 198 个金额和折扣取整范围内的 997 个金额，排除所有已给出的输入。对照组只记住用例，能通过四条运费测试，却过不了这组检查。

```sh
cd backend
.venv/bin/pytest -q -s tests/test_rule_quality.py
```

默认评测固定规则。配置好 AWS 身份和区域，在命令末尾加上 `--bedrock-model "$BEDROCK_MODEL_ID"` 并提供非空模型 ID，才会调用 Bedrock Converse，可能产生费用。一次评测涉及两个文件，每个文件最多尝试三次。测试使用独立数据库，停在审批前。结果只描述这两个函数在所选输入上的表现。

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
