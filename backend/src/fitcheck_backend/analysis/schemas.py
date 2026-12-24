from typing import Annotated, Literal
from pydantic import Field, StrictBool, StrictInt
from ..contracts.domain import DTO, Score, FitBreakdown, UnverifiedRequirement, MAX_ANALYSIS_REQUIREMENTS, text


class RawFitCondition(DTO):
    clause: text(270)
    risk_index: Annotated[StrictInt, Field(ge=0, le=2)]


class RawFitAnalysis(DTO):
    score: Score
    status: Literal['GO', 'NO_GO']
    label: text(80)
    summary: text(800)
    strengths: Annotated[list[text(120)], Field(max_length=3)]
    risks: Annotated[list[text(240)], Field(max_length=3)]
    breakdown: FitBreakdown
    fit_condition: RawFitCondition | None = None
    unverified_requirements: Annotated[list[UnverifiedRequirement], Field(max_length=MAX_ANALYSIS_REQUIREMENTS)] = Field(default_factory=list)


class GroundingAudit(DTO):
    supported: StrictBool
    unsupported_claims: Annotated[list[text(500)], Field(max_length=10)]
    fit_condition_supported: StrictBool = False


class AuditedRequirement(UnverifiedRequirement):
    report_index: Annotated[StrictInt, Field(ge=0, le=MAX_ANALYSIS_REQUIREMENTS - 1)] | None
    english_requirement_index: Annotated[StrictInt, Field(ge=0, le=MAX_ANALYSIS_REQUIREMENTS - 1)] | None = None


class RequirementGroundingAudit(GroundingAudit):
    unverified_requirements: Annotated[list[AuditedRequirement], Field(max_length=MAX_ANALYSIS_REQUIREMENTS)]


EnglishTaskSource = Annotated[text(32), Field(pattern=r'^(?:title|description|skills\.(?:0|[1-9][0-9]*))$')]


class EnglishLanguageContext(DTO):
    source: EnglishTaskSource
    quote: text(500)


class EnglishRequirement(DTO):
    level: Literal['A1', 'A2', 'B1', 'B2', 'C1', 'C2']
    required: StrictBool
    task_quote: text(500)
    task_source: EnglishTaskSource
    language_context: EnglishLanguageContext


class EnglishGroundingAudit(GroundingAudit):
    english_requirements_complete: StrictBool
    english_requirements: Annotated[list[EnglishRequirement], Field(max_length=MAX_ANALYSIS_REQUIREMENTS)]


class CompleteGroundingAudit(RequirementGroundingAudit, EnglishGroundingAudit):
    pass
