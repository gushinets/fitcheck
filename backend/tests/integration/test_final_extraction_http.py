"""Fixed final DEV-1054 matrix through account and guest admission."""
import json
import pytest
from payment_final_cases import final_cases
from test_profile_http import profile_http, WEB
from test_extraction_http import ai_extraction  # noqa: F401 - shared provider fixture
from fitcheck_backend.llm.types import ProviderReply

pytestmark = pytest.mark.integration


@pytest.mark.parametrize('mode',['account','guest'])
@pytest.mark.parametrize('case',final_cases(),ids=lambda c:c['id'])
def test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case):
    from test_guest_sessions_http import guest
    _, client, runtime, _, headers = profile_http
    if mode=='guest':
        session,_ = guest(client)
        headers={'Origin':WEB,'X-CSRF-Token':session['csrfToken']}
    async def captured(**kwargs):
        ai_extraction.append(kwargs)
        return ProviderReply(json.dumps(case['prepared']),100,40,None,None)
    adapter=runtime.extraction.text_extractor.__self__.structured.gateway.adapter
    monkeypatch.setattr(adapter,'complete',captured)
    response=client.post('/v1/extractions',params={'mode':mode},headers=headers,
        json={'type':'text','text':case['source']})
    assert response.status_code==200,response.text
    result=response.json()['vacancy']
    keys={'fixedBudget','fixedBudgetMax','budgetCurrency','hourlyRateMin','hourlyRateMax',
          'proposalCount','averageBid','averageBidCurrency'}
    assert {k:result[k] for k in keys if k in result}==case['expected']
    assert result['description']==case['source']
    assert result['title']==case['prepared']['title'] and result['skills']==case['prepared']['skills']
    assert len(ai_extraction)==case.get('expected_attempts', 1)
    assert not {'payment','proof','independentQuantities'} & result.keys()


@pytest.mark.parametrize('mode',['account','guest'])
def test_recipient_count_regression(profile_http, monkeypatch, ai_extraction, mode):
    from payment_final_cases import recipient_case
    test_final_draft(profile_http,monkeypatch,ai_extraction,mode,recipient_case())


@pytest.mark.parametrize('mode',['account','guest'])
@pytest.mark.parametrize('case',__import__('payment_final_cases').scaled_recipient_cases(),ids=lambda c:c['id'])
def test_scaled_recipient_regression(profile_http,monkeypatch,ai_extraction,mode,case):
    test_final_draft(profile_http,monkeypatch,ai_extraction,mode,case)


@pytest.mark.parametrize('mode',['account','guest'])
@pytest.mark.parametrize('case',__import__('payment_final_cases').sentence_period_cases(),ids=lambda c:c['id'])
def test_sentence_period_regression(profile_http,monkeypatch,ai_extraction,mode,case):
    test_final_draft(profile_http,monkeypatch,ai_extraction,mode,case)


@pytest.mark.parametrize('mode',['account','guest'])
def test_mixed_multiplier_regression(profile_http,monkeypatch,ai_extraction,mode):
    from payment_final_cases import mixed_multiplier_case
    case=mixed_multiplier_case()
    # The API requires a full description; keep the exact proof context linked
    # to the review's original short monetary source inside that description.
    case={**case,'source':'Implement the project. '+case['source']}
    test_final_draft(profile_http,monkeypatch,ai_extraction,mode,case)


