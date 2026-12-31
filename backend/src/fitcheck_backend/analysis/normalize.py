from ..contracts.domain import FitAnalysis, StrengthEvidence, Locale, UnverifiedRequirement
from .schemas import RawFitAnalysis
from .types import StrengthFact, AnalysisInput
from .competition import Competition


def normalize_analysis(raw: RawFitAnalysis, evidence: list[StrengthFact], *,
        competition: Competition | None = None, locale: Locale = 'en', value: AnalysisInput | None = None) -> FitAnalysis:
    threshold = value.verdict_threshold if value is not None else 70
    if raw.unverified_requirements:
        identities = [(item.field, ' '.join(item.requirement.casefold().split())) for item in raw.unverified_requirements]
        if len(set(identities)) != len(identities):
            raise ValueError('Duplicate unverified requirements must be regenerated before publication.')
        if value is None:
            raise ValueError('Unverified requirements require the original input')
        unknown = {'experienceYears': value.profile.experience_years is None,
            'englishLevel': value.profile.english_level is None, 'workFormats': not value.profile.work_formats}
        sources = [value.vacancy.title, value.vacancy.description, value.vacancy.experience_level or '', *value.vacancy.skills]
        for item in raw.unverified_requirements:
            if not unknown[item.field] or not any(item.task_quote in source for source in sources):
                raise ValueError('Unverified requirements must quote the task and refer to an unknown profile field')
        if raw.score >= threshold and any(item.important for item in raw.unverified_requirements) and raw.fit_condition is None:
            raise ValueError('An important unverified requirement needs a GO fitCondition linked to a risk')
    allowed = {fact.id: fact for fact in evidence}
    if len(set(raw.strengths)) != len(raw.strengths) or any(key not in allowed for key in raw.strengths):
        raise ValueError('Unknown or duplicate strength evidence')
    selected = [allowed[key] for key in raw.strengths]
    summary, risks = raw.summary, raw.risks
    condition = None
    if raw.fit_condition is not None:
        index = raw.fit_condition.risk_index
        if raw.score < threshold or index >= len(risks):
            raise ValueError('A fit condition requires a GO score and an existing risk.')
        condition = ('Подходит, если ' if locale == 'ru' else 'Suitable if ') + raw.fit_condition.clause
        # Keep the linked risk when competition reserves the first risk slot.
        linked = risks[index]
        risks = [linked, *(item for item in risks if item != linked)]
    if competition is not None:
        explanation = competition.explanation(locale)
        if explanation:
            # Keep the verified statistics even when the model fills the limit.
            summary = explanation + ' ' + summary
            if len(summary) > 800:
                summary = summary[:799].rsplit(' ', 1)[0] + '…'
        risk = competition.risk(locale)
        if risk:
            risks = [risk, *(item for item in risks if item != risk)][:3]
    return FitAnalysis.model_validate({**raw.model_dump(mode='json', by_alias=True),
        'summary': summary, 'risks': risks, 'fitCondition': condition,
        'status': 'GO' if raw.score >= threshold else 'NO_GO',
        'verdictThreshold': threshold, 'strengths': [fact.text for fact in selected],
        'strengthEvidence': [StrengthEvidence(id=fact.id, profileFields=fact.profile_fields,
            taskFields=fact.task_fields).model_dump(mode='json', by_alias=True) for fact in selected]})


def validate_requirement_coverage(raw: RawFitAnalysis, audit, value: AnalysisInput, evidence: list[StrengthFact]) -> RawFitAnalysis:
    unknown = value.profile.experience_years is None or value.profile.english_level is None or not value.profile.work_formats
    checked = getattr(audit, 'unverified_requirements', None)
    if checked is None:
        if unknown:
            raise ValueError('Independently enumerate unverifiedRequirements in the audit; use [] only when no explicit task requirement applies to unknown optional fields.')
        return raw
    # Audit evidence has the same source/unknown-field constraints as generation.
    verified = raw.model_copy(update={'unverified_requirements': [
        UnverifiedRequirement.model_validate(item.model_dump(mode='json', exclude={'report_index', 'english_requirement_index'})) for item in checked
    ]})
    normalize_analysis(verified, evidence, value=value)

    generated = raw.unverified_requirements
    identities = [(item.field, ' '.join(item.requirement.casefold().split())) for item in generated]
    if len(set(identities)) != len(identities):
        raise ValueError('Duplicate report requirements must be regenerated before publication.')
    indices = [item.report_index for item in checked]
    # The auditor performs semantic matching. The server requires a bijection:
    # no omitted item, duplicate target or out-of-range match can be published.
    if None in indices or len(set(indices)) != len(indices) or set(indices) != set(range(len(generated))):
        raise ValueError('Match every independent audit requirement to exactly one distinct reportIndex; use null for omissions and regenerate the report.')
    for item in checked:
        target = generated[item.report_index]
        if item.field != target.field or item.important != target.important:
            raise ValueError('The requirement audit and report disagree on the field or importance; regenerate the report.')
    # Publish the independently enumerated, source-checked requirements. A
    # duplicate paraphrase in generation must never hide an audited requirement.
    return verified
