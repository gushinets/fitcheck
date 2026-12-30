"""Loopback-only E2E fixture. Real auth/storage/queue; captured mail and free deterministic results.

Always uses a dedicated fitcheck_e2e_test database, never backend/.env.
"""
import asyncio
import json
import os
import threading
from pathlib import Path
from contextlib import asynccontextmanager

import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from portal_fixture import install_portal_fixture

from fitcheck_backend.config import Settings
from fitcheck_backend.api.app import create_app
from fitcheck_backend.api.runtime import AuthRuntime
from fitcheck_backend.storage.migrate import run_migrations
from fitcheck_backend.storage.job_queue import JobQueue
from fitcheck_backend.storage.job_publication import JobPublication
from fitcheck_backend.jobs.envelope import decode_envelope
from fitcheck_backend.contracts.resources import AnalysisSnapshot
from fitcheck_backend.contracts.domain import FitAnalysis
from fitcheck_backend.analysis.service import AnalysisResult
from fitcheck_backend.imports.execution import ImportExecutor
from fitcheck_backend.extraction.network import PublicPageResponse
from fitcheck_backend.extraction.errors import ExtractionError

url = make_url(os.environ.get('FITCHECK_E2E_DATABASE_URL', 'postgresql+psycopg://fitcheck_test:fitcheck_test@127.0.0.1:55464/fitcheck_e2e_test'))
if url.database != 'fitcheck_e2e_test' or url.host not in {'127.0.0.1', 'localhost'}:
    raise RuntimeError('E2E requires a loopback database named fitcheck_e2e_test')
admin = create_engine(url.set(database='postgres'), isolation_level='AUTOCOMMIT')
with admin.connect() as connection:
    if not connection.scalar(text("SELECT 1 FROM pg_database WHERE datname = 'fitcheck_e2e_test'")):
        connection.execute(text('CREATE DATABASE fitcheck_e2e_test'))
admin.dispose()
settings = Settings(env='test', database_url=url.render_as_string(hide_password=False),
    auth_enabled=True, jobs_enabled=True, guest_enabled=True, auth_secret='ab' * 32,
    allowed_origins=['http://127.0.0.1:38153'], auth_web_base_url='http://127.0.0.1:38153',
    guest_create_hourly_limit=100, guest_create_daily_limit=100,
    portal_api_url='http://127.0.0.1:38154',
    portal_authorize_url='http://127.0.0.1:38154/en/backend/authorize',
    portal_service_key='local-e2e', portal_consumer_id='fitcheck-e2e',
    portal_tenant_id='test', portal_region='local',
    portal_credential_key='bc' * 32, portal_credential_key_id='local-e2e')
run_migrations(settings)


from fitcheck_backend.auth.rate_limit import POLICIES
POLICIES["bootstrap"] = [("ip", 200, 900)]

runtime = AuthRuntime(settings)
with runtime.engine.begin() as connection:
    connection.execute(text('TRUNCATE owners, provider_calls, auth_rate_buckets CASCADE'))
app = create_app(settings, auth_runtime=runtime)
install_portal_fixture(app, runtime)


@app.post("/testing/guest-mode")
def set_guest_mode(enabled: bool):
    settings.guest_enabled = enabled
    return {"guestEnabled": settings.guest_enabled}

domain = json.loads((Path(__file__).parents[1] / 'backend/tests/fixtures/domain.json').read_text(encoding='utf-8'))


# Captured provider output: exercise structured validation/accounting without paid I/O.
from decimal import Decimal
from fitcheck_backend.extraction.ai import TextExtractor, extraction_policy
from fitcheck_backend.llm.gateway import ProviderGateway
from fitcheck_backend.llm.types import ProviderReply
from fitcheck_backend.llm.pricing import RATE_VERSION
from fitcheck_backend.storage.provider_repository import ProviderLedger


