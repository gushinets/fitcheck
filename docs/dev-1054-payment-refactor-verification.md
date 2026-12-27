# DEV-1054 architectural payment refactor: verification

Scope: changes after `0c059c0` on the existing `DEV-1054` branch / PR #47. Reference architecture: merged PR #46 at `58a06e0`. See [protocol and limitations](dev-1054-payment-proof.md).

## Stabilization boundary after `4940257`

This section is the current verification contract; the chronological sections below retain their original results. Linear DEV-1054 and the existing PR diff were rechecked. This change touches only the internal payment lexer/linker, related tests and these documents. Public API/OpenAPI, database/migrations, auth, quotas/cost accounting, provider gateway, Fit Score, frontend, URL extraction, dependencies and CI configuration are unchanged.

Root cause: a suffix-dependent source-range heuristic ran before hard lexical range constraints, and multiplier attachment, word boundaries and line boundaries used inconsistent definitions. It both allowed `$5` to escape `$5–10k` and dragged independent quantities into money. A clipped `Million` was also accepted from `Million-view`.

The existing v3 protocol is retained. Compact ranges and explicit upper currency take precedence; ambiguous association stays with the supplied proof. One shared numeric-literal attachment boundary handles scales across whitespace. Word compounds stay whole in both source tokenization and citation-boundary checks. No subject-matter words or semantic ownership rules were added.

The finite A/backend gate adds 15 positive cases: two compact monetary ranges, seven independent-quantity layouts, three compound-word layouts and three genuine wrapped-multiplier controls. They produce 38 direct/protocol checks, including original-context-edge forgeries, plus 30 account/guest HTTP checks. Before production changes the new module had **23 failed / 15 passed** on `4940257`. After the first production change it and every existing extraction test passed (**669 total**). The unchanged 69-reference corpus and its scorer tests remain B/semantic evaluation; supplied replies do not measure live model quality.

Only actual failures of this frozen gate are addressed. No additional language formats are pursued after it passes.

### Stabilization results

| Check | Result |
| --- | --- |
| New frozen module, before / after | 23 failed + 15 passed / 38 passed |
| Existing + new extraction tests | 669 passed |
| Backend unit / PostgreSQL | 2760 passed + 2 skipped / 645 passed + 3 skipped |
| Frontend | 2654 passed + 4 skipped |
| Local E2E | 13 passed + 2 headed-only skips |
| Original prepared references | 69/69, supplied outputs only |
| Build / TypeScript / ESLint | passed |
| OpenAPI / generated TS drift | unchanged |
| Scoped Ruff syntax/name / diff checks | passed |

A byte comparison against `4940257` preserves the 69-case JSON, all 997 historical decisions over 441 sources, all 88 HTTP variants and the archived test modules. Existing test assertions and expectations were not changed; the HTTP parameter list only adds the fixed 15 cases. The new current-iteration diff has six files: payment_amounts.py, payment_stability_cases.py, test_payment_stability.py, test_extraction_http.py and the two DEV-1054 documents. payment.py itself is unchanged: it already shares TOKEN and whole_words with the source index.

Acceptance evidence from the existing unit/HTTP/E2E suites covers all six Linear criteria: one text field without pre-entered title/skills and retained URL input; an editable draft; ranges/currency/fixed-vs-hourly/no-budget outputs; corrected values used only on explicit Fit Score action; source preserved on back/reload; busy/error/retry behavior; RU/EN demo/account flows. Text and analysis providers in these tests are captured/stubbed, not paid semantic evaluations.

Production size is nearly unchanged: 532 → 538 lines. An AST decision counter (If/IfExp/For/While/ExceptHandler/comprehensions plus extra BoolOp operands) changes 195 → 197 for the module, so total static branching grows slightly. The central constructor falls from 100 → 86; unit-following logic is shared instead of deeply nested in range linking. The small extra lexical checks keep compounds whole in both tokenization and evidence boundaries. Stability comes from fixed precedence and shared boundaries, not additional subject-matter exceptions.

Practical limits: a coherent semantic misassignment or shared-multiplier scope error may still pass the formal contract and fail semantic evaluation. No universal NLP guarantee is claimed. Live canaries/evaluation were not run because paid calls are forbidden. Native Windows-specific tests cannot run on macOS and are covered by final head CI. Two real-tab-visibility tests require the separate headed configuration and are skipped by the standard headless suite. No infrastructure/frontend changes were made to bypass these conditions. Final push and PR CI/Security are checked before completion; no merge or PR closure is performed.

### Confirmed review regressions after `fb19c79`

