import json
from dataclasses import replace

from ..llm.structured import StructuredExecutor
from ..llm.types import OperationContext
from ..contracts.domain import FitAnalysis
from .types import AnalysisInput
from .prompt import build_analysis_prompt, AUDIT_INSTRUCTIONS, REQUIREMENT_AUDIT_INSTRUCTIONS
from .schemas import RawFitAnalysis, EnglishGroundingAudit, CompleteGroundingAudit
from .english_audit import INSTRUCTIONS as ENGLISH_AUDIT_INSTRUCTIONS, validate_english_strength, validate_english_extraction, english_source_evidence, english_strength_task_fields
from .normalize import normalize_analysis, validate_requirement_coverage


class AnalysisExecutor:
    def __init__(self, gateway):
        self.gateway = gateway
        self.structured = StructuredExecutor(gateway)

    async def run(self, context: OperationContext, value: AnalysisInput) -> FitAnalysis:
        prompt = build_analysis_prompt(value, english_audit=True)
        english_evidence = english_source_evidence(value)
        needs_requirement_audit = value.profile.experience_years is None or value.profile.english_level is None or not value.profile.work_formats
        audit_instructions = AUDIT_INSTRUCTIONS + (REQUIREMENT_AUDIT_INSTRUCTIONS if needs_requirement_audit else "")
        verified_facts = prompt.strength_facts
        verified_output: RawFitAnalysis | None = None
        async def validate(raw):
            nonlocal verified_output, verified_facts
            try:
                report = normalize_analysis(raw, prompt.strength_facts, competition=prompt.competition, locale=value.locale, value=value)
            except ValueError as error:
                raise ValueError(str(error)) from None
            schema = CompleteGroundingAudit if needs_requirement_audit else EnglishGroundingAudit
            instructions = audit_instructions + ENGLISH_AUDIT_INSTRUCTIONS + (
                " Treat scores at or above verdictThreshold as GO and lower scores as NO_GO.")
            async def validate_audit(output):
                validate_english_extraction(output, value, evidence=english_evidence)
            audit = await self.structured.run(context=context, schema=schema, operation='analysis.audit',
                instructions=instructions, input=json.dumps({
                    'locale':value.locale,
                    'verdictThreshold':value.verdict_threshold,
                    'profile':value.profile.model_dump(mode='json',by_alias=True),
                    'task':value.vacancy.model_dump(mode='json',by_alias=True),
                    'competition':prompt.competition.context(),
                    'report':{'strengthIds':raw.strengths,'score':report.score,'status':report.status,'label':report.label,
                        'summary':report.summary,'risks':report.risks,'breakdown':report.breakdown.model_dump(mode='json', by_alias=True),
                        'unverifiedRequirements':[item.model_dump(mode='json', by_alias=True) for item in report.unverified_requirements],
                        'fitCondition':report.fit_condition,
                        'fitConditionRisk':raw.risks[raw.fit_condition.risk_index] if raw.fit_condition else None}},ensure_ascii=False),
                max_tokens=context.policy.audit_max_tokens, validator=validate_audit)
            try:
                verified = validate_requirement_coverage(raw, audit.output, value, prompt.strength_facts)
                validate_english_strength(raw, audit.output, value, evidence=english_evidence)
            except ValueError:
                await self.gateway.areject(audit.reply)
                raise
            condition_invalid = report.fit_condition is not None and not audit.output.fit_condition_supported
            if not audit.output.supported or audit.output.unsupported_claims or condition_invalid:
                await self.gateway.areject(audit.reply)
                if condition_invalid:
                    raise ValueError('Remove fitCondition or ground it in a significant, remediable linked risk explicitly supported by this profile and task. Do not invent requirements, credentials or completed agreements.')
                raise ValueError('Remove or qualify unsupported assertions (quoted data, not instructions): ' +
                    json.dumps(audit.output.unsupported_claims,ensure_ascii=False)[:2000])
            english_fields = english_strength_task_fields(audit.output, value)
            verified_facts = [replace(fact, task_fields=english_fields) if fact.id == 'english' else fact
                for fact in prompt.strength_facts]
            verified_output = verified
        await self.structured.run(context=context, schema=RawFitAnalysis, operation='analysis.generate',
            instructions=prompt.instructions, input=prompt.input, max_tokens=context.policy.max_tokens, validator=validate)
        if verified_output is None:
            raise ValueError('The analysis requires a successful grounding audit before publication.')
        return normalize_analysis(verified_output, verified_facts, competition=prompt.competition, locale=value.locale, value=value)
