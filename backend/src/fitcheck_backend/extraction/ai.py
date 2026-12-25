"""Text-to-draft extraction through the shared, metered provider gateway."""
import json
from typing import Annotated
from uuid import uuid4

from pydantic import Field, ValidationError

from ..contracts.domain import DTO, Skill, Vacancy, text
from ..llm.context import operation_context
from ..llm.policy import ProviderPolicy, resolve_model
from ..llm.structured import StructuredExecutor
from .fields import unique_skills, extract_competition
from .prompt import INSTRUCTIONS
from .payment import Payment, validate_payment


def extraction_policy(model='gpt-6-luna'):
    # The HTTP relay has a 30s deadline. Leave time for admission and settlement.
    return ProviderPolicy('extraction', model=resolve_model(model), gateway_model=f'openai/{model}',
        schema_version='fitcheck.extraction.v3', max_calls=2, transport_attempts=1,
        deadline_seconds=22, attempt_seconds=20, max_tokens=1600)


class TextDraft(DTO):
    title: text(300, min_length=2)
    skills: Annotated[list[Skill], Field(max_length=100)]
    payment: Payment | None


def unpaid_draft(content):
    """Only salvage valid title/skills after both structured-output attempts."""
    try:
        raw = json.loads(content)
        if not isinstance(raw,dict) or set(raw)!={'title','skills','payment'}:
            return None
        return TextDraft.model_validate({'title':raw['title'], 'skills':raw['skills'], 'payment':None})
    except (ValueError, KeyError, TypeError, ValidationError):
        return None



class TextExtractor:
    def __init__(self, gateway, policy):
        self.structured = StructuredExecutor(gateway)
        self.policy = policy

    async def extract(self, owner_id, source):
        self.structured.gateway.ensure_available()
        context = operation_context(owner_id, None, self.policy)
        async def validate(output):
            validate_payment(output.payment, source)
        result = await self.structured.run(context=context, schema=TextDraft, operation='extraction.text',
            instructions=INSTRUCTIONS, input=json.dumps({'text': source}, ensure_ascii=False),
            max_tokens=self.policy.max_tokens, validator=validate, validation_fallback=unpaid_draft)
        output = result.output
        payload = {'id': str(uuid4()), 'title': output.title, 'description': source,
            'skills': unique_skills(output.skills), **extract_competition(source)}
        if payment := output.payment:
            if payment.currency:
                payload['budgetCurrency'] = payment.currency
            if payment.kind == 'hourly':
                if payment.minimum is not None:
                    payload['hourlyRateMin'] = payment.minimum
                if payment.maximum is not None:
                    payload['hourlyRateMax'] = payment.maximum
            else:
                if payment.minimum is not None:
                    payload['fixedBudget'] = payment.minimum
                if payment.maximum is not None:
                    payload['fixedBudgetMax'] = payment.maximum
        payload['provenance'] = {key: 'text' for key in payload if key != 'id'}
        return Vacancy.model_validate(payload).model_dump(mode='json', by_alias=True)


async def extract_with_provider(settings, engine, owner_id, source):
    from ..llm.gateway import ProviderGateway
    from ..llm.litellm_adapter import LiteLlmAdapter
    from ..storage.provider_repository import ProviderLedger
    from ..quotas.policy import QuotaPolicy
    key = settings.open_ai_key.get_secret_value() if settings.open_ai_key else None
    adapter = LiteLlmAdapter(key)
    try:
        gateway = ProviderGateway(adapter, ProviderLedger(engine, policy=QuotaPolicy.from_settings(settings)))
        return await TextExtractor(gateway, extraction_policy(settings.open_ai_model)).extract(owner_id, source)
    finally:
        await adapter.aclose()
