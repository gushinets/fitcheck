# DEV-1022 Payment Portal registration handoff

Local Stage A verified. Shared HTTPS acceptance remains blocked.
Issue: [DEV-1022](https://linear.app/paveldik/issue/DEV-1022).

The shared [Portal onboarding matrix](https://github.com/gushinets/payments-portal/blob/af4e3aea3be72082fdf4be9533aeb60e4c892e65/docs/integrations/fitcheck-onboarding-matrix.md)
records the cross-service settings, local results and remaining gates.

Inspected Portal revision: `5e338f9716b65be48b7ec960b79f435dca6f991c`.
Inspected FitCheck revision: `45e25db8d5a905cf6a0eab17b6c4a6389e8c19a0`.
Both worktrees use `codex/dev-1022-integration-research`.

## Existing implementation

- [HTTP client](../../backend/src/fitcheck_backend/integrations/anytoolai/client.py)
  implements V2 exchange and introspection, strict scoped responses, no redirect
  following and a bounded request timeout. Reuse it for early registration.
- [Settings](../../backend/src/fitcheck_backend/config.py) already define
  `FITCHECK_PORTAL_API_URL`, `FITCHECK_PORTAL_AUTHORIZE_URL`,
  `FITCHECK_PORTAL_SERVICE_KEY`, `FITCHECK_PORTAL_CONSUMER_ID`,
  `FITCHECK_PORTAL_TENANT_ID`, `FITCHECK_PORTAL_REGION`,
  `FITCHECK_PORTAL_CREDENTIAL_KEY` and `FITCHECK_PORTAL_CREDENTIAL_KEY_ID`.
- [Callback](../../app/auth/portal/callback/route.ts) is fixed at
  `/auth/portal/callback`. It clears the fragment before browser requests.
  Credentials remain server-side.
- [Cookie relay](../../lib/backend/relay.ts) forwards browser `/v1/*` operations
  through `/api/backend/*`; it is not an internal service bearer transport.
- Follow [auth cutover](portal-auth-cutover.md), including migration 0019,
  encrypted credential storage and deployment of compatible web/API versions.

## FitCheck work and blockers

| Area | Current source support | Next owner / action |
| --- | --- | --- |
| Identity registration | Client and callback implemented; real environment not verified | DEV-1022: confirm consumer/source/product proposals `fitcheck`, candidate scope `anytoolai/ru`, HTTPS origins and key references |
| Manifest V1 and reverse authentication | No manifest route in registered API or exported OpenAPI | DEV-1020: extend `integrations/anytoolai`, define reverse key/permission settings and producer |
| Snapshot V3 / invalidation | Not supplied by the existing login client/API | DEV-1023: durable floors, receiver and access decision interface |
| Replay safety | Separate product acceptance | DEV-1021 before metered execution |
| Allowance usage / exhaustion | Existing local quotas do not establish the Portal allowance contract | DEV-1024: agree exact endpoint ownership and durable usage/exhaustion implementation |
| Cabinet entry | Callback is not the launch URL | DEV-1025 / Portal DEV-964 |

The proposed test metric `fitcheck.analyses`, unit `analysis`, still requires
owner confirmation and does not decide commercial charging. Reverse key,
permission and paid-enable settings have no confirmed FitCheck names yet;
do not copy another product's generic `PORTAL_*` settings and assume support.

## Environment agreement

**Stage A (login only).** The only public inbound route FitCheck needs to
register for Portal is the fixed website callback `/auth/portal/callback`.
Keep all `/internal/` paths blocked on external ingress as required by the
[operations runbook](../../ops/RUNBOOK.md#dokploy-tls-и-прокси).
FitCheck's API calls Portal for code exchange and introspection. Neither
operation requires an inbound service route on FitCheck.

Align `FITCHECK_AUTH_WEB_BASE_URL`, `FITCHECK_ALLOWED_ORIGINS` and the website's
`FITCHECK_WEBSITE_ORIGIN` with the registered HTTPS origin. Configure the
server-only `FITCHECK_BACKEND_URL` separately. Never send service credentials
through the browser relay.

**Later stages (Portal to FitCheck).** Once the corresponding handlers and
permissions are ready, use a private route for the same registered HTTPS
origin. Allow only authorized Portal traffic to reach the specific enabled
`/internal/v1/` endpoints directly on the FitCheck API. Require the separate
Portal-to-FitCheck credential and check scope at the API. Keep the external
ingress block in place. If private routing is unavailable, leave reverse
integration disabled.

**Deployment checks.** From the public network, verify that the callback
reaches the website and ingress rejects internal paths before they reach
the API. For each enabled reverse endpoint, separately verify that Portal
can call it over the private route and that the API rejects a missing
credential or a credential for the opposite direction.

Use two distinct service keys, one per direction; the existing
`FITCHECK_PORTAL_SERVICE_KEY` sends FitCheck-to-Portal requests. The local
credential encryption key is a third, separate secret. Record approved secret
store references privately; never values in docs or tickets.

Start with login-only registration and an empty product scope if manifest is
not ready. Do not request `access-snapshot:read` until the durable invalidation
receiver is implemented and tested; registration enrolls recipients immediately.
Raise policy revision when adding products or permissions. Preserve other
products and their Portal registry entries.

## Initial research verification

Baseline `tests/auth/test_portal_client.py`: **27 passed** in the existing local
backend environment against this worktree. Dotenv loading was disabled and
no cache/bytecode writes were requested. The tests use HTTP fixtures, not a
running Portal. No real login, HTTPS ingress, deployment, manifest or paid
acceptance was run. Existing source support is not deployed conformance.

At research time the broader checks were deferred to implementation.
This handoff changes documentation only. Follow the shared
[acceptance checklist](https://github.com/gushinets/payments-portal/blob/main/docs/integrations/acceptance-checklist.md)
and record real per-criterion evidence before closing DEV-1022.

## Local acceptance, 2026-12-29

Passed 61 backend auth tests. The joint Docker run used the application
revisions above, isolated PostgreSQL databases, an HTTP loopback origin
and disposable credentials. No FitCheck application change was needed.
Build the backend from a Git archive with core.autocrlf=false on Windows
so the Linux runtime script retains LF endings.

Passed Chromium login for two synthetic users with preverified email,
fixed callback, session isolation, guest-disabled outage denial, recovery
and parent revocation. The FitCheck response and storage checks passed.
Portal parent storage failed the broader requirement (DEV-1090).
Separate Portal HTTP checks passed for V2 identity, verifier, wrong consumer,
replay and expiry. The catalog comparison used a simulated Kernel.

Blocked for HTTPS acceptance until a deployment, approved identifiers,
scope, public routes and private key references are available. No real
manifest, paid receiver or usage acceptance ran. Keep the product scope
empty and the reverse direction disabled until the corresponding gates
in the shared matrix pass. Cabinet entry remains separate.
