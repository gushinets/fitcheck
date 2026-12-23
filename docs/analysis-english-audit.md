# English comparison and strength admission

Production analysis uses the existing grounding audit to extract English CEFR requirements. The natural-language compatibility parser does not decide which English strengths the backend publishes.

1. Generation receives a provisional English profile fact when the profile has a known level and the task mentions English. This fact states the profile value, not that it meets the task.
2. Whenever a known English profile level and an English mention occur in the original title, description or skills, the audit schema requires `englishRequirementsComplete` and `englishRequirements`, regardless of the generated strengths. Selecting the English fact also requires this audit. Each entry contains an English CEFR `level`, a `required` boolean, and an exact `taskQuote`. The auditor receives the whole `breakdown`, resolves language ownership, coordinated subjects and modalities from the original task, excludes other languages and non-language uses, and checks completeness.
3. An English strength requires a **nonempty** extraction. An empty list is no evidence of a CEFR match, even with `englishRequirementsComplete: true` and `supported: true`; it is never interpreted as a zero threshold. Code checks completeness, original source membership, the cited CEFR token, explicit English subject evidence (`English` or `английск…`), and the actual profile grade. A quote containing both the subject and level keeps the existing format. When they are separate, the auditor supplies `taskSource` for the CEFR quote and `languageContext: {source, quote}` for the English subject. Source paths are `title`, `description` or a zero-based `skills.N`; both quotes must occur verbatim in their named fields. Linked quotes can come from different fields or separate passages within one field. A bare level or a foreign-language-only quote without linked English evidence remains insufficient. The auditor must link quotes establishing the same English requirement. The server uses the highest required grade, or the highest preference if there are no required grades. Basic = A2, Intermediate = B1, Upper Intermediate = B2, Advanced = C1, Fluent = C2.
4. Each original field is indexed by language subjects and complete CEFR token positions before checking citations. The citation selects occurrences; it does not define the ownership window. A subject outside a shortened quote still applies: `A2 required` inside `German A2 required` is rejected, as are `German (CEFR A2)` and `Немецкий на уровне A2`. A quote cannot cut a CEFR out of a larger word. Repeated matches require a more precise quote if they select a foreign-owned level without an explicit English-owned occurrence of that same grade; actual English evidence remains valid when another language shares its grade. Neighboring level tokens separate bindings, and coordinated English/other-language subjects can share a level. The local guard reuses lexical subjects without invoking the legacy requirement parser. After a language label, it examines the continuing noun phrase: `B2 for German-language school clients` describes clients, unlike `A2 for German language required`. These checks apply to inline and linked citations alike.
5. An insufficient profile cannot publish an English strength. Independently of strengths, a mandatory mismatch cannot have 100 English fit or a perfect overall score, and a met minimum cannot have zero English fit. These contradiction checks do not assign an exact score, impose category weights or change the overall verdict threshold. The auditor checks the rest of the comparison against the supplied breakdown using the existing scoring model.
6. For a known level and a nonempty requirement extraction, the report must visibly explain the English match/mismatch and required CEFR in its summary or risks; a verified English strength also suffices for a match. The server requires the English subject and controlling CEFR in the same visible passage; semantic accuracy of the explanation is audited. Backend validation uses the normalized visible text, including competition-related truncation. Invalid or missing evidence, contradictions and omitted comparisons reject the report even if the auditor says `supported: true`. Generation can correct the report within the existing retry/call budget. Proof fields never enter the public report.

If the task has no English CEFR minimum (including generic English communication or requirements only for other languages), this typed CEFR strength is omitted. The report can still be published with other strengths, its model-provided score and risks unchanged. Empty extraction alone introduces no mismatch warning, score penalty or invented requirement.

An agreeing generation and audit still use two provider requests. Unknown English profiles still have no English candidate and use the independent unverified-requirement audit. The Fit Score model is unchanged. The TypeScript OpenAI adapter uses the same protocol; its retired HTTP route remains retired. Custom legacy transports without the structured-audit capability keep the compatibility filter.

## Explicit English consistency and audit retry

The audit must include the levels of independently recognizable English requirements from the original fields: canonical English CEFR skill tags, direct requirement/preference predicates, or an English minimum operator. This check is separate from uncertain ownership of another cited level. For example, an ambiguous German A2 extraction cannot omit an original `English B2 required` or `English should be at least B2`. Where the source explicitly makes an English minimum mandatory, the audit's effective minimum cannot be weaker: appending B2 as a preference to an A2 mandatory extraction cannot satisfy an original mandatory B2. A genuine higher preference alongside a lower mandatory minimum remains supported. Auxiliary grammar is shared in both binding directions; no German phrasing dictionary is extended for this check.

On a conflict, the existing `analysis.audit` operation is retried once with explicit correction feedback against the original task. Python uses the structured output validator; TypeScript repeats `verifyGrounding` and the real OpenAI adapter receives the feedback. A second conflicting audit fails closed with `invalid_output`, without regenerating the report. A corrected audit can preserve an otherwise valid report. If the real English minimum instead contradicts the generated report/profile comparison, the existing generation correction path still applies. These requests retain the same operation accounting and call, token and deadline limits. Normally there is no extra request; correcting only the audit uses three, and correcting a report after an audit retry can use five.

Consistency checks do not assign a score, create an inability warning from uncertainty, or turn paper formats/content-language cues into proficiency requirements. Missing requirements with uncertain ownership still depend on semantic extraction; direct requirement cues and source evidence are the guard's scope.

Source candidates must contain a complete cited CEFR token. Without `taskSource`, `English B2` in a skill is valid even if the same substring occurs in an `English B2B copywriter` title; the title fragment is ignored. A pinned fragment-only source or an extraction with no complete source remains invalid. In ownership resolution, a language label with its own following CEFR takes priority over backward binding: `English B2` in `German A2 (English B2 required)` cannot relabel German A2. Articles and auxiliary verbs are treated as grammar in phrases such as `German at an A2 level` and `A2 in German is required`.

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

After the source-occurrence and explicit ownership checks, the semantic link between citations, ambiguous language ownership, requirement roles and extraction completeness remain judgments made by the model. The checks do not prove arbitrary natural-language semantics. Offline tests verify admission, rejection, recovery, schema requirements and source evidence using prepared replies; they do not establish live extraction accuracy. Separate killable-process tests bound source indexing and repeated quote matching at the field and requirement-count limits.

The shared natural-language corpus and bounded-process performance tests cover the legacy/offline filter. They are not a live evaluation of the new extraction protocol. Paid LLM evaluation requires a separate authorized opt-in run.
