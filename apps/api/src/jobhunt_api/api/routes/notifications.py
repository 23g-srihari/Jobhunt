"""API routes for persistent user notifications and unread badge state."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ...modules.collection.storage import NOTIFICATION_RETENTION_DAYS, JobHuntRepository
from .orchestrator import get_repository

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

RepoDep = Annotated[JobHuntRepository, Depends(get_repository)]


class NotificationView(BaseModel):
    """Transport view of a persisted notification card."""

    id: str
    title: str
    message: str
    type: str
    timestamp: str
    read: bool
    action_route: str | None = None


class NotificationsListResponse(BaseModel):
    """Notification center list payload with unread badge count."""

    notifications: list[NotificationView]
    unread_count: int
    retention_days: int


@router.get(
    "",
    response_model=NotificationsListResponse,
    status_code=HTTPStatus.OK,
    summary="List notifications within the 7-day retention window",
)
def list_notifications(
    repo: RepoDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> NotificationsListResponse:
    """Purge notifications older than 7 days and return newest entries."""
    items, unread_count = repo.list_notifications(limit=limit)
    return NotificationsListResponse(
        notifications=[
            NotificationView(
                id=item.id,
                title=item.title,
                message=item.message,
                type=item.type,
                timestamp=item.timestamp,
                read=item.read,
                action_route=item.action_route,
            )
            for item in items
        ],
        unread_count=unread_count,
        retention_days=NOTIFICATION_RETENTION_DAYS,
    )


@router.post(
    "/{notification_id}/read",
    response_model=dict[str, bool],
    status_code=HTTPStatus.OK,
    summary="Mark one notification as read",
)
def mark_notification_read(
    notification_id: str,
    repo: RepoDep,
) -> dict[str, bool]:
    """Mark a single notification card as read."""
    if not repo.mark_notification_read(notification_id):
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Notification '{notification_id}' not found.",
        )
    return {"ok": True}


@router.post(
    "/read-all",
    response_model=dict[str, int],
    status_code=HTTPStatus.OK,
    summary="Mark all unread notifications as read",
)
def mark_all_notifications_read(repo: RepoDep) -> dict[str, int]:
    """Mark every unread notification as read."""
    return {"updated": repo.mark_all_notifications_read()}


@router.delete(
    "/{notification_id}",
    response_model=dict[str, bool],
    status_code=HTTPStatus.OK,
    summary="Delete a single notification",
)
def delete_notification(
    notification_id: str,
    repo: RepoDep,
) -> dict[str, bool]:
    """Delete one notification card from SQLite."""
    if not repo.delete_notification(notification_id):
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Notification '{notification_id}' not found.",
        )
    return {"ok": True}


@router.delete(
    "",
    response_model=dict[str, int],
    status_code=HTTPStatus.OK,
    summary="Clear all notifications",
)
def clear_notifications(repo: RepoDep) -> dict[str, int]:
    """Delete all stored notifications from SQLite."""
    return {"deleted": repo.clear_notifications()}
