# English comparison and strength admission

Production analysis uses the existing grounding audit to extract English CEFR requirements. The natural-language compatibility parser does not decide which English strengths the backend publishes.

1. Generation receives a provisional English profile fact when the profile has a known level and the task mentions English. This fact states the profile value, not that it meets the task.
2. Whenever a known English profile level and an English mention occur in the original title, description or skills, the audit schema requires `englishRequirementsComplete` and `englishRequirements`, regardless of the generated strengths. Selecting the English fact also requires this audit. Each entry contains an English CEFR `level`, a `required` boolean, and an exact `taskQuote`. The auditor receives the whole `breakdown`, resolves language ownership, coordinated subjects and modalities from the original task, excludes other languages and non-language uses, and checks completeness.
3. An English strength requires a **nonempty** extraction. An empty list is no evidence of a CEFR match, even with `englishRequirementsComplete: true` and `supported: true`; it is never interpreted as a zero threshold. Code checks completeness, original source membership, the cited CEFR token, explicit English subject evidence (`English` or `английск…`), and the actual profile grade. A quote containing both the subject and level keeps the existing format. When they are separate, the auditor supplies `taskSource` for the CEFR quote and `languageContext: {source, quote}` for the English subject. Source paths are `title`, `description` or a zero-based `skills.N`; both quotes must occur verbatim in their named fields. Linked quotes can come from different fields or separate passages within one field. A bare level or a foreign-language-only quote without linked English evidence remains insufficient. The auditor must link quotes establishing the same English requirement. The server uses the highest required grade, or the highest preference if there are no required grades. Basic = A2, Intermediate = B1, Upper Intermediate = B2, Advanced = C1, Fluent = C2.
4. Linked evidence cannot override an explicit foreign-language CEFR subject: when the CEFR quote lacks English, direct assignments such as `German A2`, `German proficiency: A2`, `A2 German`, or `A2 for German` are rejected. This local veto reuses the language-name lexicon without calling the legacy requirement parser. Mentions such as `B2 for calls with German customers` do not by themselves establish a German proficiency requirement.
5. An insufficient profile cannot publish an English strength. Independently of strengths, a mandatory mismatch cannot have 100 English fit or a perfect overall score, and a met minimum cannot have zero English fit. These contradiction checks do not assign an exact score, impose category weights or change the overall verdict threshold. The auditor checks the rest of the comparison against the supplied breakdown using the existing scoring model.
6. For a known level and a nonempty requirement extraction, the report must visibly explain the English match/mismatch and required CEFR in its summary or risks; a verified English strength also suffices for a match. The server requires the English subject and controlling CEFR in the same visible passage; semantic accuracy of the explanation is audited. Backend validation uses the normalized visible text, including competition-related truncation. Invalid or missing evidence, contradictions and omitted comparisons reject the report even if the auditor says `supported: true`. Generation can correct the report within the existing retry/call budget. Proof fields never enter the public report.

If the task has no English CEFR minimum (including generic English communication or requirements only for other languages), this typed CEFR strength is omitted. The report can still be published with other strengths, its model-provided score and risks unchanged. Empty extraction alone introduces no mismatch warning, score penalty or invented requirement.

This adds no provider stage or extra request to a successful analysis. Unknown English profiles still have no English candidate and use the existing independent unverified-requirement audit. The Fit Score model is unchanged. The TypeScript OpenAI adapter uses the same protocol; its retired HTTP route remains retired. Custom legacy transports without the structured-audit capability keep the compatibility filter.

For `title: "English customer support specialist"` and `description: "Required CEFR level B2 for customer calls."`, one requirement can be extracted as:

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

## Verification limits

After the explicit English-subject and source checks, the semantic link between citations, language ownership within mixed-language evidence, requirement roles and extraction completeness remain judgments made by the model. The checks exclude unsupported source references and foreign-language-only evidence; they do not prove arbitrary natural-language semantics. The offline structured-audit tests verify admission, rejection, recovery, schema requirements and source evidence using prepared model replies; they do not establish live model extraction accuracy.

The shared natural-language corpus and bounded-process performance tests cover the legacy/offline filter. They are not a live evaluation of the new extraction protocol. Paid LLM evaluation requires a separate authorized opt-in run.
