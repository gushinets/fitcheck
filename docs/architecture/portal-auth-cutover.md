# Payment Portal sign-in cutover

For DEV-1022 preparation, see the [registration handoff](portal-registration-matrix.md).
It distinguishes existing login support from pending manifest and paid integration.

Register the fixed website URL `https://<fitcheck-origin>/auth/portal/callback` with Payment Portal under DEV-1022. Use the same HTTPS origin for `FITCHECK_AUTH_WEB_BASE_URL` and the website relay. Configure the registered consumer, tenant, region, API origin, and localized authorization URL with the backend settings below.

- `FITCHECK_PORTAL_CONSUMER_ID`, `FITCHECK_PORTAL_TENANT_ID`, `FITCHECK_PORTAL_REGION`
- `FITCHECK_PORTAL_API_URL`, `FITCHECK_PORTAL_AUTHORIZE_URL`
- `FITCHECK_PORTAL_SERVICE_KEY` from the backend secret store
- `FITCHECK_PORTAL_CREDENTIAL_KEY` from the backend secret store, a separate 32-byte key encoded as 64 hex characters, and `FITCHECK_PORTAL_CREDENTIAL_KEY_ID`

Apply Alembic revision 0019 before switching the web and API together. Hold the existing database backup under the usual access controls. Legacy rows remain in place. Portal users get separate FitCheck owners scoped by consumer, tenant, region, and UUID. A database downgrade refuses to discard Portal-only account mappings. Use a separately approved data-preserving recovery procedure after first sign-in.

Set `FITCHECK_GUEST_ENABLED=true` to offer the demo or `false` to require sign-in before use. Restart the API after changing the value and validate both website states, guest-session creation, admission with a pre-existing guest cookie, and continued polling of an already admitted job with its live guest cookie. Keep the website and API on the same origin through the existing relay.

FitCheck logout revokes the local session even during a Portal outage. Each sign-in issues an opaque cookie under a distinct session-specific name. A delayed callback can only add its own retired cookie. FitCheck selects the cookie for the session attached to the current browser binding and removes previously observed session cookies on exchange. Each authorization start renews the binding with a separate HttpOnly cookie and an absolute deadline. FitCheck selects the newest valid renewal and removes previously observed renewal slots at each start. Delayed responses leave later slots intact. Losing the binding and its renewal requires a new sign-in. The fixed cookie name still works for existing sessions. Release the web relay and backend together so the relay forwards session-specific cookies. Logout leaves the cookie untouched so a delayed response cannot erase a newer sign-in. The demo explicitly selects guest mode for shared endpoints. Portal remains the identity authority and a signed-in Portal browser can authorize FitCheck again. DEV-1090 can independently change the Portal browser session. Repeat real acceptances after the Portal cutover. Portal compromise remains a residual identity risk.

Before enabling production traffic, test exchange, introspection, revocation, and account isolation against the registered test consumer. Verify the callback clears the fragment before its POST, cookies are Secure and HttpOnly, and access-token values do not appear in client responses, browser storage, or logs. Fixture tests cover the delegated contract locally. DEV-1022 supplies the environment required for real acceptance.

The entry cohort follows the earliest submitted page view carrying a variant. Report windows still use the clock-adjusted event time. A delayed earlier observation corrects the visitor’s existing cohort without changing event IDs or campaign attribution.

The API records Portal handoff after a successful authorization start and guest start after accepting a skill-suggestion or analysis job or completing a vacancy extraction. Both observations require an accepted server operation and signed website visitor proof. Browser telemetry cannot submit these milestones. Each counts once per visitor per environment.

The entry screen offers local sign-out when the initial Portal check or startup account data is unavailable. A failed logout retry uses the original session fingerprint. A definitive revocation on reload discards analysis intents for the revoked account only. FitCheck clears revoked delegated credentials immediately and retains the local browser binding until expiry or replacement so a reload can still recognize the revoked account. Expiry preserves them for reauthentication.

The demo funnel counts the first usable result from guest analyses linked at original admission using signed visitor proof. Admission and the association commit together. The report uses server publication evidence and keeps this step separate from browser-observed result views. Replaying a job does not change its visitor.

The login path budgets 120 ordinary CSRF requests and 60 Portal starts and exchanges per observed IP per 15 minutes. Local logout proof has a separate budget of 60 requests per observed IP in the same window. After an outage logout the entry screen uses the guest configuration already returned by the API.
