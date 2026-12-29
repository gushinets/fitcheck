from decimal import Decimal
from pydantic import BeforeValidator
from typing import Annotated
from typing import Literal
from urllib.parse import urlsplit
import ipaddress
import re
from pydantic import Field, SecretStr, field_validator, model_validator
from email_validator import validate_email, EmailNotValidError
from pydantic_settings import BaseSettings, SettingsConfigDict


def not_bool(value):
    if isinstance(value, bool):
        raise ValueError('Boolean is not a numeric limit')
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FITCHECK_", extra="forbid", hide_input_in_errors=True, populate_by_name=True)
    database_url: SecretStr | None = None
    open_ai_key: SecretStr | None = Field(default=None, validation_alias='OPEN_AI_KEY')
    open_ai_model: Literal['gpt-6-luna'] = Field(default='gpt-6-luna', validation_alias='OPEN_AI_MODEL')
    pool_size: int = Field(default=2, ge=1, le=20)
    max_overflow: int = Field(default=3, ge=0, le=20)
    pool_timeout_seconds: int = Field(default=5, ge=1, le=60)
    statement_timeout_ms: int = Field(default=15000, ge=1, le=300000)
    env: Literal["dev", "test", "production"] = "dev"
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    allowed_origins: list[str] = Field(default_factory=list)
    log_level: Literal["debug", "info", "warning", "error", "critical"] = "info"
    api_body_max_bytes: int = Field(default=1_048_576, ge=1, le=16_777_216)
    auth_enabled: bool = False
    ops_token: SecretStr | None = Field(default=None, min_length=32, max_length=256)
    ops_state_dir: str = '/var/lib/fitcheck-ops'
    metrics_enabled: bool = False
    metrics_environment: Literal["development", "production", "test"] | None = None
    metrics_database_environment: Literal["development", "production", "test"] | None = None
    metrics_ingest_key: SecretStr | None = None
    metrics_campaign_codes: list[str] = Field(default_factory=list)
    metrics_rate_limit_per_minute: Annotated[int, BeforeValidator(not_bool)] = Field(default=1200, ge=1, le=100000)
    metrics_visitor_rate_limit_per_minute: Annotated[int, BeforeValidator(not_bool)] = Field(default=60, ge=1, le=100000)
    jobs_enabled: bool = False
    guest_enabled: bool = False
    guest_ttl_seconds: Annotated[int, BeforeValidator(not_bool)] = Field(default=86400, ge=1, le=604800)
    guest_demo_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=1, ge=1, le=10000000)
    guest_suggestions_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=5, ge=1, le=10000000)
    guest_extraction_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=10, ge=1, le=10000000)
    guest_max_active_jobs: Annotated[int, BeforeValidator(not_bool)] = Field(default=1, ge=1, le=10000000)
    account_analysis_daily_limit: Annotated[int | None, BeforeValidator(not_bool)] = Field(default=20, ge=1, le=10000000)
    account_suggestions_daily_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=50, ge=1, le=10000000)
    account_extraction_daily_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=100, ge=1, le=10000000)
    account_max_active_jobs: Annotated[int, BeforeValidator(not_bool)] = Field(default=2, ge=1, le=10000000)
    guest_create_hourly_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=3, ge=1, le=10000000)
    guest_create_daily_limit: Annotated[int, BeforeValidator(not_bool)] = Field(default=10, ge=1, le=10000000)
    budget_analysis_calls: Annotated[int, BeforeValidator(not_bool)] = Field(default=8, ge=1, le=10000000)
    budget_suggestions_calls: Annotated[int, BeforeValidator(not_bool)] = Field(default=4, ge=1, le=10000000)
    budget_analysis_tokens: Annotated[int, BeforeValidator(not_bool)] = Field(default=40000, ge=1, le=10000000)
    budget_suggestions_tokens: Annotated[int, BeforeValidator(not_bool)] = Field(default=10000, ge=1, le=10000000)
    budget_analysis_usd: Annotated[Decimal, BeforeValidator(not_bool)] = Field(default=Decimal("0.02"), gt=0, le=1000000, allow_inf_nan=False, decimal_places=12)
    budget_suggestions_usd: Annotated[Decimal, BeforeValidator(not_bool)] = Field(default=Decimal("0.005"), gt=0, le=1000000, allow_inf_nan=False, decimal_places=12)
    budget_extraction_calls: Annotated[int, BeforeValidator(not_bool)] = Field(default=2, ge=1, le=10000000)
    budget_extraction_tokens: Annotated[int, BeforeValidator(not_bool)] = Field(default=150000, ge=1, le=10000000)
    budget_extraction_usd: Annotated[Decimal, BeforeValidator(not_bool)] = Field(default=Decimal("0.02"), gt=0, le=1000000, allow_inf_nan=False, decimal_places=12)
    budget_guest_usd: Annotated[Decimal, BeforeValidator(not_bool)] = Field(default=Decimal("0.05"), gt=0, le=1000000, allow_inf_nan=False, decimal_places=12)
    budget_account_daily_usd: Annotated[Decimal | None, BeforeValidator(not_bool)] = Field(default=Decimal("0.50"), gt=0, le=1000000, allow_inf_nan=False, decimal_places=12)
    budget_deployment_daily_usd: Annotated[Decimal | None, BeforeValidator(not_bool)] = Field(default=Decimal("10.00"), gt=0, le=1000000, allow_inf_nan=False, decimal_places=12)

    auth_secret: SecretStr | None = None
    portal_api_url: str | None = None
    portal_authorize_url: str | None = None
    portal_service_key: SecretStr | None = None
    portal_consumer_id: str | None = None
    portal_tenant_id: str | None = None
    portal_region: str | None = None
    portal_credential_key: SecretStr | None = None
    portal_credential_key_id: str | None = None
    auth_web_base_url: str | None = None
    trusted_proxy_ips: list[str] = Field(default_factory=list)
    smtp_host: str | None = None
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_security: Literal['smtps', 'starttls'] | None = None

    @field_validator('account_analysis_daily_limit', 'budget_account_daily_usd', 'budget_deployment_daily_usd', mode='before')
    @classmethod
    def unlimited_daily_limits(cls, value):
        return None if not isinstance(value, bool) and value in (0, '0') else value

    @field_validator('metrics_campaign_codes')
    @classmethod
    def valid_campaigns(cls, values):
        if len(values) > 100 or any(re.fullmatch(r'[a-z][a-z0-9_]{0,79}', value) is None for value in values):
            raise ValueError('Invalid campaign allowlist')
        return list(dict.fromkeys(values))

    @property
    def metrics_configured(self):
        return bool(self.metrics_enabled and self.database_url is not None and self.metrics_environment is not None
                    and self.metrics_ingest_key is not None and self.metrics_ingest_key.get_secret_value())

    @field_validator('auth_secret')
    @classmethod
    def valid_secret(cls, value):
        if value is not None and re.fullmatch(r'(?:[0-9a-fA-F]{2}){32,}', value.get_secret_value()) is None:
            raise ValueError('Invalid authentication secret')
        return value

    @field_validator('trusted_proxy_ips')
    @classmethod
    def valid_proxies(cls, values):
        for value in values:
            try:
                ipaddress.ip_network(value, strict=False)
            except ValueError:
                raise ValueError('Expected an explicit trusted proxy IP or CIDR') from None
        return values

    @model_validator(mode='after')
    def auth_configuration(self):
        if self.auth_enabled and (self.database_url is None or self.auth_secret is None or self.auth_web_base_url is None):
            raise ValueError('Authentication requires database, secret and web base URL')
        if self.auth_web_base_url is not None:
            p = urlsplit(self.auth_web_base_url)
            if (p.scheme not in {'http', 'https'} or not p.hostname or p.username or p.password
                    or p.path or p.query or p.fragment or self.auth_web_base_url != f'{p.scheme}://{p.netloc}'
                    or self.env == 'production' and p.scheme != 'https'):
                raise ValueError('Invalid authentication web base URL')
            _ = p.port
        portal = self.make_portal_client()
        self.make_portal_cipher(required=portal is not None)
        smtp = [self.smtp_host, self.smtp_port, self.smtp_username, self.smtp_password, self.smtp_from, self.smtp_security]
        if any(x is not None for x in smtp) and not all(x is not None and str(x) for x in smtp):
            raise ValueError('SMTP settings must be complete')
        if self.smtp_host is not None:
            if any(c.isspace() or ord(c) < 32 for c in self.smtp_host) or any(c in self.smtp_host for c in '/@?#'):
                raise ValueError('Invalid SMTP host')
            try:
                validate_email(self.smtp_from, check_deliverability=False)
            except EmailNotValidError:
                raise ValueError('Invalid SMTP sender') from None
            if '\r' in self.smtp_from or '\n' in self.smtp_from:
                raise ValueError('Invalid SMTP sender')
        return self

    def make_portal_client(self):
        from .integrations.anytoolai.client import PortalClient
        from .integrations.anytoolai.contracts import PortalScope

        api, authorize, key, consumer, tenant, region = (
            self.portal_api_url, self.portal_authorize_url, self.portal_service_key,
            self.portal_consumer_id, self.portal_tenant_id, self.portal_region,
        )
        if all(value is None for value in (api, authorize, key, consumer, tenant, region)):
            return None
        if not (api and authorize and key and consumer and tenant and region):
            raise ValueError("Payment Portal settings must be complete")
        if self.env == "production" and any(
            urlsplit(url).scheme != "https" for url in (api, authorize)
        ):
            raise ValueError("Production Payment Portal endpoints require HTTPS")
        return PortalClient(
            api_url=api,
            authorize_url=authorize,
            service_key=key.get_secret_value(),
            scope=PortalScope(consumer, tenant, region),
        )

    def make_portal_cipher(self, *, required):
        from .auth.portal_secrets import CredentialCipher

        key, key_id = self.portal_credential_key, self.portal_credential_key_id
        if key is None and key_id is None and not required:
            return None
        if key is None or key_id is None or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", key_id):
            raise ValueError("Payment Portal credential encryption settings must be complete")
        raw = key.get_secret_value()
        if not re.fullmatch(r"[0-9a-fA-F]{64}", raw):
            raise ValueError("Invalid Payment Portal credential encryption key")
        return CredentialCipher(key_id, bytes.fromhex(raw))

    @field_validator("allowed_origins")
    @classmethod
    def exact_origins(cls, values: list[str]) -> list[str]:
        for value in values:
            url = urlsplit(value)
            if ("*" in value or url.scheme not in {"http", "https"}
                    or not url.hostname or url.username or url.password or url.path
                    or url.query or url.fragment or value != f"{url.scheme}://{url.netloc}"):
                raise ValueError("Only exact HTTP(S) origins are allowed")
            _ = url.port
        return list(dict.fromkeys(values))
