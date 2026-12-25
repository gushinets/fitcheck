import asyncio
from contextlib import nullcontext
from uuid import uuid4

from pydantic import ValidationError

from ..auth.access import require_verified
from ..contracts.resources import ExtractionRequest, ExtractionResponse
from ..contracts.domain import Vacancy
from .content import extract_content
from .errors import ExtractionError
from ..llm.errors import LlmError
from .network import fetch_public_page


class ExtractionService:
    def __init__(self, limiter, *, fetch_page=fetch_public_page,quotas=None,text_extractor=None):
        self.text_extractor = text_extractor
        self.quotas = quotas
        self.limiter = limiter
        self.fetch_page = fetch_page

    def extract(self, principal, request: ExtractionRequest, client_ip: str) -> ExtractionResponse:
        if getattr(principal,'mode',None)=='guest':
            self.limiter.enforce('guest_extraction',{'guest':str(principal.owner_id),'ip':client_ip},rules=[('guest',10,60),('ip',60,900)])
        else:
            if not hasattr(principal,'mode'):require_verified(principal)
            self.limiter.enforce('extraction', {'user': str(principal.user_id), 'ip': client_ip})
        with self.quotas.extraction(principal) if self.quotas is not None else nullcontext():
            return self._extract(request, principal.owner_id)

    def _extract(self,request,owner_id):
        value = request.root
        if value.type == 'url':
            page = self.fetch_page(value.url)
            payload = extract_content(page.body, content_type=page.content_type, source_url=page.final_url)
        else:
            if len(value.text) < 30:
                raise ExtractionError('extraction_insufficient')
            if self.text_extractor is None:
                raise ExtractionError('service_unavailable')
            try:
                payload = asyncio.run(self.text_extractor(owner_id, value.text))
            except LlmError as exc:
                raise ExtractionError('rate_limited' if exc.code == 'rate_limit' else exc.code) from None
        if len(payload.get('title', '')) < 2 or len(payload.get('description', '')) < 30:
            raise ExtractionError('extraction_insufficient')
        try:
            vacancy = Vacancy.model_validate({'id': str(uuid4()), **payload})
        except ValidationError:
            raise ExtractionError('extraction_insufficient') from None
        # The caller reviews/edits this vacancy and explicitly saves a draft or
        # submits it for analysis. Extraction never overwrites an account draft.
        return ExtractionResponse(vacancy=vacancy)
