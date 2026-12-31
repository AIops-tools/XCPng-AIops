# Live verification — xcpng-aiops

## Deployment guidance — v0.11.4 (2026-12-31)

Explain how to inject the master password at launch and protect process environments, legacy files and backups. Recommend trusted certificates and verified TLS for remote connections.

Documentation review only. The examples describe deployment choices. They do not change defaults, enforce access controls or establish new live verification. Runtime and governance code are unchanged.

References include [OWASP Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html).

## Response integrity — v0.11.3 (2026-12-29)

Reject empty, null or undecodable JSON reads with an explicit API error. Keep legitimate empty write acknowledgements. Report VM pressure gaps, missing host patch data and capped RCA inputs explicitly. With incomplete evidence, healthy is null unless a fault is known. Preserve positive findings and bare XO action acknowledgements.

Local regressions in `tests/test_response_integrity.py` exercise HTTPX response decoding with a mock transport. No new live deployment verification is claimed. These checks cover the tested paths and do not validate every upstream response schema.

References include [HTTP 204 semantics](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.5), [JSON syntax](https://www.rfc-editor.org/rfc/rfc8259.html#section-2). The decision to require data for a JSON read is a client contract.

## ✅ Live-verified against real XCP-ng 8.3 + Xen Orchestra (2026-08-01)

Verified end-to-end against a **real XCP-ng 8.3.0 host** (nested-KVM lab)
managed by a real Xen Orchestra (`/rest/v0`, personal token) — reads
cross-checked against `xe` on the host, and the full write → audit → undo loop
closed on real objects. **Four real bugs, all fixed and regression-tested;
three of them meant the affected call could never have worked against a real
XO.**

### The action-path audit (the highest-suspicion code)

Every REST path the tool constructs was probed against the live XO **and**
reconciled with XO's own OpenAPI spec (`/rest/v0/docs/swagger.json`, 223 paths):

| Tool path | Live result | Verdict |
|---|---|---|
| `POST /vms/{id}/actions/snapshot` | 201 | ✅ correct |
| `POST /vms/{id}/actions/start` / `hard_shutdown` | 204 | ✅ correct |
| `POST /vms/{id}/actions/clean_shutdown` / `clean_reboot` / `hard_reboot` | 500 on VM state | ✅ route exists |
| `POST /vms/{id}/actions/migrate` | 422 schema | ✅ route exists |
| `DELETE /vm-snapshots/{id}` | 200 | ✅ correct |
| `GET /hosts/{id}/missing_patches` | 200 | ✅ correct |
| **`POST /srs/{id}/actions/rescan`** | **404** | 🔴 **does not exist** → `scan` |
| **`POST /vm-snapshots/{id}/actions/revert`** | **404** | 🔴 **does not exist** → VM-level `revert_snapshot` |

### Bugs found and fixed

1. **🔴 Two auth methods sent at once broke EVERY call.** The client sent both
   `Authorization: Bearer <token>` and `Cookie: authenticationToken=<token>`
   ("so one client works across XO versions"). Current XO rejects that with
   `400 "Having multiple authentication methods is not supported, please choose
   one"`. Verified live: cookie alone → 200, Bearer alone → 401, both → 400.
   Fixed to send the **cookie only**.
2. **🔴 `sr rescan` could never succeed** — XO names the action **`scan`**;
   `rescan` 404s and is absent from the spec. Fixed; live-verified (204).
3. **🔴 `snapshot revert` could never succeed** — revert is a **VM-level**
   action, `POST /vms/{vm}/actions/revert_snapshot` with `{"snapshotId": ...}`
   in the body. The tool posted to `/vm-snapshots/{id}/actions/revert` (404).
   Fixed (resolving the parent VM from the snapshot's `$snapshot_of`, and
   failing loudly rather than guessing when it is absent); live-verified (204).
4. **A halted VM reported a `host` that is not a host.** XO overloads
   `$container`: the resident host while running, the **pool id** when halted.
   The tool mapped it straight to `host`, so a halted VM advertised a uuid that
   resolves to no host. Now `null` when the VM is not resident on a host.

### Live loop that passed after the fixes

`doctor` (1 pool managed) · `overview` (1 pool / 1 host 8.3.0 / 1 VM Halted /
4 SRs — matching `xe`) · `vm|host|sr|pool list` · `snapshot create` → real
snapshot confirmed by `xe snapshot-list` → `undo apply` → **snapshot gone from
the host** (`effectVerified: true`) · `sr rescan` (204) · `snapshot revert`
(204) · `host missing-patches` (real patch list). Every governed write landed an
audit row, including an honest `sr_rescan | error` for the pre-fix 404.

> **Lab recipe:** XCP-ng 8.3 installs unattended under nested KVM via a remastered
> ISO (answerfile on the dom0 kernel cmdline). Three traps: the installer needs a
> **≥46 GB** primary disk; you must **preserve the ISO volume label** (the
> installer locates its package repo by label, so `-V` renaming makes it fail with
> an empty disk); and drop `console=tty0` so the installer's TUI/errors reach the
> serial log. XO must run with `--network host` — a Docker-bridge container cannot
> reach libvirt's NAT network.

---

## Earlier partial run — connection/auth/reads only (superseded by the above)

Verified the **connection + auth + read layer** against a real Xen Orchestra
(`/rest/v0`, `ronivay/xen-orchestra`, personal token):

- **🔴 The client sent TWO auth methods at once** — both
  `Authorization: Bearer <token>` and `Cookie: authenticationToken=<token>`
  ("so one client works across XO versions"). Current XO **rejects that** with
  `400 "Having multiple authentication methods is not supported, please choose
  one"`, so doctor and every read failed. Verified against the live REST:
  `Cookie` alone → 200, `Bearer` alone → 401, both → 400. Fixed to send the
  **cookie only** (portable across all XO 5.x); regression-tested.
- After the fix: `doctor` connects (token auth over the real `/rest/v0`);
  `overview`, `vm list`, `sr list`, `host/pool list`, `backup jobs`, `task list`
  all return correctly and handle an **empty** XO gracefully — proper truncation
  envelopes (`{items, returned, limit, truncated}`), no crash-on-empty.

**This gap is now CLOSED** — see the full run above, which stood up a nested
XCP-ng 8.3 host, connected it in XO, and exercised every action path against real
objects.

---

Remaining gaps: **backup jobs/logs against real backup runs** (no backup
repository was configured), **multi-host pool** behaviour (HA, migration between
hosts), and **RCA on a loaded cluster** (the lab host was idle, so the vm-health /
sr-usage analyses had no real fault to find).

The action names have now been reconciled against a live XO and its OpenAPI spec
(see the table above) — **two of them were wrong**, which is exactly the drift
this section used to warn about. Re-run that reconciliation against any new XO
major release before assuming the paths still hold.

The checklist below defines what a live verification run must cover. It is
deliberately checklist-shaped so the result is reproducible and auditable — not a
subjective "seems fine".

## What the mock suite already guarantees

- Every module imports; the CLI builds; every MCP tool carries the
  `@governed_tool` harness marker (`tests/test_smoke.py`).
- The four RCA analyses (`vm_health_rca`, `sr_usage_rca`,
  `backup_failure_rca`, `pool_patch_ha_posture`) are unit-tested against
  synthetic XO payloads, including their thresholds, classifications and
  rankings.
- Write tools carry the correct risk tier and record the correct inverse undo
  descriptor against a mocked connection: `vm_start` ↔ `vm_stop`;
  `vm_migrate` records migrating back to the **captured** source host;
  `snapshot_create` records deleting the **real** snapshot id XO returned.
- `snapshot_delete` / `snapshot_revert` are `high` risk, capture BEFORE state,
  and honestly record **no** undo.
- `dry_run=True` on every write returns a preview, records no undo, and makes no
  write call. It MAY read — that is how it evaluates guards and resolves ids —
  and it is audited like any other governed call, on the CLI as well as MCP.
- `vm_stop` refuses the target's declared `xo_self_vm_uuid` on both the MCP and
  CLI paths and on `dry_run` too, refuses no other uuid, and refuses nothing
  when undeclared. The IP hint never blocks on either path.
- `vm_migrate` stashes the pre-move source host via `capture_prior_state`
  BEFORE the POST, so the inverse is recorded even when the response is lost.

What it does **not** guarantee: that those REST paths, XO action names, RRD
stat shapes and backup-log field names exist as modelled on any real XO build —
the mock suite passed 100% while two action paths 404'd on every real XO. The
VM/SR/host/snapshot paths are now live-confirmed (see the table above); **RRD
stat shapes and backup-log fields remain unconfirmed**.

It also does **not** guarantee that stopping the Xen Orchestra VM is prevented.
The guard is exact but opt-in: with no `xo_self_vm_uuid` declared on the target,
nothing is refused. XO's REST API has no self endpoint and its static token
carries no claims, so this cannot be discovered today, and the tool fails open
rather than guess. The IP-based `selfVmHint` in the dry-run is advisory only —
it is silent without the guest agent and fires on every VM behind a shared
proxy or NAT. A live run should confirm both: that the declared uuid is refused
and that an undeclared target is not.

## Prerequisites for a live run

Live verification is **not** as cheap as a container here — you need a real
XCP-ng host (or nested XCP-ng) plus a Xen Orchestra instance:

- **Xen Orchestra 5.x** with the REST API `/rest/v0` enabled — XO from sources
  or the Xen Orchestra Appliance. XO is the management plane; per-host XAPI is
  out of scope.
- At least one XCP-ng host in a pool. A **two-host pool** is needed to cover
  migration and version-skew findings; a single host still covers most boxes.
- An XO **authentication token** with least privilege, and a **throwaway test
  VM** you are willing to stop, reboot, snapshot, revert, and migrate.

Never verify against production VMs.

```bash
uv tool install xcpng-aiops
xcpng-aiops init      # XO URL + token, stored encrypted
```

Record the XO version and the XCP-ng version — this tool's main risk is
version drift, so a result without versions is not a usable result.

## Verification checklist

Tick every box. A box that cannot be ticked is a verification gap — record it,
do not silently pass.

### 1. Connectivity (the fastest live gate)
- [ ] `xcpng-aiops doctor` → all green: config, encrypted secret store, XO
      reachable over `/rest/v0`, and a real pool count returned.

### 2. Reads return real, well-shaped data
- [ ] `xcpng-aiops overview` → pools, hosts, VMs by state and SRs match the XO
      UI; no crash on fields this XO release omits.
- [ ] `xcpng-aiops vm list` / `vm get <uuid>` → real VMs with populated uuid,
      name, power state, host and guest-tools status.
- [ ] `xcpng-aiops vm stats <uuid>` → RRD series parse into usable numbers
      (the RRD payload shape is a likely drift point).
- [ ] `xcpng-aiops host list` / `host get <uuid>` / `host missing-patches
      <uuid>` → the patch list matches what XO shows for the host.
- [ ] `xcpng-aiops pool list` / `pool get <uuid>` → real pools.
- [ ] `xcpng-aiops sr list` / `sr get <uuid>` / `sr vdis --sr <uuid>` → SR
      sizes match the XO UI; `--orphaned-only` returns genuinely unattached
      VDIs (no false positives).
- [ ] `xcpng-aiops snapshot list` → existing snapshots are listed with real ids.
- [ ] `xcpng-aiops backup jobs` / `backup logs -n 20` → real XO backup jobs and
      runs (the `/backup/logs` shape is a likely drift point).
- [ ] `xcpng-aiops task list` → in-flight XO tasks appear.

### 3. RCAs judge correctly against reality
- [ ] `xcpng-aiops vm health-rca` → a deliberately halted or paused test VM is
      flagged with the right cause; a healthy VM is not (no false positive).
- [ ] `xcpng-aiops sr usage-rca` → the near-full (≥85%) and critical (≥95%)
      thresholds fire against measured SR fullness; overcommit and orphaned-VDI
      reclaimable bytes are plausible.
- [ ] `xcpng-aiops backup failure-rca` → a genuinely failed backup run is
      classified into the correct bucket (vdi-chain / quiesce / transport /
      storage-full), not "unknown".
- [ ] `xcpng-aiops pool posture` → missing patches, pending reboots and version
      skew match the XO UI for the pool.

### 4. A reversible write + its undo (governance closes the loop)
- [ ] `xcpng-aiops vm stop <test-vm> --dry-run` → prints the API call, changes
      nothing.
- [ ] `xcpng-aiops vm stop <test-vm>` → the VM actually stops; the result
      carries an `_undo_id`; a row lands in `~/.xcpng-aiops/audit.db`.
- [ ] `xcpng-aiops undo apply <id>` → the recorded inverse (`vm_start`) runs and
      the VM comes back up.
- [ ] `xcpng-aiops snapshot create <test-vm> verify-snap` → the recorded undo
      names the **real** snapshot id XO returned (not a guessed one); `undo
      apply` deletes exactly that snapshot.
- [ ] Two-host pool only: `xcpng-aiops vm migrate <test-vm> <other-host>` then
      `undo apply` → the VM returns to its **captured** original host (proves
      the source host was captured, not guessed).
- [ ] `xcpng-aiops sr rescan <sr-uuid>` → completes and is audited as a low-risk
      write.

### 5. Governance records, it does not gate
- [ ] A `high`-risk op (`snapshot delete` or `snapshot revert`) runs with no
      approver set — the skill does not gate it — and lands an audit row with a
      descriptive `risk_tier` (`review`) and **no** undo token (it is
      irreversible and says so).
- [ ] Setting `XCPNG_AUDIT_APPROVED_BY` / `XCPNG_AUDIT_RATIONALE` annotates the
      audit row with who/why; it neither blocks the call nor is required.
- [ ] Every CLI write lands the same audit row the MCP path does — there is no
      unaudited entry point.
- [ ] A tight poll loop trips the runaway budget guard rather than hammering XO.
- [ ] A failed operation is audited with `status=error` and records no undo.

### 6. Async XO tasks are polled, not re-issued
- [ ] A long action (migrate, or a snapshot of a large VM) is tracked via
      `xcpng-aiops task list` to completion without the action being re-issued.

### 7. Cleanup
- [ ] Delete the test snapshots; confirm each delete is audited and tagged
      `high`.
- [ ] Return the test VM to its original host and power state.
- [ ] Remove the throwaway XO token from the secret store
      (`xcpng-aiops secret rm <name>`) and revoke it in XO.

## Criteria to consider it live-verified

Record this tool as live-verified **only when all of the following hold**:

1. Every checklist box in sections 1–5 and 7 is ticked against at least one
   real XO instance, with the **XO version and XCP-ng version recorded**
   (e.g. "verified on XO 5.x / XCP-ng 8.3").
2. Sections 4 (migration) and 6 are either ticked, or recorded as explicit
   named gaps if only a single-host pool was available — never quietly skipped.
3. Every REST path or action-name mismatch found during the run is fixed and
   covered by a regression test, and the XO version where it differs is noted.
4. The run is written up in this repo's release notes with the date and
   version, matching how the line records its other live-verified tools.

Until then this document stands as the accurate statement of status.

## Notes for maintainers

- `xcpng-aiops doctor` is the single fastest live entry point; start there.
- Expect the first failures at the **action endpoints**, not the read
  endpoints — XO renames actions between releases more often than it changes
  object shapes.
- The verification story for the whole product line is tracked centrally; add
  this tool's result there once green so the verification-debt ledger stays
  accurate.

## Governance hardening — local synthetic verification (2026-10-30)

The shared governance tests exercise a durable `pending` row before a write, refusal when the audit DB cannot persist that row, a visible pending row after finalization failure, explicit reconciliation to `unknown`, async/preview parity, result minimization, and metadata-only telemetry with `AIOPS_WORKFLOW_ID`. The tests use a temporary SQLite DB and synthetic tools; they do not claim a new live upstream write was performed. Existing audit rows and rotated archives from earlier releases are not automatically scrubbed. A pending intent from another process is never auto-reconciled. On POSIX the rotation/intent lock spans processes; on Windows it currently protects only threads in this process.


## MCP execution outcome consistency — 2026-12-27

The shared adapter now executes the SDK tool callable once without result
conversion, waits for the original governed value to complete audit/undo,
then uses SDK metadata conversion and projects explicit execution errors or
outcomeUnknown into isError=true. Ordinary business lists or strings are not
classified by searching their content. Legacy list/text failures have internal
carriers; JSON shapes are retained. Unknown list failures add outcomeUnknown
and the existing verify-before-retry note to their error item. Audit keeps
summary-only error/unknown metadata and does not record false failure undo.
This corrects implementation of the existing outcome contract; no authorization
switch, approval gate, audit bypass or automatic retry was introduced.

The new test_mcp_execution_outcomes.py regressions fail against this repository's
pre-fix HEAD. They cover explicit unknown without an error field, null and
nested item-error successes, raw value compatibility and real stdio sessions.
A synthetic mutation checks durable pending intent before its one execution,
final audit status and no undo on failure. Synthetic failures use this tool's
own existing exception classification; no production requests or faults are
involved. Read-only previews have no uncertain-exception handler and skip that
specific case while still testing explicit unknown result projection. These
are local protocol tests, not newly claimed live platform acceptance.

Release validation for 0.11.1: 386 passed in 185.85s (0:03:05). Ruff, Bandit (zero Medium+)
and all five root gates passed. Fresh outside-checkout wheel installation with
site-packages imports and the resolved MCP SDK passed the outcome suite;
additional declared-return-schema regressions passed in source and installed
environments. This is local protocol evidence, not new live platform testing.


## CLI input and current documentation — 2026-12-29

The new `test_cli_secure_inputs.py` contract covers encrypted stdin storage,
hidden-prompt compatibility, legacy argv warnings on stderr, whitespace and
line-ending handling, bounded reads, and failure before password resolution
or storage for invalid inputs. These use synthetic credentials and isolated
stores; they add no live platform acceptance or production fault evidence.
The original credential path failed the new regressions before the correction.

Current installation examples and capability claims were reviewed separately
from historical verification records. Vendored governance source, platform
operations, authorization, risk levels, budgets and undo design are unchanged.
Full release validation and actual channel acceptance are recorded separately.

Release-candidate validation after the 0.11.2 bump: the locked full
suite passed (430 collected cases), Ruff passed, and Bandit reported zero
Medium-or-higher findings. A fresh outside-checkout installation of the built
wheel matched all Python source hashes and passed the MCP outcome tests.
All 35 tool suites and all five handbook gates passed for this batch.
