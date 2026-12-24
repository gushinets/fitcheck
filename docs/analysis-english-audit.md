# English comparison and independent audit

Analysis retains two normal provider requests: generation, then the existing independent grounding audit. There is no preliminary extraction stage. Production Python and the structured TypeScript OpenAI adapter use the same protocol; the retired HTTP route remains retired.

## Responsibility

The generator produces the existing report, score, strengths, risks, breakdown, unverified requirements and GO prerequisite. A known English profile value is a provisional fact, never evidence of meeting the task. It is offered without searching for English words in the task.

Every independent audit receives the original profile, all task fields, output locale and the report, including breakdown, strengths and fitCondition. It always returns `englishRequirementsComplete` and `englishRequirements`, even for unknown profiles and tasks with no English requirement. The auditor independently determines language ownership, required/preferred roles, negation, headings, lists, modalities, cross-field links, candidate requirements versus client characteristics, and proficiency versus paper formats or B2B. It checks completeness and visible report explanations, including unsupported penalties or bonuses. A higher preference does not replace a lower mandatory minimum. These are semantic model judgments, not local text rules.

For every English CEFR requirement, audit schema v3 requires:

```json
{
  "level": "B2",
  "required": true,
  "taskQuote": "Required CEFR level B2 for customer calls.",
  "taskSource": "description",
  "languageContext": {
    "source": "title",
    "quote": "English customer support specialist"
  }
}
```

Both links are mandatory, including inline evidence (the same quote/source may be used twice). This extends existing internal fields to prevent omitted links without introducing public report fields. Sources are `title`, `description` and zero-based `skills.N`. The auditor establishes the semantic relationship between the quotations. Code does not search for an English word in the linked context or interpret a neighboring language label. After a successful audit, the published English strength uses only the distinct `taskSource` and `languageContext.source` fields of requirements met by the actual profile in that audit; provisional source candidates never become public provenance.

## Deterministic admission

Code validates required JSON fields, types, bounds, CEFR enums, valid existing source paths, exact literal quotations, complete CEFR tokens in both quote and original occurrence, and duplicate proof entries. A substring B2 inside B2B cannot establish a CEFR occurrence. There is no source inference: the auditor explicitly pins the field, so a fragment in another field cannot invalidate a correct skill citation.

For unknown optional profile fields, the auditor must independently enumerate `unverifiedRequirements` (including an explicit empty list), with one unique `reportIndex` per generated item, matching field and importance. Null, missing, duplicate or omitted mappings require correction. The published descriptions come from the independent audit and still pass source/unknown-field/duplicate validation. For unknown English, each extracted CEFR requirement must have one distinct audited `unverifiedRequirements` item with `englishRequirementIndex` (zero-based into `englishRequirements`, 0–19). Code rejects missing/reused/out-of-range links, links on another profile field and a linked quote without that complete CEFR token. Non-CEFR unverified items may omit the index or use null. Semantic correspondence of the linked text remains the auditor's responsibility. The existing `reportIndex` then maps each audited item to the report; null still identifies an omitted report item and triggers generation correction. Both internal indices are removed before publication. Thus an inventory with B2 for calls and C1 for presentations cannot be published with only the B2 unverified item. Important unknowns in a GO report require a supported fitCondition grounded in a supplied risk. Code checks these structural invariants; the auditor checks coverage of meanings and the condition itself.

After evidence validation, code compares Basic=A2, Intermediate=B1, Upper Intermediate=B2, Advanced=C1, Fluent=C2 against the maximum required level, or maximum preferred level only when no required level exists. Empty extraction has **no minimum**, never A1 or zero. Unknown English is neither a confirmed match nor an automatic mismatch. English cannot be selected as a strength without a nonempty verified inventory and a sufficient known profile level. Independently of strengths, a mandatory mismatch cannot have 100 English fit or a perfect overall score, and a met minimum cannot have zero English fit. Code does not assign exact scores, category weights or change the GO threshold. Semantic explanations in summary/risks remain the auditor's responsibility.

There are no production ownership windows, purpose/modifier dictionaries, preferred/required regexes, punctuation inheritance or heading/negation parsers in this path. The legacy/offline English parser remains unchanged for supported compatibility callers. Audited production does not call it.

