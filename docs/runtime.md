# Execution and recovery

```text
React -> Django / OpenAPI -> Run + Task x N -> LangGraph waits for completion
                               | concurrent claims                  ^
                               v                                    |
                  Rules or Bedrock -> Authorization / quota -> MCP test -> Stage
                                                                        |
                                             Download <- Publish <- Human review
```

## Write boundary

1. `launch` splits a workspace into file-level tasks and records the baseline version and content. The run and tasks are created in one transaction. The task table is the durable queue. Each worker receives only one file's goal, source, and test cases.
2. `claim` briefly locks the row, increments the file's fencing token, and issues a 90-second lease. Inference and tests run outside the transaction. An unavailable worker's task can be claimed again; its old token becomes invalid. A file can be claimed up to three times.
3. The gateway accepts only `verify`, with the authorized file path and the `test` command. Test cases come from the workspace, never from model-supplied replacements. Redis counts requests atomically per tenant using its server clock and fixed minute windows (default: 60 per minute). Requests fail closed if Redis is unavailable. Development mode uses a database counter.
4. MCP stdio sends each verification request to a separate process. Each test case runs in a fresh QuickJS context without host function bindings, limited to 8 MiB and 100 ms. The entire MCP call has a 15-second timeout. Only the pass count is returned; raw tool output and model conversation are not retained. Source, goals, candidates, and tests are workspace data. Secret scanning is not supported; do not upload sensitive material.
5. `stage` conditionally writes the candidate using the baseline version, fencing token, and lease expiration, and stores its digest in the same transaction. The run enters review only after all files are ready. LangGraph's latest checkpoint and pending writes are serialized to `Run`, independent of a long-lived process. `Task` and `Effect` separately track steps and committed writes.
6. Approval locks files in a consistent order, rechecks requester and reviewer permissions, versions, active leases, and candidate digests, and rolls back everything if any check fails. Publication receipts are unique. Historical downloads use the approved candidate, not the current workspace version. Rejection does not rewrite files.

Confirmed writes are not replayed. A crash after an external response but before recording it may cause a retry of the model call or read-only test, potentially incurring charges. There is no cross-service exactly-once guarantee. The sandbox targets small pure functions; it does not isolate malicious native code or arbitrary packages. The download includes the same QuickJS verifier and test manifest used by the server. Review the candidate before running `python verify.py --bundle` (requires quickjs-ng).

## Custom projects

Only the built-in example is enabled by default. To enable live inference, configure the AWS region, an identity authorized to invoke the selected model, `BEDROCK_MODEL_ID`, and `RELAY_BEDROCK=enabled`; then restart the web and worker processes. The model must support Converse and explicit tool selection. Missing model configuration prevents startup; call failures do not fall back to the example. The frontend does not collect credentials.

Under **New run**, select a project JSON file, enter a goal, and submit. Use the [example manifest](../examples/rules.json) with a goal such as "Clamp values to the range 0–100." Each file implements `calculate(input)`; test pairs are `[input, expected]`. The manifest accepts 1–8 flat `.js` files, up to 8,192 characters and 1–20 integer test cases per file. Submit only the files that need changing.

`GET /api/openapi.json` provides the contract; `make contract` updates frontend types. Sessions use Django cookies, and writes require CSRF protection. `POST /api/runs` accepts `goal` and `project`; `POST /api/workspaces/{workspace_id}/runs` submits a subsequent goal to the same workspace. Both require live model execution to be enabled. `POST /api/runs/sample` always creates an independent offline workspace.

## Local troubleshooting

By default, the service binds to loopback and signs in a local member. Use `PORT=8200 make up` to change the port. If you set a custom `RELAY_STATE`, use the same absolute directory for initialization, startup, and shutdown. Consult `web.log` and `worker.log` in that directory. Django serves the built frontend; after frontend changes, run `make down && make build && make up`.

`RELAY_STORAGE=services` uses separate PostgreSQL and Redis instances. Set `PGHOST`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, and `REDIS_URL`. This mode does not sign in automatically. The integration script starts test services only in a random temporary directory. Never point test processes at a production database.
