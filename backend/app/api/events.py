from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.auth import require_auth
from app.api.deps import Session, enqueue_triage
from app.api.schemas import IngestResponse
from app.domain.models import InboundEmail
from app.services.events import publish_event
from app.services.ingest import ingest_email

router = APIRouter(prefix="/v1/events", tags=["events"])


@router.post(
    "/email",
    response_model=IngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_auth)],
)
async def post_email(email: InboundEmail, session: Session, response: Response) -> IngestResponse:
    """Ingest an inbound email. Idempotent on Message-ID: a re-post returns the existing ticket (200)."""
    res = await ingest_email(session, email, source="api")
    if res.created:
        await publish_event("ticket.created", {"ticket_id": str(res.ticket_id)})
    if res.created or res.status == "processing":
        enqueue_triage(str(res.ticket_id))
    if not res.created:
        response.status_code = status.HTTP_200_OK
    return IngestResponse(ticket_id=res.ticket_id, created=res.created, status=res.status)
