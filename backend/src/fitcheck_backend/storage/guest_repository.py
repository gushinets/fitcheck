from sqlalchemy import select
from ..auth.errors import AuthError
from ..auth.types import Clock
from .portal_identity import require_portal_revision
from .models import Guest, GuestSessionRow, AuthSession, User


def require_identity(session, identity, clock: Clock, *, allow_claim_receipt=False):
    if identity.mode=='account':
        require_portal_revision(session, identity)
        user=session.scalar(select(User).where(User.id==identity.user_id,User.owner_id==identity.owner_id))
        row = session.scalar(select(AuthSession).where(
            AuthSession.id == identity.session_id, AuthSession.user_id == identity.user_id
        ).with_for_update().execution_options(populate_existing=True))
        if not user or not row or row.revoked_at is not None:
            raise AuthError('unauthenticated')
        if row.expires_at <= clock():
            raise AuthError('portal_expired' if identity.portal_revision is not None else 'unauthenticated')
        if user.email_verified_at is None and identity.portal_revision is None: raise AuthError('email_not_verified')
        return user
    guest=session.scalar(select(Guest).where(Guest.owner_id==identity.owner_id))
    row=session.scalar(select(GuestSessionRow).where(GuestSessionRow.id==identity.session_id,GuestSessionRow.owner_id==identity.owner_id).with_for_update())
    now = clock()
    if (not guest or not row or row.revoked_at is not None or row.expires_at<=now or guest.expires_at<=now
            or (guest.claimed_at is not None and not allow_claim_receipt)):
        raise AuthError('unauthenticated')
    return guest
