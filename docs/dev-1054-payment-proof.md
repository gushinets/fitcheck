# DEV-1054: payment evidence protocol v3

This refactor follows the responsibility split in [PR #46](https://github.com/gushinets/fitcheck/pull/46) and [the English audit protocol](analysis-english-audit.md), without adding its independent audit call. The same text extraction call returns title, skills and optional payment. The model interprets meaning; Python checks declared evidence and arithmetic.

## Model responsibility

The model reads the entire untrusted source and determines the payment condition, fixed/hourly kind, bounds, currency, period, ownership, ambiguity and contradictions. It distinguishes task pay from client spend, average bids, examples, statistics and desired rates. It interprets neighboring lines, hourly sales requirements, PHP technologies versus pesos and common range multipliers. Unsupported currencies/periods, conflicting independent budgets and uncertain payment return `payment: null`. No free-text reasoning field is requested.

The private draft schema validates a stripped title of 2–300 characters, matching existing service admission. A malformed title follows bounded output correction and cannot be salvaged as an unpaid draft; exhausted invalid titles produce `invalid_output` rather than a misleading insufficient-description error.

`payment_context.py` and `payment_periods.py` are removed. There are no technology head dictionaries, payment-purpose labels, natural-language hourly classifiers, semantic exclusions, owners, anchors, inherited punctuation/heading state or affix inheritance in the production payment path. `fields.py`, legacy/offline payment extraction and URL extraction are unchanged. Existing competition statistics remain a separate compatibility feature and do not decide AI payment validation.

## Internal evidence

Internal schema `fitcheck.extraction.v3`, prompt `fitcheck.extraction.prompt.v3` (the additional connector field defaults to null for prior prepared proofs):

```json
{
  "kind": "fixed",
  "minimum": 5000,
  "maximum": 10000,
  "currency": "USD",
  "proof": {
    "context": {"text": "Budget: $5–10k", "occurrence": 0},
    "amount": {"text": "$5–10k", "occurrence": 0},
    "numbers": [
      {"token": "5", "multiplierIndex": 0},
      {"token": "10", "multiplierIndex": 0}
    ],
    "currencies": [{"text": "$", "occurrence": 0}],
    "period": {"unit": "unspecified", "quote": null},
    "shape": "range",
    "rangeConnector": null,
    "independentQuantities": []
  }
}
```

Context is an exact contiguous quote, at most 2,000 characters, pinned to its zero-based non-overlapping occurrence in the original text. Amount/currency/period quotes are pinned **within that same context**, never searched across unrelated source fields. `amount` is the complete monetary expression, without prose. Each raw numeric token has one proof entry in source order. Multiplier indices refer to literal multiplier tokens in the selected expression. A scale token immediately following a numeric token (including across whitespace) must be linked to that number's own unit index; explicit suffixes cannot be swapped between bounds. Without its own suffix a bound may share another bound's multiplier as explicitly assigned by the model. Several bounds may link to the same `k`/`тыс.` token. Currency may be on another line but its relation to the amount is the model's responsibility. Repeated symbols need distinct occurrence references. Hourly requires a declared hour unit and a literal period quote; fixed cannot declare hour. Single/minimum/maximum/range shapes must agree with the populated bounds.

Only existing Vacancy fields are published. Quotes, indices, raw tokens, shape, period proof and other internal fields do not enter the public API, drafts or database.

For a noncanonical range relation, AI provides `rangeConnector: {text, occurrence}` within context. Its exact whole-source-bounded quote must lie between both complete numeric tokens inside amount, and must equal the residual expression after removing proven numbers, units and period citations. For `Fixed budget between $500 and $800`, amount is `$500 and $800` and the connector quote is `and`. Python does not classify `between` or maintain a growing list of language-specific conjunctions. A claimed connector with one endpoint or a non-range shape is invalid. If the model coherently omits the entire relation and claims a single amount, that is a semantic evaluation failure, not a backend keyword veto.

## Deterministic admission

- Strict Pydantic field types, enums, list/text bounds, nonnegative finite values, ordered bounds and existing fixed/hourly maxima.
- Exact nested quotation occurrences, complete numeric/currency/period tokens, no number fragments inside identifiers. Period word boundaries are checked in the full original source, including when a context quote ends inside a word.
- One selected formal monetary expression, with every endpoint of its source range. A number elsewhere in a context cannot substitute for an expression token. Formal connectors, dimensional notation and exact whole-word repetitions of the model-cited period preserve range completeness; they do not assign pay purpose or period meaning. Quoted period text cannot hide numeric endpoints or range connectors.
- Decimal/group separator normalization using Decimal, including leading-decimal literals `.5` / `,5`, exact token order, explicit multiplier links and arithmetic equality. An admitted leading-zero fraction with one separator (`0.005`, `0,005`) stays decimal before grouping rules, so its scale cannot inflate it by 1000. Cropping a leading separator cannot produce a different number token. A recognized multiplier attached to a selected numeric token remains numeric syntax before `$` (`5–10k$`, `5k$–10k$`); other dollar prefixes cannot be clipped. Literal scales also include `thousand`, `million` and `миллион/миллиона/миллионов`. Every multiplier is accounted for. A joined ASCII minus (including before a currency prefix) or mathematical minus cannot be clipped into positive pay. A detached ASCII hyphen may be prose/list punctuation; interpreting it remains the model's responsibility.

- Numeric grouping accepts regular, nonbreaking, narrow nonbreaking (`U+202F`) and thin (`U+2009`) spaces. They remain part of the complete raw numeric token; a grouped suffix cannot be cited as an independent amount.
- Every monetary symbol or recognized currency word inside the quoted expression or directly attached on the same line requires currency evidence. Neither a word nor a symbol across a line break is forced into the amount: AI may explicitly cite it when its ownership is established. A directly attached denomination's terminal dot is optional in the amount/currency quotations. Exact quoted text is still validated against the original source; only coverage treats that dot as punctuation. Literal qualified units cannot be cited as a bare dollar (`C$` is not `$`). An uncited dollar qualifier must be on the same physical line; an ISO word in a prior paragraph cannot qualify a later dollar symbol. Explicit cross-line evidence remains model-owned. Unsupported cited denominations cannot normalize to USD/EUR/RUB. A currency directly attached to another independent numeric expression cannot be borrowed. A scale already attached to a preceding numeric literal remains owned by that literal, rather than becoming the next number's prefix across whitespace. It is not required by an unrelated selected amount, and it cannot be borrowed inside that amount's quote. Genuine number/scale line wrapping uses the same attachment index. Exact unit equivalents include `тысяча/тысячи/тысяч` = 1000 and `рубль/рубля/рублей` = RUB; these are finite unit normalizations, not payment-purpose classifiers. Multiplier links still assign scope explicitly.
- The ISO code snapshot is retained only for formal unit/token boundaries and range syntax. It never interprets PHP as a technology/currency from neighboring prose or selects a payment condition.

Formal regexes and unit tables remain for token shapes and supported currency designations. There is no backend word list for payment purpose, requirements, languages, sentences or semantics.

Word-unit evidence uses a shared `Token.word_end` boundary: it excludes only a word token's optional terminal period. Complete multiplier quotes (`$5k` in `$5k.`) and independent-unit quotes (`2 reviewers` in `2 reviewers.`) may omit or include that period. Exact source text, the full word body, numeric tokens and multiplier assignments remain mandatory; punctuation is not removed from the stored source. Existing currency-period coverage remains unchanged. This is a lexical boundary rule, not a payment-purpose classifier.

Source signs are checked independently from model-declared range grouping. A mathematical minus remains negative even inside `rangeConnector`; an ASCII minus before an endpoint is exempt only when it is the actual sole range-dash token. A mixed connector such as `to −` or `to -` cannot turn a negative bound positive. Hyphens inside words are not unary signs.

Lexical delimiter tracking in the full original source also preserves a unary minus around parentheses, brackets or braces, including nested groups and quotes clipped inside them. It does not interpret words inside a group. Unsigned groups and actual binary range dashes before groups remain valid. Currency/scaling prefixes cannot hide the sign.

A line-leading ASCII hyphen followed by horizontal space is ambiguous between a new list item and a wrapped range. The existing model-selected `shape="range"` and exact `amount` quote resolve that association: both complete endpoints must lie in the same cited range expression. A single-payment proof does not join the next item merely because a repeated period unit was cited. Mandatory range links, full numeric tokens and arithmetic remain enforced. The model can still make a coherent semantic mistake about this ambiguous layout; semantic evaluation, rather than a label dictionary, grades that decision.

Range linking has a fixed precedence. A compact dash directly between two monetary operands (`$5–10k`, `€50–80 thousand`, `$500—800`) forms a mandatory two-bound pair: following prose cannot permit a cropped single-amount proof. A following two-bound quantity with an uncited unit can instead start after a compact separator (`$500—2–3 weeks`); the same bounded lookahead distinguishes this three-number layout without interpreting the unit. This does not bypass an explicitly currency-marked operand or a model-selected joint range. While preserving a compact monetary link, lookahead may only traverse a likewise compact quantity-range connector: a separate spaced delimiter cannot move the budget's upper bound into a later quantity (`$500–800 — 2 weeks`). Both checks share the same source-layout predicate; otherwise-separated relations keep their existing bounded lookahead. Once that pair is complete, another compact dash alone cannot force an uncited dimensional quantity into a third bound. Additional explicit monetary currency evidence is still mandatory, not silently discarded. Canonical word connectors already in the formal registry (`to`, `до`) preserve an initial two-bound monetary pair even when ordinary prose follows the upper bound, unless explicit nonpayment quantity evidence resolves that relation. Only legacy proofs omitting `independentQuantities` retain the former descending-unscaled-pair compatibility exception. New replies explicitly supply the list and do not use numeric order to infer ownership. Full-range arithmetic and ordering checks remain unchanged. No unit word is interpreted. An explicit currency on the upper operand also retains both bounds. Existing line-leading list-marker ambiguity remains resolved by a complete model-selected range quote.

For an otherwise ambiguous separated relation, an uncited unit after the complete numeric literal prevents automatic extension into a different quantity. The numeric literal uses the same optional multiplier boundary as currency attachment. All whitespace, including LF/CRLF/CR before or after a multiplier, has the same role here. The backend does not interpret the following word or maintain a list of dimensions. After either a single monetary amount or a complete monetary pair, this local unit check may inspect at most two endpoints of a following quantity range, so `2–3 weeks` is not pulled into the budget. The lookahead does not cross an intervening currency prefix or ignore a known currency suffix. AI may instead select and cite a joint range; its meaning is evaluated semantically. Known currency/cited period units and bare ranges retain their formal checks.

Word tokens include letter-to-letter compounds joined by ASCII, U+2010 or U+2011 hyphens. `Million-view` is one word and cannot supply a `Million` multiplier, including when a context or amount quote ends inside it. Exact evidence boundaries are checked against the original source. Standalone `million` can still belong to a monetary expression across a line break and cannot be omitted from that expression. Number-word notation such as `2-week` stays an uncited dimension without assigning any period meaning.

The literal number signs `№` and `#` mark a numeric identifier (an ATX heading prefix is excluded): that token cannot be selected as money or linked into a neighbouring monetary range. An ATX prefix at the start of a line uses 1–6 hashes, at most three leading spaces and horizontal whitespace before numeric content; it is formatting rather than an identifier. Attached `#1` and inline task numbers remain identifiers. Literal denomination normalization also supports `евро`, `euro(s)`, `US dollar(s)` and `доллар/доллара/долларов США`. A multiword denomination is indexed as one complete unit for mandatory currency evidence, range completeness, sign scope and amount ownership. Its internal whitespace, including LF/CRLF/CR, follows the same rule as denomination normalization. Uncited currency on a later physical line still does not acquire ownership automatically. These are lexical notation/equivalence rules, not task-label or payment-purpose classification.

## Explicit independent quantities (additive v3 field)

The final bounded matrix demonstrates that a selected single quote and an unknown following word cannot distinguish independent quantities from cropped ranges in general. Relative numeric size cannot resolve that semantic ownership. `proof.independentQuantities` therefore optionally contains at most four exact `{text, occurrence}` quotes **within context**; new replies provide `[]` when unnecessary. Old proofs that omit the field keep their previous compatibility behavior, preserving every historical and review fixture unchanged. The optional schema field, prompt instructions and validator are internal; the public Vacancy/OpenAPI is unchanged, and v3 still uses one normal / at most two AI calls.

Each quote must be outside the selected amount and period evidence, start/end on complete source tokens, and contain one complete plain number or two bounds with a canonical connector, followed by one complete nonmonetary word token or `%`. No unit vocabulary is interpreted. Currency designations, bare numbers, scales as units, fragments, fabricated occurrences and overlaps cannot establish independence. No free-text explanation is requested. The source index validates this bounded literal structure before using the quote.

An otherwise ambiguous **em dash or canonical word connector** leading directly to that cited quantity can use the declaration. Explicit monetary currency, a numeric scale on the candidate independent operand, a jointly selected money range and en-dash monetary ranges keep priority. A scale already owned by the selected monetary amount remains valid and is checked through its existing multiplier proof. Canonical word links remain mandatory without a valid independence declaration; they do not get blocked from consulting it. Monetary bounds cannot be discarded by citing an unrelated quantity elsewhere. Independence is based on the model's explicit assertion plus literal provenance, not on comparing its count with the budget. Coherent false semantic assertions remain possible; supplied outputs and exact citations do not establish live model accuracy.

Optional competition statistics are processed after structured extraction. A malformed average-bid literal marks only that statistic ambiguous at the numeric conversion site (`ValueError`), preserving independently valid proposal counts and all draft fields. It is not guessed or repaired, does not trigger an AI retry, and does not change recognized labels or valid-value conversion.

## Correction and safe degradation

`ProviderGateway`, reservation/settlement, orphan recovery, prompt-injection isolation and model selection remain unchanged. Normal success is **one call**, output validation allows **at most two calls**. Transport attempts remain 1, total deadline 22 seconds, per-attempt limit 20 seconds, output cap 1,600 tokens. No additional auditor or preliminary extraction is introduced. Proofs use the existing token allowance; actual token consumption still depends on the reply.

The shared structured executor has an optional validation-exhaustion callback, used only by text extraction. After the second schema/evidence failure it may validate and publish title/skills with payment cleared. Both invalid provider attempts remain `failed/invalid_output` in the ledger with their real cost; the extraction slot is consumed once for the resulting editable draft. A malformed title/skills/whole JSON or extra nonpayment field cannot trigger this fallback. Provider/auth/quota/budget errors, timeouts, infrastructure failures and cancellation are not converted into empty-payment success. The fallback itself must finish within the original deadline.

## Fixed verification boundary

**A. Formal/backend correctness.** Existing proof tests and prepared-response API/ledger tests remain mandatory. `backend/tests/payment_stability_cases.py` freezes 15 positive cases for the requested A/B/C classes and genuine wrapped-multiplier controls. `test_payment_stability.py` checks complete proofs, rejected cropped/forged proofs, original-source compound boundaries and one-call publication: 38 checks total. The same 15 cases extend account/guest HTTP checks. Supplied replies test the contract and pipeline, not live model understanding.

**B. Semantic AI quality.** The unchanged `test-fixtures/extraction-payment-semantics.json` contains exactly 69 gold/protocol references. Existing scorer tests preserve the boundary: coherent mistakes in amount purpose, currency ownership, hourly classification, shared-multiplier scope or an ambiguous/noncanonical relation can pass formal admission and fail semantic evaluation. No new backend language rules are implied by such a failure. Live accuracy remains unmeasured without separately authorized paid evaluation.

The mandatory gate is the existing suite plus the frozen 15-case matrix. Eight confirmed post-stabilization review inputs are recorded separately by `review_regression_cases()`, with 31 additional direct/protocol checks and sixteen account/guest HTTP checks; the original matrix and 69-reference corpus stay unchanged. After it passes, new language constructions are not searched for or added as part of this stabilization. Confirmed regressions inside DEV-1054 remain implementation defects; hypothetical formats are outside this change.

The entire previous gate is preserved: 997 proof decisions over 441 distinct sources in `extraction-payment-history/cases.json`, 88 HTTP variants in `http-cases.json`, and verbatim original test modules. Historical accepted values provide 342 positive source references; 99 sources have only rejection observations, not complete gold inventories. The CLI exposes curated, history and HTTP reference corpora. Negative-only histories are explicitly **ungraded**, never counted as extraction accuracy. All original inputs/candidates/acceptance labels remain available for further annotation. The old 461-test semantic gate is no longer run as a production NLP oracle; its numeric/security responsibilities have explicit A tests. Existing quota/error checks remain active.

Offline inspection/scoring (no paid calls):

```sh
backend/.venv/bin/python backend/scripts/evaluate_extraction.py
backend/.venv/bin/python backend/scripts/evaluate_extraction.py --corpus history
backend/.venv/bin/python backend/scripts/evaluate_extraction.py --responses responses.json --output report.json
```

`responses.json` is a list of `{id, output}` raw structured responses. No reference labels are sent to a model. Live execution requires **separate user permission**, `--live`, an explicit comma-separated `--case-ids` list, BOTH `FITCHECK_RUN_LIVE_EVAL=1` and `FITCHECK_RUN_EXTRACTION_EVAL=1`, credentials, the configured ledger database, and `FITCHECK_EXTRACTION_EVAL_OWNER_ID` for an existing evaluation owner. It uses the same adapter/gateway, caps and spend accounting, and the storage engine factory with SecretStr settings. Corpus, response and report files use explicit UTF-8. It is not enabled by ordinary tests and has not been run for this refactor.

## Limits and scope

Literal evidence proves provenance and arithmetic, not truth of semantic associations or completeness. A coherent model misclassification can still pass; reinstating local NLP rules would reintroduce the removed architecture. Live quality, multilingual long-tail behavior and actual provider token consumption remain unmeasured without authorized paid evaluation. Quotes or proofs that exceed caps fail validation and may degrade to a draft without payment. Strict formal evidence can require correction even for otherwise understandable text.

No change is made to Fit Score, DEV-1053, profile/auth/payment business logic, frontend design, public contracts, database schema or existing URL/offline parsers. There is no new migration in this refactor; PR #47's existing migration 0017 and rollout requirements remain as before. Synchronous extraction adopts v3 in the API; no extraction queue/envelope migration is introduced. Other structured-executor callers do not opt into degradation and retain their prior behavior.