Only the two posted P2 findings are addressed. A compact connection can establish a mandatory pair, but does not by itself grow that complete pair into a three-bound range when an uncited quantity follows. Explicit additional currency evidence is still enforced. Dollar qualifiers no longer inherit ownership from an ISO word across LF/CRLF/CR; same-line foreign qualifiers remain protected.

The original 15-case stability matrix and its expected values are unchanged. Two confirmed inputs are isolated in `review_regression_cases()` and extend HTTP checks for account/guest by four cases. A new review module had 6 failures / 4 passes before production changes; after the fixes, the review module and original stability module pass 48/48, and all extraction tests pass 679. Controls reject cropped monetary bounds, discarded extra currency amounts and same-line CAD/MXN/PHP dollar fragments. No subject-matter dictionary, prompt, proof schema, public API, quota, provider, frontend, URL or infrastructure changes are introduced. No paid calls are made. Full local validation passes: 2770 backend unit / 2 skipped, 649 PostgreSQL / 3 skipped, unchanged prepared references 69/69, scoped Ruff syntax/name and diff checks. Frontend/E2E, native Windows, operations and API drift are rechecked by both final head CI triggers. Public contracts, UI, auth/quota/provider code, dependencies, migrations, source/URL behavior and historical fixtures are unchanged in this follow-up.

### Confirmed quantity-range regression after `f738c42`

The local unit check stopped at the operator after the first bound of `2–3 weeks`. It now inspects at most two quantity endpoints, only after an already complete monetary pair. This is bounded lexical lookahead, not recursive parsing or interpretation of delivery words. An intervening currency prefix prevents the lookahead, and a known currency suffix remains formal monetary evidence.

The exact reported source is added as one confirmed supplement; the original 15-case matrix, both earlier review inputs, 69 semantic references and historical expectations remain unchanged. Before production changes the review module had 2 failures / 12 passes. Controls ensure both currency-prefix and currency-suffix monetary ranges cannot be silently discarded, and the original budget cannot be cropped. No dictionaries, prompt, schema, public API, quota/provider, UI, URL, dependency or CI changes are introduced; no paid AI calls are made. Final local validation passes: review module 14/14, all extraction tests 683, backend 2774 / 2 skipped, PostgreSQL 651 / 3 skipped, unchanged prepared references 69/69, scoped Ruff syntax/name and diff checks. The extra loop is capped at two endpoints, so source indexing remains linear. Both final head CI triggers recheck frontend/E2E, native Windows, operations and artifact drift before completion.

### Confirmed single-budget regression after `aa77204`

The bounded quantity-range lookahead had been gated on an already complete monetary pair. That artificial restriction is removed: after a single `$500`, the final unit of `2–3 weeks` can now prevent automatic attachment to the budget. The existing compact-range and explicit-currency checks still run first and remain mandatory; lookahead stays capped at two endpoints with no recursion or term dictionary.

The exact scalar-budget source is the fourth isolated review supplement. The original 15-case matrix, earlier review inputs, 69 semantic references and historical expectations are unchanged. Before production changes the review module had 2 failures / 16 passes. Two controls accept correct compact/currency-marked ranges and reject their cropped single-amount proofs. No prompt, schema, API, quota/provider, UI, URL, dependency, infrastructure or CI changes are introduced, and no paid AI calls are made. Final local validation: 18/18 review checks, 687 extraction checks, 2778 backend unit tests and 653 PostgreSQL integration tests passed; the 69 prepared references still score 69/69. Original corpus files are byte-identical and the 15 frozen cases plus three prior review supplements retain identical outputs. Push CI, PR CI and Security are checked on the final commit before completion.

### Confirmed unspaced single-budget regression after `5f15515`

A compact separator incorrectly bypassed the existing quantity-range lookahead for `$500—2–3 weeks`, attaching the delivery range's first bound to the budget. The shared helper now reports the bounded quantity's arity (0/1/2), rather than losing that information in a boolean. A compact two-operand monetary pair remains mandatory when a single uncited unit/prose word follows; a following two-bound quantity can remain outside the selected amount even without separator whitespace. Explicit currency prefixes and model-selected joint ranges still have priority. No word lists, recursive parsing, prompt or proof-schema changes are introduced; source indexing stays linear with at most two lookahead endpoints.

