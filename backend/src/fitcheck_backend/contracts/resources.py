from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from pydantic import AfterValidator, Field, RootModel, StringConstraints, field_validator, model_validator
from email_validator import validate_email, EmailNotValidError
from fitcheck_backend.contracts.domain import DTO, FreelancerProfile, AnalysisReadyProfile, Vacancy, FitAnalysis, Identifier, Revision, Locale, Score, Skill, PublicUrl, text


class ProfileResource(DTO):
    revision: Revision
    profile: FreelancerProfile


def valid_profile_revision(value: str) -> str:
    if int(value) > 2_147_483_647:
        raise ValueError('Profile revision exceeds the storage counter')
    return value


ProfileRevisionNumber = Annotated[str, StringConstraints(strict=True, max_length=10,
    pattern=r'^[1-9][0-9]*$'), AfterValidator(valid_profile_revision)]


class ProfileUpdate(DTO):
    expected_revision: ProfileRevisionNumber | None = Field(
        description='Required. Null creates the first profile; otherwise the current revision must match.')
    profile: AnalysisReadyProfile


class ProfileComparison(DTO):
    saved: ProfileResource
    current: ProfileResource
    changed_fields: list[str]


VerdictThreshold = Annotated[int, Field(strict=True, ge=50, le=90, multiple_of=5)]


class Preferences(DTO):
    locale: Locale
    verdict_threshold: VerdictThreshold = Field(default=70,
        description="Personal selection threshold. Omission on update preserves the stored value.")


class PreferencesUpdate(DTO):
    model_config = {'json_schema_extra': {'minProperties': 1}}

    # Factories supply insert defaults without declaring defaults for omitted API fields.
    locale: Locale = Field(default_factory=lambda: 'en')
    verdict_threshold: VerdictThreshold = Field(default_factory=lambda: 70)

    @model_validator(mode='after')
    def require_update(self):
        if not self.model_fields_set:
            raise ValueError('Provide a locale or verdict threshold')
        return self


class DraftResource(DTO):
    vacancy: Vacancy
    locale: Locale
    raw_source: Annotated[str, StringConstraints(strict=True, max_length=20_000)] = Field(default=None,
        description='Original pasted text. Omit to preserve source for the same vacancy id; an explicit empty string clears it. A new vacancy id never inherits another draft source.')


class DraftResponse(RootModel[DraftResource | None]):
    pass


class AccountAnalysisStart(DTO):
    mode: Literal["account"]
    vacancy: Vacancy
    profile_revision: Revision
    locale: Locale


class GuestAnalysisStart(DTO):
    mode: Literal["guest"]
    vacancy: Vacancy
    profile: FreelancerProfile = Field(description="Legacy profiles are accepted for matching authenticated idempotent replays. New jobs require at least three distinct skills and a positive rate at admission.")
    locale: Locale


class AnalysisStart(RootModel[Annotated[AccountAnalysisStart | GuestAnalysisStart, Field(discriminator="mode")]]):
    pass


class SkillSuggestionStart(DTO):
    specialization: text(120)
    locale: Locale


ApplicationStatus = Literal["not_applied", "applied", "replied", "interview", "rejected", "hired"]


class FeedbackUpdate(DTO):
    corrected_score: Score
    note: text(500, 0) = None


class FeedbackResponse(RootModel[FeedbackUpdate | None]):
    pass


class ApplicationStatusUpdate(DTO):
    application_status: ApplicationStatus


class AnalysisSnapshot(DTO):
    verdict_threshold: VerdictThreshold = Field(default=70,
        description="Threshold frozen at admission, independent of later preference changes.",
        json_schema_extra={"readOnly": True})
    profile_revision: Revision = Field(json_schema_extra={"readOnly": True})
    profile: FreelancerProfile = Field(json_schema_extra={"readOnly": True})
    vacancy: Vacancy = Field(json_schema_extra={"readOnly": True})
    locale: Locale = Field(json_schema_extra={"readOnly": True})
    prompt_version: text(120) = Field(json_schema_extra={"readOnly": True})
    schema_version: text(120) = Field(json_schema_extra={"readOnly": True})
    policy_version: text(120) = Field(json_schema_extra={"readOnly": True})


