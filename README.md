# Relay — Multi-Agent Workflow Platform

English | [Chinese (Simplified)](README.zh-CN.md)

Relay coordinates concurrent code changes by multiple agents. Workers can edit separate files in parallel. Database transactions and file-level leases determine who can write to a file, who can take over when a worker becomes unavailable, and whether an approved version can still be published.

## Quick start

Requirements: Python 3.12, uv, Node.js 24, npm, Make, and Bash. The initial setup requires internet access. The bundled demo requires neither Docker nor a cloud account.

```sh
make init
make up
```

Open [127.0.0.1:8100](http://127.0.0.1:8100) and click **Run example**. Two tasks fix a free-shipping threshold and discount rounding, respectively. Review the diffs, refresh the page, and resume the approval process. After approval, download and extract the ZIP, then run `python verify.py --bundle` in the project’s Python environment (requires quickjs-ng). Rejecting a change preserves the original version. Run `make down` to stop the services while retaining state in `.local/`.

The demo generates changes using deterministic rules, but runs the actual scheduler, MCP calls, JavaScript tests, and publication transactions. Changes are published to a versioned database workspace, not the host repository. For custom projects, [Bedrock](docs/runtime.md) can be explicitly enabled; provider failures do not silently fall back to rule-based generation.

## A release you can check

Expand the test cases. At 5,000 cents shipping should be free. At 15 cents a 10% discount should round to 2 cents. Approve, copy the publication hash from **Run details** into `RECEIPT`, and extract the ZIP into an empty `release` directory. From a trusted checkout run

```sh
backend/.venv/bin/python backend/workflow/sandbox.py --check ./release "$RECEIPT"
```

Append a newline to the downloaded JavaScript and repeat. All example outputs would still be correct, but the receipt check fails. [Regression tests](backend/tests/test_snapshots.py) also cover changes to case order and baseline versions. See [the sequence diagram and migration notes](docs/runtime.md).

## Code map

| Engineering concern | Implementation |
| --- | --- |
| Can a stale worker still write after recovery? | [Task claims, fencing checks, and atomic publication](backend/workflow/service.py) |
| How do approval interruptions and failed tasks recover? | [LangGraph state graph](backend/workflow/graph.py) · [Task and side-effect ledger](backend/workflow/models.py) |
| Which tools can a model invoke? | [Tool authorization](backend/workflow/gateway.py) · [Tenant quotas](backend/workflow/quota.py) · [MCP sandbox](backend/workflow/sandbox.py) |
| Where are lease durations, retry budgets, and quota limits configured? | [Runtime settings](backend/control/settings.py) · [Atomic Redis quotas](backend/workflow/quota.py) |
| How is AWS infrastructure organized? | [Terraform](infra/terraform/main.tf) · [Helm workloads](infra/k8s/templates/workloads.yaml) · [Delivery workflow](.github/workflows/delivery.yml) |
| How do the frontend and backend stay in sync? | [Django API](backend/workflow/api.py) · [OpenAPI types](frontend/src/contract.d.ts) · [React console](frontend/src/main.tsx) |

## Verification

```sh
make check                        # Backend, type checks, build, migrations, API contracts
cd frontend && npx playwright install chromium && cd ..
make e2e                          # Browser approval, export verification, mobile rejection
bash scripts/integration.sh       # Requires initdb, pg_ctl, redis-server; temporary Unix sockets only
```

[Governance regression tests](backend/tests/test_governance.py) cover stale writes, lease expiry and takeover, interruption and recovery, duplicate side effects, unauthorized tool calls, and malformed arguments. [Integration tests](backend/tests/test_boundaries.py) cover cross-tenant access, concurrent approvals, and atomic Redis quotas. The default SQLite test path skips tests that depend on PostgreSQL or Redis.

Terraform defines the intended AWS infrastructure (EKS, Aurora, and ElastiCache). Real PostgreSQL and Redis integration tests run locally through the integration script and in CI. AWS deployment and live model execution have not been verified.

[Runtime and security boundaries](docs/runtime.md) · [AWS deployment](docs/deploy.md) · [GitHub Actions](.github/workflows/delivery.yml)