The exact reported source is the fifth isolated review supplement and adds account/guest HTTP coverage. A control accepts `$500—800` and rejects its cropped `$500` proof; earlier compact/shared-multiplier and explicit-currency controls remain intact. Before production changes: 2 failures / 19 passes. After the fix: all 690 extraction checks pass. The original 15-case matrix and four prior supplements produce identical fixtures, and the 69-reference corpus, 997 historical decisions over 441 sources and 88 HTTP variants remain byte-identical. Offline prepared scoring passes 69/69; no paid AI calls are made. Local backend tests pass 2781/2781 (two platform/live skips); PostgreSQL integration passes 655/655 (three platform/live skips), including all ten account/guest review-supplement checks. Scoped Ruff syntax/name and diff checks pass. Both final-head CI triggers and Security are checked before completion. Production grows from 562 to 564 lines and adds one arity comparison, with no new loop, token vocabulary or asymptotic cost. The helper keeps structural information rather than adding a formatting exception. Changes are limited to the source index, regression fixtures/tests and these two documents; public API, AI limits/accounting, UI, URL, dependencies and infrastructure are unchanged.

### Confirmed compact-budget cropping regression after `49d4f57`

The quantity lookahead treated `800 — 2 weeks` as a following two-bound quantity and dropped the tighter `$500–800` monetary link. It now cannot cross a looser connector when preserving a compact monetary pair. Both the original pair and the lookahead use one shared source-layout predicate; ordinary separated relations retain their existing lookahead, and compact `2–3 weeks` after `$500—` still works. This is delimiter precedence, without interpreting delivery terms or adding unit dictionaries.

The exact reported source is the sixth isolated review supplement, including account/guest HTTP coverage. Direct checks accept the complete proof and reject the cropped one. A prepared-provider correction test rejects `$500`, consumes the second permitted reply and publishes USD 500–800, with one failed and one successful ledger row. Before production changes: 2 failures / 22 passes. All 693 extraction checks pass after the fix. Existing 15 frozen cases and five prior review supplements remain identical. All 69 semantic references, 997 historical decisions over 441 sources and 88 original HTTP variants remain byte-identical; supplied scoring passes 69/69. Full local backend validation passes 2784 tests (two platform/live skips), PostgreSQL passes 657 (three platform/live skips), scoped Ruff syntax/name and diff checks pass. Both final-head CI triggers and Security are checked before completion. No paid calls are made. Production grows from 564 to 576 lines, adding one conditional guard and extracting the existing compactness rule into a shared helper; no new loop, term vocabulary, schema or asymptotic cost is introduced. Only the source index, regression fixtures/tests and these two documents change; public API, prompt, quotas/accounting, UI, URL, dependencies and infrastructure stay unchanged.

1. Removed production semantic parsing: `PaymentContexts`, owners/anchors/currency_anchors/affix_ends, `TECHNOLOGY_HEADS`, semantic hourly and exclusion regexes and label dictionaries. `payment_context.py` and `payment_periods.py` are deleted. Formal tokens, supported currency normalization and the unit registry remain.
2. AI owns title/skills and payment meaning, purpose, ownership, type, period, ambiguity, PHP role and multiplier scope. It returns linked literal proofs rather than a free-text explanation.
3. Backend owns strict schema, exact linked citations, full tokens, formal range completeness, Decimal arithmetic, explicit multiplier links, currency denomination consistency, signs, bounds/maxima and contradictory structured fields.
4. Previous semantic gate cases moved to evaluation: 997 captured decisions / 441 source texts, all 88 HTTP variants and verbatim source modules retained. New A tests keep formal security invariants; B uses prepared proofs and explicitly disclaims live quality. C contains 45 gold/protocol examples and retained historical references; 99 negative-only historical sources are ungraded rather than fabricated gold.
5. Previous examples are represented in the evaluation corpus: RU/EN ranges, shared/mixed multipliers, codes with punctuation, cross-line currency/period, competing facts, PHP technology/currency, foreign dollar designations, multiple independent amounts and ambiguous/no-pay cases. Code no longer patches individual language expressions to make mocked semantic tests pass.
6. Architectural-refactor local checks: frontend 2642 passed / 4 skipped; backend 2404 passed / 2 skipped; PostgreSQL 567 passed / 3 skipped; 13 E2E passed / 2 headed-only skipped. Build, TypeScript, ESLint, OpenAPI/TS artifact drift and DB drift passed. Scoped Ruff syntax/unused-import checks passed. Prepared-response offline scoring passed (not live accuracy). Final head CI re-verifies the complete set. See the review follow-up below for the newer backend count.
7. Paid live model evaluation was not authorized or run. Native Windows and container/operations validation are performed by the head CI jobs, not native macOS execution.
8. Risks: coherent semantic mistakes remain possible despite valid quotations; the model can misassign role or multiplier scope. Rich proofs can exhaust unchanged limits. Historical negative-only cases still need complete gold annotation before accuracy grading. See protocol limits.
9. No changes outside DEV-1054 behavior: public API, DB, Fit Score, DEV-1053, profile, auth, billing rules, UI and URL/offline extraction remain unchanged. The generic structured-executor extension is opt-in only for text extraction.
10. Mandatory AI calls remain one; bounded invalid-output correction remains at most two total, with the same model, 1600-token output cap, 22s deadline / 20s attempt and existing spend reservations/settlement/recovery. Payment-only exhaustion may clear payment without another call; real provider and infrastructure errors remain errors.