from .imports import LegacyAnalysisSnapshot, LocalImportRequest


class AnalysisResource(DTO):
    analysis_id: Identifier
    created_at: datetime
    analysis: FitAnalysis
    snapshot: AnalysisSnapshot | LegacyAnalysisSnapshot
    feedback: FeedbackUpdate | None = None
    application_status: ApplicationStatus = "not_applied"
    current_profile_revision: Revision | None = None
    profile_changed: bool | None = None


class HistoryPage(DTO):
    current_verdict_threshold: VerdictThreshold = Field(
        description="Personal threshold applied to this page, suitableCount and nextCursor.")
    suitable_count: int = Field(default=0, ge=0,
        description="Number of analyses meeting the current personal threshold across the entire history, independent of pagination and filters.")
    items: list[AnalysisResource]
    next_cursor: text(2000) | None
    has_more: bool


class ExtractionUrl(DTO):
    type: Literal["url"]
    url: PublicUrl

    @field_validator("url")
    @classmethod
    def http_url(cls, value):
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Expected public HTTP(S) URL")
        return value


class ExtractionText(DTO):
    type: Literal["text"]
    text: text(20_000)


class ExtractionRequest(RootModel[Annotated[ExtractionUrl | ExtractionText, Field(discriminator="type")]]):
    pass


class ExtractionResponse(DTO):
    vacancy: Vacancy


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or any(ord(c) < 32 for c in value):
        raise ValueError('Invalid email address')
    try:
        validate_email(value, check_deliverability=False)
    except EmailNotValidError:
        raise ValueError('Invalid email address') from None
    return value


class LoginCredentials(DTO):
    email: text(254)
    password: Annotated[str, Field(strict=True, min_length=1, max_length=128, json_schema_extra={"writeOnly": True})]

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        return normalize_email(value)


class RegistrationCredentials(LoginCredentials):
    password: Annotated[str, Field(strict=True, min_length=15, max_length=128, json_schema_extra={"writeOnly": True})]


class Credentials(RegistrationCredentials):
    """Legacy planned-contract alias; operations switch to distinct DTOs at HTTP integration."""


class PasswordConfirmation(DTO):
    password: Annotated[str, Field(strict=True, min_length=1, max_length=128, json_schema_extra={"writeOnly": True})]


class EmailRequest(DTO):
    email: text(254)

    @field_validator('email')
    @classmethod
    def valid_email(cls, value):
        return normalize_email(value)


class TokenRequest(DTO):
    token: text(1024)


class PasswordResetConfirm(TokenRequest):
    password: Annotated[str, Field(strict=True, min_length=15, max_length=128, json_schema_extra={"writeOnly": True})]


class UserResource(DTO):
    id: Identifier
    email: text(254) | None
    email_verified: bool


class SessionResource(DTO):
    user: UserResource
    csrf_token: text(1024)


class AuthConfig(DTO):
    guest_enabled: bool


class PortalStartRequest(DTO):
    return_path: text(1024)


class PortalStartResource(DTO):
    authorize_url: text(2048)


class PortalExchangeRequest(DTO):
    code: text(43)
    state: text(43)


class PortalExchangeResource(DTO):
    return_path: text(1024)


class PortalDeletionConfirmation(DTO):
    confirm: Literal[True]


class CsrfResource(DTO):
    csrf_token: text(1024)


from .guests import GuestSession, GuestClaimResult
from .quotas import QuotaResource


class LegacyProfile(FreelancerProfile):
    desired_monthly_income: object = Field(default=None, exclude=True, deprecated=True,
                                          description="Legacy import only; ignored, never persisted")


class LegacyFeedback(FeedbackUpdate):
    created_at: datetime


class LegacyHistoryEntry(DTO):
    id: Identifier
    job_title: text(300)
    score: Score
    status: Literal["GO", "NO_GO"]
    timestamp: text(200)
    created_at: datetime
    analysis: FitAnalysis
    job: Vacancy
    feedback: LegacyFeedback = None


LegacyImportRequest = LocalImportRequest


class EmptyRequest(DTO):
    pass