@pytest.mark.parametrize('mode',['account','guest'])
@pytest.mark.parametrize('case',__import__('payment_final_cases').decimal_and_scale_owner_cases(),ids=lambda c:c['id'])
def test_decimal_and_scale_owner_regression(profile_http,monkeypatch,ai_extraction,mode,case):
    if len(case['source'])<30:
        case={**case,'source':'Implement the project. '+case['source']}
    test_final_draft(profile_http,monkeypatch,ai_extraction,mode,case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').leading_separator_cases(), ids=lambda c: c['id'])
def test_leading_separator_regression(profile_http, monkeypatch, ai_extraction, mode, case):
    case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').decimal_boundary_cases(), ids=lambda c: c['id'])
def test_decimal_boundary_regression(profile_http, monkeypatch, ai_extraction, mode, case):
    case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').grouped_precision_cases(), ids=lambda c: c['id'])
def test_grouped_precision_regression(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').dollar_suffix_currency_cases(), ids=lambda c: c['id'])
def test_dollar_suffix_currency_regression(profile_http, monkeypatch, ai_extraction, mode, case):
    case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').unscaled_fraction_cases(), ids=lambda c: c['id'])
def test_unscaled_fraction_regression(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)
    if mode == 'account':
        _, client, _, _, headers = profile_http
        vacancy = dict(id='fractional-task', title=case['prepared']['title'],
            description=case['source'], skills=case['prepared']['skills'], **case['expected'])
        response = client.put('/v1/draft', headers=headers, json={'vacancy': vacancy, 'locale': 'en'})
        assert response.status_code == 200, response.text
        restored = client.get('/v1/draft').json()['vacancy']
        assert restored['fixedBudget'] == 0.003
        assert restored['budgetCurrency'] == case['expected']['budgetCurrency']


@pytest.mark.parametrize('mode', ['account', 'guest'])
def test_technology_list_non_currency_role(profile_http, monkeypatch, ai_extraction, mode):
    from payment_final_cases import non_currency_code_case
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, non_currency_code_case())


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').forged_cad_non_currency_cases(), ids=lambda c: c['id'])
def test_forged_cad_role_cannot_publish_usd(profile_http, monkeypatch, ai_extraction, mode, case):
    case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').parenthesized_cad_cases(), ids=lambda c: c['id'])
def test_parenthesized_cad_cannot_publish_usd(profile_http, monkeypatch, ai_extraction, mode, case):
    case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').parenthesized_cad_quantity_cases(),
    *__import__('payment_final_cases').reserved_prefix_case_variants(),
    *__import__('payment_final_cases').complete_parenthesized_usd_cases(),
], ids=lambda c: c['id'])
def test_currency_binding_review_regressions(profile_http, monkeypatch, ai_extraction, mode, case):
    if len(case['source']) < 30:
        case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').currency_suffix_before_quantity_cases(),
    *__import__('payment_final_cases').currency_suffix_before_quantity_cases(corrected=True),
], ids=lambda c: c['id'])
def test_currency_suffix_before_quantity(profile_http, monkeypatch, ai_extraction, mode, case):
    if len(case['source']) < 30:
        case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').same_line_currency_prefix_cases(), ids=lambda c: c['id'])
def test_currency_uses_its_own_line(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').currency_ownership_matrix(),
    *__import__('payment_final_cases').currency_ownership_rejection_cases(),
], ids=lambda c: c['id'])
def test_structured_currency_ownership_gate(profile_http, monkeypatch, ai_extraction, mode, case):
    if len(case['source']) < 30:
        case = {**case, 'source': 'Implement the project. ' + case['source']}
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').compact_currency_donor_cases(), ids=lambda c: c['id'])
def test_compact_currency_binding(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').parenthesized_currency_range_cases(),
    *__import__('payment_final_cases').parenthesized_currency_range_cases(cropped=True),
    *__import__('payment_final_cases').compact_currency_suffix_cases(),
], ids=lambda c: c['id'])
def test_currency_range_and_suffix_review(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', [
    *__import__('payment_final_cases').qualified_dollar_range_cases(),
    *__import__('payment_final_cases').qualified_dollar_range_cases(cropped=True),
], ids=lambda c: c['id'])
def test_qualified_dollar_range_review(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)


@pytest.mark.parametrize('mode', ['account', 'guest'])
@pytest.mark.parametrize('case', __import__('payment_final_cases').spaced_dollar_evidence_cases(), ids=lambda c: c['id'])
def test_spaced_dollar_evidence_review(profile_http, monkeypatch, ai_extraction, mode, case):
    test_final_draft(profile_http, monkeypatch, ai_extraction, mode, case)