Self-review additionally covered currency fragments (`USD` inside `USDX`), numeric identifiers, nested quote occurrence mismatches, qualified dollar fragments, borrowed currency from a different number, repeated `/h` range units, malformed nonpayment fields, fallback ledger costs and inherited test-fixture consumers for guest quota and competition persistence.

## Formal-validation review follow-up after `5de2a86`

All three P2 and both P3 findings were reproduced before the fixes. Currency-prefixed literals now preserve a leading minus sign; a suffix multiplier remains part of a number when checking a currency's direct attachment. The attachment index still checks plain numeric endpoints so it cannot hide an omitted multiplier. Decimal conversion failures become controlled validation errors and exercise the existing bounded correction / unpaid-draft fallback. Every evidence quote must contain a non-whitespace character without changing its exact source text. Historical HTTP references now retain empty expected payment objects, grading all 38 no-payment variants along with the other 50 rows.

Added 19 regression variants. The full local backend suite passes: 2423 passed / 2 skipped; the prepared-response offline scorer passes 45/45, and scoped Ruff and OpenAPI drift checks pass. PostgreSQL and head CI results are verified separately before reporting completion. The semantic architecture, public API and provider call/token/time/spend limits are unchanged. No paid model calls were made; supplied replies do not establish live semantic accuracy.

## Hyphen regression follow-up after `123c0d5`

Reproduced the rejection of a model-selected `$500` in both a hyphenated list and `Fixed budget - $500`. Formal sign rejection now applies to a joined ASCII minus or a mathematical minus, including currency-prefixed literals. A detached ASCII hyphen is ambiguous punctuation whose meaning stays with AI. The former `- USD 500` case is retained as a semantic-layer assertion rather than imposing a backend interpretation of a detached hyphen. No payment-purpose or list-language rules were added.

Eight new formal regression variants cover list/inline separators, CRLF/tab spacing and negative currency-prefixed literals. The full local backend suite passes: 2431 passed / 2 skipped; prepared-response offline scoring passes 45/45, scoped Ruff and OpenAPI drift pass. The P3 concerning conflicting historical HTTP reference outcomes is deferred from this production fix; historical-reference scoring is not an authoritative accuracy metric until those annotations are reconciled. The 45 curated cases remain separate. No paid model calls were made.

## Historical HTTP evaluation P3 follow-up after `6ea17e6`

HTTP reference grouping now prefers nonempty payment expectations for the same source. Empty contract-rejection results are not semantic successes when a nonempty expectation exists; sources with only empty expectations retain `{}` as their accepted result. This resolves the conflict in 8 of 36 source groups without modifying any of the 88 original HTTP variants. Production code, the AI prompt, extraction behavior and the curated corpus are unchanged.

Regression coverage checks all 88 variants under the new reference policy, explicitly rejects missing payment for `Budget: USD 500k`, accepts no payment for the empty-only `Budget: C$500` source, and verifies independence from input row order. The focused semantic-contract/scorer suite passes 57 tests; the full local backend suite passes 2434 tests / 2 skipped. Curated prepared-response scoring remains 45/45 (not live model accuracy). Scoped Ruff and diff checks pass. No paid model calls were made. Historical references still describe historical expectations rather than independently measured live accuracy.

## Formal-validation / eval coverage follow-up after `555a285`

Both P2 findings and both P3 findings were reproduced before correction. The formal number grammar and Decimal normalization now include narrow nonbreaking and thin grouping spaces, keeping a grouped suffix inside its complete number. Legacy URL/offline parsing is unchanged. The source range index accepts exact whole-word repetitions of the model-cited period as unit text, retaining all digits and range connectors. It does not interpret period wording or add a language dictionary. Period citation boundaries now refer to the full original source, so shortening context cannot turn `часть` into `час`. Offline evaluation requires a response for every selected case; missing/empty coverage is a CLI error instead of an empty successful report.

Added 17 regression variants, including TextExtractor supplied-reply tests for correct and cropped ranges, context-edge clipping, connector preservation, arbitrary quoted unit text, partial-word occurrences and complete/partial/empty offline responses. Full local backend: 2451 passed / 2 skipped. Prepared-response offline score: 45/45 (not live accuracy). Scoped Ruff, OpenAPI drift and diff checks pass. PostgreSQL and both head CI triggers are verified separately before completion. AI prompt, public schema, database, Fit Score and provider call/token/time/spend limits remain unchanged. No paid AI calls were made.

