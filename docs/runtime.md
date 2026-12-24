# Execution and recovery

```mermaid
sequenceDiagram
    participant C as Review console
    participant A as Django API
    participant D as PostgreSQL
    participant W as Worker pool
    participant T as MCP / QuickJS
    C->>A: Submit goal and files
    A->>D: Commit run, frozen tasks and graph checkpoint
    W->>D: Claim file, advance fence, set deadline
    Note over W: Use submission or generate outside the transaction
    W->>W: Authorize path and schema, charge tenant quota
    W->>T: Candidate and frozen cases
    T-->>W: Length of passing prefix
    W->>D: Conditional stage and unique effect
    Note over D: Last ready file moves run to review
    C->>A: Approve
    A->>D: Lock in order, revalidate, publish all files and receipt
    D-->>C: Versioned release via API
```

## Write boundary

1. `launch` splits a workspace into file-level tasks and records the baseline version, path, content and ordered cases. The run and tasks are created in one transaction. The task table is the durable queue. Each worker receives only one file's goal, source, and test cases.
2. `claim` briefly locks the row, increments the file's fencing token, and issues a 90-second lease. Inference and tests run outside the transaction. An unavailable worker's task can be claimed again; its old token becomes invalid. A file can be claimed up to three times.
3. The gateway accepts only `verify`, with the authorized file path and the `test` command. Test cases come from the task snapshot, never from model-supplied replacements. Redis counts requests atomically per tenant using its server clock and fixed minute windows (default: 60 per minute). Requests fail closed if Redis is unavailable. Development mode uses a database counter.
4. MCP stdio sends each verification request to a separate process. Each test case runs in a fresh QuickJS context without host function bindings, limited to 8 MiB and 100 ms. The entire MCP call has a 15-second timeout. Testing stops on the first wrong result or JS error. Its zero-based index is the number of consecutive passing examples. Only that count is returned. Raw tool output and model conversation are not retained. Source, goals, candidates, and tests are workspace data. Secret scanning is not supported; do not upload sensitive material.
5. `stage` conditionally writes the candidate using the baseline version, fencing token, and lease expiration, and stores its digest in the same transaction. The run enters review only after all files are ready. LangGraph's latest checkpoint and pending writes are serialized to `Run`, independent of a long-lived process. `Task` and `Effect` separately track steps and committed writes.
6. Approval locks files in a consistent order, rechecks requester and reviewer permissions, versions, active leases, and candidate digests, and rolls back everything if any check fails. Publication receipts are unique. Historical downloads use the approved candidate, not the current workspace version. Rejection does not rewrite files.

Confirmed writes are not replayed. A crash after an external response but before recording it may cause a retry of the model call or read-only test, potentially incurring charges. There is no cross-service exactly-once guarantee. The sandbox targets small pure functions; it does not isolate malicious native code or arbitrary packages. The download includes the same QuickJS verifier and test manifest used by the server. Review the candidate before running `python verify.py --bundle` (requires quickjs-ng).

## Checking an export

Take the publication SHA-256 from **Run details** in the authenticated console. From a trusted checkout, point the verifier at the extracted directory. Keep the expected digest separate from the ZIP.

```sh
backend/.venv/bin/python backend/workflow/sandbox.py --check ./release "$RECEIPT"
```

The receipt covers a path-sorted sequence of file names, base versions, exact UTF-8 source and ordered test pairs. ZIP metadata and the bundled Python script are outside that digest. A matching receipt checks the input to the tests. It cannot establish who approved it or whether the cases capture the full specification. The verifier checks the digest before evaluating JavaScript. The standalone `--bundle` command runs examples only.

**Upgrades.** Stop writers and migrate before restarting web and worker processes. Migration 0002 copies each existing file's current path and cases into historical tasks. It cannot recover test edits made before the migration. Earlier publication receipts covered the previous manifest format. Use `--bundle` for those releases. The [snapshot tests](../backend/tests/test_snapshots.py) change cases without changing their count, edit a workspace after publication, and alter files after download.

## Imported changes

`POST /api/runs/review` takes [the packer output](../scripts/pack.py): a goal, a project manifest, a full 40- or 64-digit Git object ID and a path-to-source map. Paths must match exactly, every file must change, and each input must have one expected value. The server creates the workspace and frozen tasks atomically. Validation failures leave no workspace behind. The supplied base ID is a reference for the reviewer, outside the receipt.

A submitted candidate never goes to Bedrock. A deterministic test failure ends that run immediately. A temporary sandbox outage can be retried. When a run fails, the worker schedules release of its siblings' leases after commit, guarded by file ID and fencing token. If the process dies before cleanup, those leases expire normally.

`GET /api/runs/{run_id}/patch` and `GET /api/runs/{run_id}/archive` require a published run in the caller's tenant. The diff shown in review and the patch come from the same [hunk generator](../backend/workflow/patches.py). Migration 0003 adds the submitted baseline ID and candidate source. Historical runs keep both fields empty.

## Custom projects

To enable live inference, configure the AWS region, an identity authorized to invoke the selected model, `BEDROCK_MODEL_ID`, and `RELAY_BEDROCK=enabled`; then restart the web and worker processes. The model must support Converse and explicit tool selection. Missing model configuration prevents startup; call failures do not fall back to the example. The frontend does not collect credentials.

Under **New run → Generate changes with Amazon Bedrock**, select a project JSON file, enter a goal, and submit. Use the [example manifest](../examples/rules.json) with a goal such as "Clamp values to the range 0–100." Each file implements `calculate(input)`; test pairs are `[input, expected]`. The manifest accepts 1–8 flat `.js` files, up to 8,192 characters and 1–20 integer test cases per file. Submit only the files that need changing.

`GET /api/openapi.json` provides the contract; `make contract` updates frontend types. Sessions use Django cookies, and writes require CSRF protection. `POST /api/runs` accepts `goal` and `project`; `POST /api/workspaces/{workspace_id}/runs` submits a subsequent goal to the same workspace. Both require live model execution to be enabled. `POST /api/runs/sample` always creates an independent offline workspace.

## Local troubleshooting

By default, the service binds to loopback and signs in a local member. Use `PORT=8200 make up` to change the port. If you set a custom `RELAY_STATE`, use the same absolute directory for initialization, startup, and shutdown. Consult `web.log` and `worker.log` in that directory. Django serves the built frontend; after frontend changes, run `make down && make build && make up`.

`RELAY_STORAGE=services` uses separate PostgreSQL and Redis instances. Set `PGHOST`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, and `REDIS_URL`. This mode does not sign in automatically. The integration script starts test services only in a random temporary directory. Never point test processes at a production database.
