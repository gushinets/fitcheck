"""Text-to-draft extraction through the shared, metered provider gateway."""
import json
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, model_validator

from ..contracts.domain import DTO, Currency, Skill, Vacancy, number, text
from ..llm.context import operation_context
from ..llm.policy import ProviderPolicy, resolve_model
from ..llm.structured import StructuredExecutor
from .fields import (NUMBER, CURRENCY, UNSUPPORTED_PERIOD, amount, currency,
    unique_skills, extract_competition, extract_description_fields)
from .prompt import INSTRUCTIONS

# A bare "rate" can mean conversion rate; only explicit hour units count.
EXPLICIT_HOURLY = re.compile(
    r'\bhourly\b|per\s+hour|/\s*(?:h\b|hr\b|hour\b|час)'
    r'|(?:в|за)\s+час|почасов\w*', re.I)


def extraction_policy(model='gpt-6-luna'):
    # The HTTP relay has a 30s deadline. Leave time for admission and settlement.
    return ProviderPolicy('extraction', model=resolve_model(model), gateway_model=f'openai/{model}',
        schema_version='fitcheck.extraction.v1', max_calls=2, transport_attempts=1,
        deadline_seconds=22, attempt_seconds=20, max_tokens=1600)


class Payment(DTO):
    kind: Literal['fixed', 'hourly']
    minimum: number(100_000_000) | None
    maximum: number(100_000_000) | None
    currency: Currency | None
    evidence: text(2000)

    @model_validator(mode='after')
    def valid_range(self):
        if self.minimum is None and self.maximum is None:
            raise ValueError('Payment requires an amount')
        if self.minimum is not None and self.maximum is not None and self.maximum < self.minimum:
            raise ValueError('Payment range must be ordered')
        if self.kind == 'hourly' and max(self.minimum or 0, self.maximum or 0) > 100_000:
            raise ValueError('Hourly rate is too large')
        return self


class TextDraft(DTO):
    title: text(300)
    skills: Annotated[list[Skill], Field(max_length=100)]
    payment: Payment | None


def validate_payment(payment, source):
    if payment is None:
        return
    quote = payment.evidence
    if quote not in source:
        raise ValueError('Payment evidence must be copied exactly from the task')
    contexts = []
    for match in re.finditer(re.escape(quote), source):
        start = source.rfind('\n', 0, match.start()) + 1
        end = source.find('\n', match.end())
        contexts.append(source[start:end if end >= 0 else len(source)])
    if any(UNSUPPORTED_PERIOD.search(context) for context in contexts):
        raise ValueError('This payment period cannot be represented')
    if any((payment.kind == 'hourly') != bool(EXPLICIT_HOURLY.search(context)) for context in contexts):
        raise ValueError('Preserve the explicitly stated payment period')
    numbers = {amount(match[0]) for match in re.finditer(NUMBER, quote)}
    if any(value is not None and value not in numbers for value in (payment.minimum, payment.maximum)):
        raise ValueError('Payment amounts must occur in the evidence')
    currencies = {value for match in re.finditer(CURRENCY, quote, re.I) if (value := currency(match[0]))}
    if currencies != ({payment.currency} if payment.currency else set()):
        raise ValueError('Preserve the explicitly stated currency')
    recognized = extract_description_fields(quote)
    lower = recognized.get('hourlyRateMin' if payment.kind == 'hourly' else 'fixedBudget')
    upper = recognized.get('hourlyRateMax' if payment.kind == 'hourly' else 'fixedBudgetMax')
    if lower is not None and upper is not None and lower != upper:
        if (payment.minimum, payment.maximum) != (lower, upper):
            raise ValueError('Preserve both ends of the payment range')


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
            max_tokens=self.policy.max_tokens, validator=validate)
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
