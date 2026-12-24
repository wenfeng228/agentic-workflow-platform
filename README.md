# Relay · Code review for JavaScript rules

English | [Chinese (Simplified)](README.zh-CN.md)

Review changes from a coding agent, a colleague or your own working tree. Relay tests each rule in isolation, shows the diff alongside the examples and publishes the whole set in one transaction. Download a Git patch or a source archive with a verifier.

The unit of work is deliberately small: one to eight independent files implementing `calculate(integer)`. Workers can run in parallel without installing packages or running a repository's build scripts. A submission works offline. [Amazon Bedrock](docs/runtime.md#custom-projects) can generate changes when enabled.

![Reviewing shipping and rounding changes before publication](docs/review.png)

## Quick start

Requirements: Python 3.12, uv, Node.js 24, npm, Make, and Bash. The initial setup requires internet access. The bundled demo requires neither Docker nor a cloud account.

```sh
make init
make up
```

Open [127.0.0.1:8100](http://127.0.0.1:8100) and click **Run example**. Two tasks fix a free-shipping threshold and discount rounding, respectively. Review the diffs, refresh the page, and resume the approval process. After approval, download and extract the ZIP, then run `python verify.py --bundle` in the project’s Python environment (requires quickjs-ng). Rejecting a change preserves the original version. Run `make down` to stop the services while retaining state in `.local/`.

The example uses two fixed edits. The scheduler, MCP calls, JavaScript tests and approval transaction are the same ones used for imported files.

## Review your own changes

In a Git working tree, edit a tracked rule such as `fee.js`. Put the following in `cases.json` beside it. List only files that changed. Each pair is an input and an expected result in cents.

```json
{"fee.js": [[49, 49], [50, 50], [51, 50]]}
```

```sh
python /path/to/relay/scripts/pack.py cases.json --goal "Cap fees at 50 cents" > review.json
```

[The packer](scripts/pack.py) reads the selected files from HEAD and the working tree, including unstaged edits. It runs locally. Inspect the JSON for sensitive data before upload. Choose **New run → Review file → Verify changes**. On failure Relay shows the first failing input. On success a reviewer can approve the set. Publishing updates Relay's workspace. Your Git checkout is untouched.

Choose **Download patch**. In a clean checkout of the recorded base, from the repository root:

```sh
git apply --check /path/to/relay-ID.patch
git apply --index /path/to/relay-ID.patch
git diff --cached
```

For a submission packed in a subdirectory, pass `--directory=relative/path` to both apply commands. The base ID is supplied by the submitter. Relay has no access to the remote repository to authenticate it. The [round-trip test](backend/tests/test_git_review.py) packs a real commit, reviews it, restores the file and checks the applied bytes, including CRLF and a missing final newline.

## A release you can check

Expand the test cases. At 5,000 cents shipping should be free. At 15 cents a 10% discount should round to 2 cents. Approve, copy the publication hash from **Run details** into `RECEIPT`, and extract the ZIP into an empty `release` directory. From a trusted checkout run

```sh
backend/.venv/bin/python backend/workflow/sandbox.py --check ./release "$RECEIPT"
```

Append a newline to the downloaded JavaScript and repeat. All example outputs would still be correct, but the receipt check fails. [Regression tests](backend/tests/test_snapshots.py) also cover changes to case order and baseline versions. See [the sequence diagram and migration notes](docs/runtime.md).

## Beyond the examples in the prompt

The checkout demo shows four inputs per rule. [A separate test](backend/tests/test_rule_quality.py) evaluates the candidates on amounts excluded from those examples: 198 around the shipping threshold and 997 across different rounding boundaries. Its negative control passes every visible shipping example by hard-coding the answers, then fails on the unseen amounts.

```sh
cd backend
.venv/bin/pytest -q -s tests/test_rule_quality.py
```

This runs the deterministic baseline. To exercise the actual Bedrock Converse API, use an AWS profile and region with access to a tool-capable model, and append `--bedrock-model "$BEDROCK_MODEL_ID"` with a nonempty model ID. That explicit option enables paid calls for this evaluation only (two files, up to three attempts each). It uses the test database and stops before publication. Results for one checkout task cannot estimate general code-generation quality.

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
