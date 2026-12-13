from fastapi import APIRouter, HTTPException, status

from app.auth.deps import DB, CurrentUser
from app.services import jobs
from app.services.queues import get_queue_client

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/jobs")
def job_summary(db: DB, user: CurrentUser) -> dict[str, object]:
    """Background job health for family admins: counts, oldest waiting job, dead letters."""
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only.")
    return jobs.summary(db, get_queue_client())