## List boundary / overlapping proof follow-up after `ec677a6`

Reproduced both P2 findings. Range grouping now retains connector positions and recognizes an ASCII hyphen preceded only by indentation on a new line and followed by horizontal space as a list-item boundary. Repeated period evidence cannot join the preceding rate to that item. Same-line range dashes, a range dash at the end of a line, and explicit en-dash ranges retain completeness checks. This is a layout boundary, with no interpretation of the following item's purpose.

Residual-expression validation now consumes the union of evidence intervals, extending coverage for overlaps instead of skipping a larger overlapping quote. Currency `USD` and period `USD/hr` can therefore overlap without losing `/hr`; full numeric and range checks still apply before residual validation. Added 11 regression variants, including supplied TextExtractor replies for LF/CRLF/tab-indented lists, nested and disjoint currency/period quotes, and rejection of cropped ranges or list items cited as one range. Full local backend: 2462 passed / 2 skipped; extraction suite: 371 passed. Scoped Ruff, OpenAPI drift, diff checks and 45/45 prepared offline responses pass. PostgreSQL and head CI are verified separately before completion. AI prompt, public API and call/token/time/spend limits remain unchanged. No paid AI calls were made.

## Wrapped ASCII range P3 follow-up after `b866ffe`

Resolved in this PR. A newline followed by `- ` is treated as an ambiguous boundary, not a categorical list classification. The existing model-selected `shape="range"` and exact amount quote can join it only when that quote contains both complete source numbers. A single-payment proof still does not join the next item. All mandatory adjacent range bounds, number completeness, currency and arithmetic checks remain enforced; unrelated prose cannot form a range.

Added 8 regression variants: LF/CRLF/indented wrapped budgets succeed in TextExtractor with one supplied reply, mandatory bounds cannot be cropped across the ambiguous boundary, and unrelated tokens cannot be skipped. The previous categorical rejection of a list-looking pair is now tested as semantic scope: the same layout can mean a range or independent facts, and coherent model mistakes must fail semantic evaluation rather than trigger a purpose dictionary. The original correct single hourly rate before client-spend text still succeeds. Full local backend: 2470 passed / 2 skipped; extraction suite: 379 passed. Scoped Ruff, OpenAPI drift, diff checks and prepared offline responses (45/45) pass. PostgreSQL and both CI triggers are verified separately before completion. No prompt/schema/API changes, extra model calls or changed limits; no paid AI calls were made.

## Explicit word connector / full unit P2 follow-up after `a3414ef`

Reproduced both findings. Internal protocol/prompt v3 adds optional `rangeConnector` literal evidence. The model declares the relation (e.g. `and`); Python checks exact occurrence, full-source word boundaries, placement between both cited numbers, complete numeric components and equality to the residual expression. No `between` classifier or conjunction dictionary was added. A connector claimed with a single/cropped range is invalid. A coherent model reply that entirely omits an unfamiliar relation and claims a single budget remains a semantic error; the new gold case and scorer assertion detect it without introducing a backend NLP veto.

Literal unit normalization now recognizes `тысяча/тысячи/тысяч` as 1000 and `рубль/рубля/рублей` as RUB. Directly attached recognized currency words, like symbols, require currency evidence. Wrong 50–80 without the adjacent multiplier or denomination is rejected; explicit multiplier links still assign scope and arithmetic. These finite denomination equivalences do not determine payment purpose, period or ownership.

Added 31 regression variants, including forged/clipped/incorrect connector evidence, arbitrary quoted connector literals, full unit forms, missing scale/currency, TextExtractor one-call successes and two-call rejection/fallback, and account/guest HTTP coverage via the two new gold cases. All previous 45 curated cases and the 997/441/88 historical data are retained unchanged; curated gold/protocol cases now total 47. Local checks: 2501 backend passed / 2 skipped; 571 PostgreSQL passed / 3 skipped; 410 extraction tests passed; prepared offline responses 47/47. Scoped Ruff, OpenAPI drift and diff checks pass. Head CI re-verifies frontend, E2E, Windows and operations. Public API, database, legacy URL/offline parsing and provider limits remain unchanged (one normal call, at most two, 1600 output tokens, 22s total / 20s attempt). No paid AI calls were made; prepared replies do not measure live semantic accuracy.

## Currency punctuation / cross-line ownership / sign P2 follow-up after `274cc13`

Reproduced all three confirmed regressions. Currency evidence retains its exact source quote while coverage accepts an optional immediately adjacent denomination dot, including when either quote ends before it. Outside the amount, an uncited currency word is mandatory only for same-line numeric attachment; explicit cross-line currency evidence remains valid and ownership stays with AI. There are no checkout/support keyword rules. Negative-prefix validation is independent from model-created groups and checks the actual range-dash position: a mathematical minus or unary ASCII minus in a claimed mixed connector cannot be hidden by that connector.

