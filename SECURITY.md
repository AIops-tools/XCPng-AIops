# Security Policy

## Disclaimer

Community-maintained open-source project. **Not affiliated with, endorsed by, or
sponsored by Vates, the XCP-ng project, or the Xen Orchestra project.**
"XCP-ng", "Xen Orchestra", and "Xen" are trademarks of their owners. Source is
publicly auditable under the MIT license.

## Reporting Vulnerabilities

Report privately via a GitHub Security Advisory on
[github.com/AIops-tools/XCPng-AIops](https://github.com/AIops-tools/XCPng-AIops/security/advisories)
or email zhouwei008@gmail.com. Please do not open public issues for security
reports.

## Security Design

### Credential Management
- Per-target Xen Orchestra authentication tokens live **encrypted** in
  `~/.xcpng-aiops/secrets.enc` (Fernet/AES-128 + scrypt-derived key; chmod
  600), never in `config.yaml` and never in source. The master password is
  never stored — only a per-store random salt and the ciphertext are on disk.
- A legacy plaintext env var `XCPNG_<TARGET_NAME_UPPER>_TOKEN` is still
  honoured as a fallback with a deprecation warning (migrate with
  `xcpng-aiops secret migrate`).
- The token is sent in request headers (`Authorization: Bearer` and the
  `authenticationToken` cookie) at request time and held only in memory.
  Tokens are never logged or echoed; the config file holds only the XO URL,
  api_path, and TLS settings.

### Governed Operations
Every MCP tool runs through the bundled `@governed_tool` harness
(`xcpng_aiops.governance`):
- **Audit** — calls logged to a local SQLite DB when storage is available under `~/.xcpng-aiops/`
  (relocatable via `XCPNG_AIOPS_HOME`), agent-attributed, secret-redacted.
- **Token/runaway budget** — hard ceilings (`XCPNG_MAX_TOOL_CALLS` /
  `XCPNG_MAX_TOOL_SECONDS`) plus an on-by-default guard that trips a tight
  poll/retry loop, preventing unbounded API consumption (e.g. polling a slow
  task).
- **Risk tier** — a descriptive label on each audit row derived from
  `risk_level`; it gates nothing. `XCPNG_AUDIT_APPROVED_BY` /
  `XCPNG_AUDIT_RATIONALE` are optional annotations recorded on the row, never
  required and never blocking.
- **Undo-token recording** — `vm_start`/`vm_stop` record each other as
  inverses, `vm_migrate` records migrating back to the captured source host,
  and `snapshot_create` records deleting the REAL snapshot id XO returned.

### Destructive Operations
`snapshot delete`, `snapshot revert`, `vm stop`, `vm reboot`, and `vm migrate`
require double confirmation at the CLI layer and support `--dry-run`; the MCP
twins take a `dry_run` preview. Snapshot delete/revert are irreversible
(state loss), tagged `risk_level=high`, capture the BEFORE state for the audit
record, and record no undo token.

### SSL/TLS Verification
`verify_ssl` defaults to true; trust the issuing CA and keep verification enabled.

### Output Hygiene
All XO-API-returned text (VM/SR/host names, log messages, descriptions) is
passed through a `sanitize()` truncate + control-character strip before
reaching the agent.

### Network Scope
No webhooks, no telemetry, no outbound calls beyond the configured Xen
Orchestra REST API endpoint. No post-install scripts or background services.

## Static Analysis

```bash
uvx bandit -r xcpng_aiops/
uv run ruff check .
```

## Supported Versions

The latest released version receives security fixes. This is a preview (0.x);
pin a version in production.

## Audit availability and telemetry

Real writes first commit a `pending` audit intent. If audit storage is unavailable,
the upstream write does not start. If finalization fails after an upstream call,
the intent stays visible and further writes in that process are blocked. Check
that the process is no longer executing and verify server state before calling
`AuditEngine.reconcile_pending(audit_id)` to mark the intent `unknown`.

Reads and dry-run previews continue when audit storage fails, with a warning
rather than a durable row. New audit rows store outcome summaries instead of
full business responses; older rows and rotated archives are not rewritten
automatically. Parameter redaction still follows each tool's
`sensitive_params`. `AIOPS_WORKFLOW_ID` supplies a correlation ID, and optional
`AIOPS_TELEMETRY=1` emits metadata-only JSON logs. `AuditEngine.health()`
reports availability, write blocking, failure count, and pending intent count.
On POSIX the rotation lock spans processes; on Windows it is process-local.
