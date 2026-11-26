"""API endpoints for master PIN authentication and lifecycle."""

from http import HTTPStatus
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request

from ...modules.auth.contracts import (
    PinResetRequest,
    PinSetupRequest,
    PinStatusResponse,
    PinVerifyRequest,
    PinVerifyResponse,
)
from ...modules.auth.service import AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])


def get_auth_service(request: Request) -> AuthService:
    """Dependency provider for AuthService from app state."""
    return cast(AuthService, request.app.state.auth_service)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


@router.get("/pin-status", response_model=PinStatusResponse)
def get_pin_status(service: AuthServiceDep) -> PinStatusResponse:
    """Check if a master PIN has been set up."""
    return PinStatusResponse(is_configured=service.is_pin_configured())


@router.post("/pin-setup", status_code=HTTPStatus.CREATED)
def setup_pin(
    payload: PinSetupRequest,
    service: AuthServiceDep,
) -> dict[str, str]:
    """Configure initial master PIN."""
    success = service.setup_pin(payload.pin)
    if not success:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Master PIN is already configured",
        )
    return {"message": "Master PIN configured successfully"}


@router.post("/pin-verify", response_model=PinVerifyResponse)
def verify_pin(
    payload: PinVerifyRequest,
    service: AuthServiceDep,
) -> PinVerifyResponse:
    """Verify master PIN and return validation state."""
    is_valid = service.verify_pin(payload.pin)
    return PinVerifyResponse(valid=is_valid)


@router.post("/pin-reset")
def reset_pin(
    payload: PinResetRequest,
    service: AuthServiceDep,
) -> dict[str, str]:
    """Update master PIN if configured, distinct, and current PIN is valid."""
    if not service.is_pin_configured():
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="Master PIN is not configured yet",
        )
    if payload.current_pin == payload.new_pin:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="New PIN must be different from your current PIN",
        )
    success = service.reset_pin(payload.current_pin, payload.new_pin)
    if not success:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail="Current PIN is incorrect",
        )
    return {"message": "Master PIN reset successfully"}