Added 26 regression variants: USD/EUR/RUB quote/dot combinations, LF/CRLF/indented next-line requirements, explicit cross-line currency citations, signed first/second bounds, mixed connectors, and preservation of valid range dashes and hyphenated word connectors. A coherent wrong cross-line currency assignment is scored as a semantic failure. Full local backend: 2527 passed / 2 skipped; extraction suite: 436 passed; prepared offline responses 47/47. Scoped Ruff, OpenAPI drift and diff checks pass. PostgreSQL and both CI triggers are verified separately before completion. Currency/multiplier dictionaries, prompt, schema, public API and provider limits are unchanged; support for additional literal units is outside this regression patch. No paid AI calls were made.

## Cross-line symbols / negative enclosures follow-up after `977b558`

Both remaining findings are fixed here. Outside a quoted monetary expression the same-line requirement now applies uniformly to currency words and symbols. A symbol in a following requirement is not forced into the budget; explicitly cited cross-line currency remains valid. Existing currency and multiplier inventories are unchanged.

Source sign validation now shares one prefix checker and tracks negative parentheses/brackets/braces lexically in the full source, including nesting and clipped contexts. A connector or cropped amount quote cannot turn `−($800)` into positive 800. The scanner handles formal currency/scaling prefixes without interpreting words inside the group. Actual binary range dashes before positive grouping and unsigned grouping remain valid.

Added 30 regression variants: next-line symbols with LF/CRLF/indentation, explicit cross-line symbols, same-line mandatory units, nested/signed groups, source checks outside clipped context and positive grouping controls. Full local backend: 2557 passed / 2 skipped; prepared offline responses 47/47. Scoped Ruff, OpenAPI drift and diff checks pass. PostgreSQL and both head CI triggers are verified separately before completion. No prompt/schema/public API changes or increased provider limits; no paid AI calls were made.

## Manual-input error / title validation P3 follow-up after `1309200`

Both P3 findings were reproduced and fixed. The URL-error shortcut clears the previous error while switching to manual text, consistent with the existing mode cards. The private AI draft title now requires 2–300 stripped characters, matching service admission. A one-character title is corrected within the existing two-call maximum or produces `invalid_output`; it cannot escape into a misleading insufficient-description error or unpaid-title fallback.

Regression coverage exercises RU/EN shortcut transitions after both URL error codes, absence of the stale alert/retry label and successful manual submission. Service-level supplied-reply tests cover short/whitespace-padded titles, successful correction to a two-character title, exhaustion and ledger states. The unsupported `500 CAD` omission is retained strictly as semantic evaluation: one new gold case expects no payment and a deliberately wrong coherent budget fails its scorer. The previous 47 curated cases remain unchanged; prepared offline responses now pass 48/48. No payment parser, unit inventory or AI prompt changes were made.

Local checks: 2644 frontend passed / 4 skipped, 2563 backend passed / 2 skipped, 573 PostgreSQL passed / 3 skipped, targeted source component 13 passed and extraction suite 472 passed. Production build, TypeScript, ESLint, scoped Ruff, OpenAPI/TS artifact drift and diff checks pass. Fresh head CI verifies E2E/platform checks before completion. Limits, public API and DB remain unchanged; no paid AI calls were made. Coherent unsupported-currency mistakes remain a model-quality risk, not a new backend NLP classifier.

## Review: ambiguous quantity, persistence retry and evaluation portability

A canonical dash does not force the next number into the payment when that right operand has an unproven same-line word suffix. A model-selected range may still join both numbers; bare ranges and known formal/cited units retain mandatory endpoints. This fixes `Fixed budget: €500 — 14 days to deliver` without classifying delivery or quantity words. A new prepared gold case and a deliberately coherent wrong association make the semantic boundary explicit. All previous 48 curated cases and the 997/441/88 historical records remain unchanged.

The account source screen propagates draft-save failures to its inline retry. A successful text or URL extraction remains cached for that exact mode/input until saving succeeds; retry only resaves it, while edited input requires a new extraction. The cache is scoped to the current account and task. Tests exercise failed HTTP-503 persistence, no account refresh, identical resaved draft, URL reuse, and changed-source re-extraction.

The opt-in live evaluation uses the existing storage engine factory with SecretStr settings. Its wiring test supplies dummy credentials and a fake provider and forbids database connections. Corpus/response/report JSON uses explicit UTF-8, including historical-test and E2E readers; a cp1251-default simulation covers corpus reads and response/report roundtrips. No paid AI calls or live model accuracy measurements were made.