class CapturedTextAdapter:
    def available(self): return True
    async def complete(self, **kwargs):
        source = json.loads(kwargs['messages'][1]['content'])['text']
        corpus = json.loads((Path(__file__).parents[1] / 'test-fixtures/extraction-payment-semantics.json').read_text(encoding="utf-8"))
        output = next((c['prepared'] for c in corpus if c['source']==source), None)
        if output is None:
            title, _, description = source.partition('\n')
            # Explicit prepared protocol templates for older E2E flows with
            # generated titles. This adapter does not evaluate model semantics.
            templates = {
                'Build a React application with TypeScript and accessible forms for customers.': dict(skills=['React','TypeScript'],payment=None),
                'Build a React app. English B2 is required for client calls.': dict(skills=['React'],payment=None),
            }
            template = templates.get(description)
            if template is None:
                manual = 'Build reliable n8n workflows connecting webhooks and customer APIs. Remote work, all communication in English. Hourly budget: USD 25-35. Proposals: 248. Average bid: 500 USD.'
                if description != manual:
                    raise AssertionError('E2E text extraction requires an explicit captured provider reply')
                template = dict(skills=['n8n','API','Webhooks'],payment=dict(kind='hourly',minimum=25,maximum=35,currency='USD',proof=dict(
                    context=dict(text='Hourly budget: USD 25-35.',occurrence=0),amount=dict(text='USD 25-35',occurrence=0),
                    numbers=[dict(token='25',multiplierIndex=None),dict(token='35',multiplierIndex=None)],
                    currencies=[dict(text='USD',occurrence=0)],period=dict(unit='hour',quote=dict(text='Hourly budget:',occurrence=0)),shape='range')))
            output=dict(title=title,**template)
        return ProviderReply(json.dumps(output), 100, 40, Decimal('0.00003'), 'USD',
            cached_input_tokens=0, cache_write_tokens=0, cost_basis='estimated', rate_version=RATE_VERSION,
            service_tier='default', processing_region='global', response_model='gpt-6-luna')


runtime.extraction.text_extractor = TextExtractor(
    ProviderGateway(CapturedTextAdapter(), ProviderLedger(runtime.engine)), extraction_policy()).extract


def captured_task_page(url):
    if url != 'https://tasks.example.test/projects/n8n/task?ref=history#details':
        raise ExtractionError('fetch_failed')
    return PublicPageResponse('https://tasks.example.test/projects/n8n/canonical-task', 'text/plain',
        'n8n integration task\nBuild reliable n8n automations connecting customer tools and CRM APIs.\nSkills: n8n, TypeScript\nProposals: 171')


# Replace only the external page fetch; extraction/auth/API/storage remain real.
runtime.extraction.fetch_page = captured_task_page


stop = threading.Event()


def worker():
    queue, publication = JobQueue(runtime.engine), JobPublication(runtime.engine)
    while not stop.wait(.1):
        lease = queue.claim()
        if lease is None: continue
        # Keep a job in flight long enough to test reload/recovery.
        if stop.wait(2): return
        if lease.type == 'analysis':
            e = decode_envelope(lease.type, lease.input)
            snapshot = AnalysisSnapshot(profileRevision=e.profile_revision, profile=e.profile, vacancy=e.vacancy,
                locale=e.locale, promptVersion=e.versions.prompt_version, schemaVersion=e.versions.schema_version,
                policyVersion=e.versions.policy_version, verdictThreshold=e.verdict_threshold)
            # Captured fixture outcomes exercise both history verdicts without a paid model.
            analysis = dict(domain['analysis'])
            if e.vacancy.title == 'Persisted React task':
                analysis['score'] = 40
            if e.vacancy.title == 'English B2 profile check':
                ru = e.locale == 'ru'
                requirement = 'Английский B2 для звонков с клиентом' if ru else 'English B2 for client calls'
                analysis.update({'strengths': [],
                    'risks': [requirement + (' — уровень не указан.' if ru else ' — level not specified.')],
                    'unverifiedRequirements': [{'field': 'englishLevel', 'requirement': requirement,
                        'taskQuote': 'English B2 is required for client calls.', 'important': True}],
                    'fitCondition': 'Подходит, если вы подтвердите английский B2 для звонков с клиентом' if ru else 'Suitable if you confirm English B2 for client calls'})
            analysis['verdictThreshold'] = e.verdict_threshold
            analysis['status'] = 'GO' if analysis['score'] >= e.verdict_threshold else 'NO_GO'
            if analysis['status'] == 'NO_GO':
                analysis.pop('fitCondition', None)
            publication.succeed_analysis(lease, AnalysisResult(FitAnalysis.model_validate(analysis), snapshot))
        elif lease.type == 'skill_suggestions':
            publication.succeed_suggestions(lease, [
                'React', 'TypeScript',
                'CrossBrowserAccessibilityEngineeringAndComplexInteractiveInterfaceDevelopment',
                'Интеграция и автоматизация сложных пользовательских интерфейсов',
            ])
        else:
            report = asyncio.run(ImportExecutor(runtime.engine).execute(lease))
            publication.succeed_import(lease, report)


@asynccontextmanager
async def lifecycle(_app):
    thread = threading.Thread(target=worker, daemon=True); thread.start()
    try: yield
    finally: stop.set(); thread.join(timeout=5); runtime.close()


app.router.lifespan_context = lifecycle
if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=38154, log_level='warning')
