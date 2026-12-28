"""A: formal evidence, B: captured replies. Fixed request matrix; no live AI."""
import asyncio
from copy import deepcopy
import json
from uuid import uuid4

import pytest
from llm_fakes import components
from payment_final_cases import final_cases
from payment_proofs import proof_payment
from fitcheck_backend.extraction.ai import TextDraft, TextExtractor, extraction_policy
from fitcheck_backend.extraction.fields import extract_competition
from fitcheck_backend.extraction.payment import Payment, validate_payment
from fitcheck_backend.extraction.payment_amounts import TOKEN, normalized_number
from fitcheck_backend.llm.types import ProviderReply

CASES = final_cases()
PUBLIC = {'fixedBudget','fixedBudgetMax','budgetCurrency','hourlyRateMin','hourlyRateMax',
          'proposalCount','averageBid','averageBidCurrency'}


@pytest.mark.parametrize('case', CASES, ids=lambda c:c['id'])
def test_formal_matrix(case):
    parsed = TextDraft.model_validate(case['prepared'])
    validate_payment(parsed.payment, case['source'])
    if case['group']=='statistics':
        assert extract_competition(case['source']) == case['expected']


@pytest.mark.parametrize('case', [c for c in CASES if c['group']=='money'], ids=lambda c:c['id'])
def test_cropped_money_is_rejected(case):
    payment = deepcopy(case['prepared']['payment'])
    p = payment['proof']
    first = next(t for t in TOKEN.finditer(p['amount']['text']) if t.lastgroup=='number')
    p['amount']['text'] = p['amount']['text'][:first.end()]
    p['numbers'] = [dict(token=first[0],multiplierIndex=None)]
    p['shape'] = 'single'
    payment['minimum'] = float(normalized_number(first[0]))
    payment['maximum'] = None
    with pytest.raises(ValueError, match='Preserve every endpoint'):
        validate_payment(Payment.model_validate(payment), case['source'])


@pytest.mark.parametrize('case', CASES, ids=lambda c:c['id'])
def test_one_call_public_draft(case):
    policy = extraction_policy()
    reply = ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    gateway, _, ledger, adapter = components([reply,reply], policy=policy)
    result = asyncio.run(TextExtractor(gateway,policy).extract(uuid4(),case['source']))
    assert {k:result[k] for k in PUBLIC if k in result} == case['expected']
    assert result['description']==case['source'] and result['title']==case['prepared']['title']
    assert result['skills']==case['prepared']['skills']
    assert len(adapter.calls)==1
    assert all(r['state']=='succeeded' for r in ledger.rows.values())
    assert not {'payment','proof','independentQuantities'} & result.keys()


@pytest.mark.parametrize('quote', ['1000', '000 words', '$500', '1000 USD', '1000 word', 'missing'])
def test_invalid_independent_evidence_is_rejected(quote):
    source = 'Write an article. Fixed budget: $500—1000 words; 1000 USD elsewhere.'
    payment = proof_payment(source,'$500',['500'])
    payment['proof']['independentQuantities'] = [dict(text=quote,occurrence=0)]
    with pytest.raises(ValueError):
        validate_payment(Payment.model_validate(payment),source)


def test_declaration_does_not_override_an_unambiguous_money_connector():
    source = 'Fixed budget: $500–800 words required for the project.'
    payment = proof_payment(source,'$500',['500'])
    payment['proof']['independentQuantities'] = [dict(text='800 words',occurrence=0)]
    with pytest.raises(ValueError, match='Preserve every endpoint'):
        validate_payment(Payment.model_validate(payment),source)


def test_new_proofs_do_not_use_numeric_order_to_infer_independence():
    source = 'Fixed budget: $500—2 weeks to deliver the project.'
    payment = proof_payment(source,'$500',['500'])
    payment['proof']['independentQuantities'] = []
    with pytest.raises(ValueError):
        validate_payment(Payment.model_validate(payment),source)