Local checks: 2648 frontend passed / 4 skipped, 2575 backend passed / 2 skipped, 575 PostgreSQL passed / 3 skipped, 484 extraction tests and 49/49 prepared offline replies. Production build, TypeScript, ESLint, scoped Ruff syntax/name checks, OpenAPI/TS artifact drift and diff checks pass. Both CI triggers and Security are checked on the pushed final commit. Public API, prompts, provider limits and database schema remain unchanged.

## Review: compound quantity suffix and multiplier before dollar

A tightly joined number-word compound such as `2-week` now uses the same model-owned ambiguity rule as the spaced quantity `14 days`. In `$500–$800 — 2-week delivery`, the two selected budget bounds remain mandatory, while the independent quantity does not extend the monetary component. Tests vary the intervening dash and use an unrelated compound word to avoid encoding delivery semantics.

A literal scale immediately attached to a selected numeric token is excluded from dollar-qualifier protection (`5–10k$`, `5k$–10k$`). The existing numeric attachment index establishes this exemption; multiplier proof, arithmetic and range completeness remain required. Negative tests preserve dollar-fragment rejection for C/R/MXN/ARS/AU/NZ/CAD qualifiers and reject an omitted multiplier. No currency/multiplier vocabulary, prompt, public schema or provider limits changed.

Local validation: 2596 backend passed / 2 skipped, 581 PostgreSQL passed / 3 skipped, 505 extraction tests and 52/52 prepared offline replies; scoped Ruff syntax/name and diff checks pass. Three prepared gold cases exercise one-call publication and account/guest HTTP admission. All previous 49 cases and the 997/441/88 historical records remain unchanged. Frontend code is unchanged; both CI triggers and Security are verified on the pushed final commit. No paid AI calls were made; prepared replies do not measure live semantic accuracy.

## Review: typographic compound hyphens

The existing number-word compound rule now treats U+2010 HYPHEN and U+2011 NON-BREAKING HYPHEN like ASCII hyphen. Twelve additional combinations retain both budget bounds before a compound quantity and reject a cropped single amount. No semantic word lists, proof schema or provider settings change. Local checks: 2608 backend passed / 2 skipped, 517 extraction tests, 52/52 unchanged prepared replies, scoped Ruff syntax/name and diff checks. Final head CI re-verifies PostgreSQL, frontend, E2E and platform checks; no paid AI calls were made.

## Review: explicit upper currency, leading decimals and percentage terms

An explicit currency prefix on the right operand keeps both range bounds mandatory even when prose follows (`$500–$800 total`). The dimensional ambiguity rule still separates uncited word/compound quantities, and now also percent-marked quantities, from the selected budget. These checks use literal token structure, without interpreting `total`, `upfront` or other task wording.

Leading-decimal literals `.5` / `,5` are complete numeric tokens. `$.5k` validates as 500 USD, while a proof cropped to `5k` is rejected; negative-sign protection remains active. Sixteen new combinations cover range preservation before prose, percentage spacing, decimal punctuation/precision and forged proofs, with two additional negative-sign variants. Four prepared gold cases exercise one-call publication and account/guest HTTP admission. All previous 52 curated cases and the 997/441/88 historical records remain unchanged; prepared offline replies pass 56/56. No prompt, public schema, unit vocabulary or provider limit changes; no paid AI calls were made.

Local validation: 2630 backend passed / 2 skipped, 589 PostgreSQL passed / 3 skipped, 539 extraction tests, scoped Ruff syntax/name and diff checks. Final head CI re-verifies frontend, E2E, Windows and operations for both push and PR triggers.

## Review: number-sign identifiers and currency names

A number explicitly marked by `№` is excluded from monetary components and cannot itself be cited as money. The following `500–800 ₽` remains complete without requiring the task identifier as an extra endpoint; partial budget proofs are still rejected. No task-label dictionary is used.

Literal denomination equivalences now include `евро`, `euro(s)`, `US dollar(s)` and `доллар/доллара/долларов США`. Multiword units are indexed as complete lexical spans, required when attached to the selected expression, and preserved across repeated bounds. Their constituent words cannot hide a minus or make another number's currency available to the budget. The existing physical-line rule still prevents uncited next-line requirements from assigning a currency. No semantic ownership/classification rules, prompt, public schema or provider limits change.

Twenty-three formal regression variants cover identifier spacing/dashes, partial/forged proofs, denomination aliases and omission, repeated units, negative signs, borrowing and next-line ownership. Five new gold/protocol cases pass one-call publication and exercise account/guest HTTP admission. All previous 56 curated cases and the 997/441/88 historical records remain unchanged; prepared offline replies pass 61/61. No paid AI calls were made.