## Correction, budgets and versions

Malformed or incomplete structured audit, missing links and invented quotes use the existing bounded audit correction: one generation plus up to two audit calls. A second invalid audit fails with `invalid_output`. Semantic rejection or numeric report contradiction uses the existing generation correction path. Normal success remains two calls; generation correction normally uses four, and an audit correction plus generation correction can use five. All paths share the existing operation, physical-call accounting, eight-call cap (including transport retries), token budget and deadline. Models, per-stage token caps, tariffs, quotas and score formulas are unchanged. Task/profile/report/feedback strings remain untrusted data.

Generation/audit prompts are v6; internal audit schema is `fitcheck.grounding.v3`. Public result/OpenAPI schemas and stored history remain unchanged. Drain all old queued/running jobs with workers matching every version in their frozen envelopes before deploying coordinated API/worker images. For deployment from pre-DEV-1053 main this means prompt/audit v3 workers; an environment with intermediate v4/v5 jobs must drain them with their matching workers. Do not rewrite envelope versions or send an old queue to v6 workers. Frozen-version checks reject old envelopes before any provider call. v4 history remains readable; old cache snapshots do not masquerade as v6 results. See [release procedure](../backend/README.md#dev-1053-profilereadiness-and-release-compatibility).

## Test layers and honest limits

A: Python/TS technical tests cover schemas, sources/full tokens, linked evidence, duplicates, numeric invariants, unknowns, reportIndex bijection, importance, GO conditions, retries and accounting. Killable subprocess tests retain five-second resource bounds on maximum-sized fields and 20 distinct proof entries; they do not assert semantic ownership.

B: prepared protocol tests use explicitly annotated audits for the same task/profile examples, then exercise real executors/normalizers. They prove bounded calls and publication/score invariants for a supplied correct inventory, not that an LLM extracts it correctly.

C: `test-fixtures/english-audit-regressions.json` retains all original 201 inputs, candidate audit replies and historical expectations unchanged, adds ten requested examples, and stores separate semantic gold references and technical-contract expectations. `english-audit-evaluation-legacy.json` preserves 245 parameterized source cases from 35 former monolithic test groups, including original provider replies and generation patches. `lib/analysis/__eval__/english-audit.ts` evaluates typed extraction, completeness, source/context annotations and optional report-support labels. Evaluation citations must contain an annotated requirement anchor and its paired language context; complete pairs must map bijectively to the gold requirements. Explicit `requirementIndex` annotations disambiguate repeated (level, required) identities; existing unique identities resolve to their own gold context. Global subject annotations cannot establish a cross-requirement link. Evaluation allows omitting a final full stop from an otherwise identical citation; it does not shorten phrases or accept word prefixes, and exact original-source validation still applies; an arbitrary fragment inside a larger reference is insufficient. Coordinated language references distinguish the English C1/B2 clauses from the preferred German B2 clause. Identical live extraction inputs must have consistent gold inventories; an additional cross-case check catches contradictions that self-agreement alone cannot detect. Explicitly negated C1 is omitted from the canonical inventory while historical candidate replies remain intact. Reference self-agreement tests validate fixture/scorer wiring; they are **not live model accuracy**. Original faulty-but-literal foreign-language/priority replies are semantic negatives, not backend rejection guarantees. See [migration inventory and verification](dev-1053-refactor-verification.md).

The opt-in live audit evaluation uses the existing OpenAI transport. It requires both `FITCHECK_RUN_LIVE_EVAL=1` and `FITCHECK_RUN_ENGLISH_EVAL=1`, an API key and an explicit comma-separated `FITCHECK_ENGLISH_EVAL_CASE_IDS` selection. It evaluates extraction against withheld labels; its placeholder report is not evaluated for report-support accuracy. Paid evaluation was not authorized or run. Existing live generation suites remain opt-in.

A coherent but semantically wrong auditor response can pass source and arithmetic checks. Exact quotations prove provenance, not language ownership or truth of interpretation. Such failures belong to semantic evaluation/model quality; they do not justify reinstating local NLP rules. Real extraction accuracy and its effect on Fit Score remain unmeasured without authorized live calls. Requiring explicit links may increase output tokens within unchanged caps; truncation still fails validation rather than publishing partial proof.
