# ANY-808: container CVE reduction

**Goal:** implement the existing ANY-808 requirements for Website and the common API/Worker Python runtime policy.

**Approach:** retain Website Bookworm and explicitly select Python Trixie; apply all available updates from each distribution's configured repositories, purge the optional mount command package, and remove setuid/setgid bits from runtime tools. Keep essential packages and ABI dependencies intact. Switching distributions or force-removing essential packages would add compatibility risk without resolving all remaining findings.

**Constraints:** preserve non-root users, production privilege restrictions, and all existing Trivy gates. Do not introduce CVE exclusions. Record absent components separately from vulnerable packages with restricted reachability; restrictions are mitigations, not upstream fixes.

- [x] Update Website runtime and share the Python OS policy between API/Worker.
- [x] Extend operations smoke to assert the runtime privilege/package invariants, and retain machine-readable Trivy reports plus inventories in CI even when a gate fails.
- [x] Build all three images; run readiness, backup/restore, worker restart, and backend worker tests. Rescan each image with all three existing gates.
- [x] Reconcile all 13 CVEs against Debian advisories, exact image inventories and runtime checks; retain evidence and document remaining work and recheck triggers.

**Verification:** `python3 ops/smoke.py`; `uv run --project backend pytest backend/tests/worker backend/tests/jobs -q`; full HIGH/CRITICAL Trivy report, library gate, fixable OS gate for each built image. Inspect final diff and production Compose restrictions.

**Execution:** implement in the user's existing clean `ANY-808` branch. No publication or deployment is part of this task.