Local validation: 2658 backend passed / 2 skipped, 599 PostgreSQL passed / 3 skipped, 567 extraction tests, scoped Ruff syntax/name and diff checks. Final head CI re-verifies frontend, E2E, Windows and operations for both push and PR triggers.

## Review: hash identifiers and wrapped currency units

The existing numeric-identifier boundary now handles `#` alongside `№`. Currency-unit indexing accepts the same whitespace as denomination normalization, including internal line breaks. Wrapped `US dollars` / `долларов США` therefore retain complete ranges and negative-sign scope; uncited currency starting on a later physical line still does not gain ownership automatically.

Twenty-three additional formal variants exercise both identifier signs, LF/CRLF/CR inside repeated denominations, partial ranges, negative prefixes, borrowing and next-line ownership. Two new gold/protocol cases cover the exact English task-number and wrapped-currency examples through one-call extraction and account/guest HTTP admission. All previous 61 curated cases and the 997/441/88 historical records remain unchanged; prepared offline replies pass 63/63. No unit vocabulary, prompt, public schema or provider limit changes; no paid AI calls were made.

Local validation: 2683 backend passed / 2 skipped, 603 PostgreSQL passed / 3 skipped, scoped Ruff syntax/name and diff checks. Final head CI re-verifies frontend, E2E, Windows and operations for both push and PR triggers.

## Review: numeric budget in a Markdown heading

Line-leading ATX heading prefixes (1–6 hashes, at most three leading spaces, then horizontal whitespace before numeric content) no longer mark a budget as an identifier. Attached `#1`, inline task markers and `№` retain identifier protection. Fourteen formal variants cover heading levels/indentation, LF/CRLF/CR, document-start headings, complete budget bounds and attached task numbers. The exact reported input is also a prepared one-call extraction and account/guest HTTP case. All previous 63 curated cases and the 997/441/88 historical records remain unchanged; prepared offline replies pass 64/64. No semantic word lists, unit vocabulary, prompt, public schema or provider limits change; no paid AI calls were made.

Local validation: 2698 backend passed / 2 skipped, 605 PostgreSQL passed / 3 skipped, scoped Ruff syntax/name and diff checks. Final head CI re-verifies frontend, E2E, Windows and operations for both push and PR triggers.

## Review: literal scale names and text-extraction quota copy

The existing SCALES equivalence table now includes `thousand`, `million` and the Russian `миллион/миллиона/миллионов` forms. Shared multiplier assignment and exact arithmetic use the unchanged proof protocol. Five regression variants admit the correctly scaled range and reject the same range with its multiplier omitted. Three new prepared gold cases exercise thousand/million publication and account/guest HTTP admission; all previous 64 cases and the 997/441/88 historical records remain unchanged. Prepared offline replies pass 67/67.

Text extraction now supplies its operation context to the shared error-message mapper. `quota_exceeded` displays a text-extraction limit in RU/EN, while the default Fit Score message stays unchanged. Source-screen tests assert the correct alert, retained input and absence of review publication; mapper tests cover backend and website errors in both languages. Public error codes, API contracts, quota accounting, AI prompt and call limits are unchanged. No paid AI calls were made.

Local validation: 2706 backend passed / 2 skipped, 611 PostgreSQL passed / 3 skipped, 2654 frontend passed / 4 skipped, targeted source/message tests 22 passed. Production build, TypeScript, ESLint, scoped Ruff syntax/name and diff checks pass. Final head CI re-verifies frontend, E2E, Windows and operations for both push and PR triggers.

## Review: scaled quantity following a monetary range

The existing ambiguity check now inspects the unit after the complete numeric literal, using the existing scale-attachment index. A number such as `2 million impressions` therefore does not automatically extend a selected `€500–€800` expression. No impression/ad/project vocabulary is consulted. Existing currency markers, cited period units, selected-range evidence and physical-line boundaries retain their roles.

Eight regression variants cover scalar/ranged budgets before thousand/million quantities with two unrelated dimensional words. Six controls preserve complete scaled monetary ranges with an upper currency prefix, a following currency name, or a terminal bare multiplier. Two prepared gold cases exercise one-call extraction and account/guest HTTP admission for the exact reported quantities. All previous 67 curated cases and the 997/441/88 historical records remain unchanged; prepared offline replies pass 69/69. Unit dictionaries, prompt, public schema and provider limits are unchanged. No paid AI calls were made.

Local validation: 2722 backend passed / 2 skipped, 615 PostgreSQL passed / 3 skipped, scoped Ruff syntax/name and diff checks. Final head CI re-verifies frontend, E2E, Windows and operations for both push and PR triggers.
