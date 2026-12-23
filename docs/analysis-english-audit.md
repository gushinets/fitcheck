# English strength admission

Production analysis uses the existing grounding audit to extract English CEFR requirements. The natural-language compatibility parser does not decide which English strengths the backend publishes.

1. Generation receives a provisional English profile fact when the profile has a known level and the task mentions English. This fact states the profile value, not that it meets the task.
2. If generation selects that fact, the audit schema requires `englishRequirementsComplete` and `englishRequirements`. Each entry contains an English CEFR `level`, a `required` boolean, and an exact `taskQuote`. The auditor resolves language ownership, coordinated subjects and modalities from the original task, excludes other languages and non-language uses, and checks completeness.
3. An English strength requires a **nonempty** extraction. An empty list is no evidence of a CEFR match, even with `englishRequirementsComplete: true` and `supported: true`; it is never interpreted as a zero threshold. Code checks completeness, quote membership in the original title/description/skills, the cited CEFR token, and the actual profile grade. It uses the highest required grade, or the highest preference if there are no required grades. Basic = A2, Intermediate = B1, Upper Intermediate = B2, Advanced = C1, Fluent = C2.
4. Insufficient levels or invalid evidence reject the report even if the auditor says `supported: true`. Generation can correct the report within the existing retry/call budget. Missing extraction fails closed. Proof fields never enter the public report.

If the task has no English CEFR minimum (including generic English communication or requirements only for other languages), this typed CEFR strength is omitted. The report can still be published with other strengths, its model-provided score and risks unchanged. Empty extraction alone introduces no mismatch warning, score penalty or invented requirement.

This adds no provider stage or extra request to a successful analysis. Unknown English profiles still have no English candidate and use the existing independent unverified-requirement audit. The Fit Score model is unchanged. The TypeScript OpenAI adapter uses the same protocol; its retired HTTP route remains retired. Custom legacy transports without the structured-audit capability keep the compatibility filter.

## Verification limits

Language ownership, requirement roles and extraction completeness are semantic judgments made by the model. Quote and grade checks cannot prove those judgments. The offline structured-audit tests verify admission, rejection, recovery, schema requirements and source evidence using prepared model replies; they do not establish live model extraction accuracy.

The shared natural-language corpus and bounded-process performance tests cover the legacy/offline filter. They are not a live evaluation of the new extraction protocol. Paid LLM evaluation requires a separate authorized opt-in run.
