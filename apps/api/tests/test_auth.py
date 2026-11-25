"""Exhaustive tests for master PIN authentication and edge cases."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.auth import AuthService
from jobhunt_api.modules.collection.storage.database import init_database


@pytest.fixture
def auth_service(tmp_path: Path) -> AuthService:
    """Provide an isolated AuthService with an initialized database."""
    db_file = tmp_path / "test_auth.db"
    init_database(db_file)
    return AuthService(db_path=db_file)


@pytest.fixture
def client(auth_service: AuthService) -> TestClient:
    """Provide a TestClient wired to the test AuthService."""
    app = create_app(auth_service=auth_service)
    return TestClient(app)


def test_pin_status_initially_unconfigured(client: TestClient) -> None:
    """Pin status reports is_configured=False before setup."""
    response = client.get("/api/auth/pin-status")
    assert response.status_code == 200
    assert response.json() == {"is_configured": False}


def test_pin_verify_when_unconfigured_returns_false(
    client: TestClient,
) -> None:
    """Verifying when unconfigured returns valid=False without error."""
    response = client.post("/api/auth/pin-verify", json={"pin": "1234"})
    assert response.status_code == 200
    assert response.json() == {"valid": False}


def test_pin_setup_success(client: TestClient) -> None:
    """Setting up 4-digit PIN succeeds and toggles is_configured."""
    setup_res = client.post("/api/auth/pin-setup", json={"pin": "4826"})
    assert setup_res.status_code == 201
    assert "configured" in setup_res.json()["message"]

    status_res = client.get("/api/auth/pin-status")
    assert status_res.status_code == 200
    assert status_res.json() == {"is_configured": True}


def test_pin_setup_already_configured_conflict(client: TestClient) -> None:
    """Setting up PIN a second time raises 409 conflict."""
    client.post("/api/auth/pin-setup", json={"pin": "1234"})
    duplicate = client.post("/api/auth/pin-setup", json={"pin": "5678"})
    assert duplicate.status_code == 409
    assert "already configured" in duplicate.json()["detail"]


def test_pin_verify_correct_and_incorrect(client: TestClient) -> None:
    """Verifying correct PIN returns valid=True; wrong returns valid=False."""
    client.post("/api/auth/pin-setup", json={"pin": "7788"})

    # Correct
    ok_res = client.post("/api/auth/pin-verify", json={"pin": "7788"})
    assert ok_res.status_code == 200
    assert ok_res.json() == {"valid": True}

    # Wrong
    wrong_res = client.post("/api/auth/pin-verify", json={"pin": "7789"})
    assert wrong_res.status_code == 200
    assert wrong_res.json() == {"valid": False}


def test_pin_validation_edge_cases(client: TestClient) -> None:
    """Payloads violating 4-numeric-digit constraints are rejected with 422."""
    invalid_pins = [
        "123",  # Too short (3 digits)
        "12345",  # Too long (5 digits)
        "abcd",  # Letters
        "12a4",  # Alphanumeric
        "",  # Empty
        " 123 ",  # Whitespace around
        "12.4",  # Punctuation
    ]
    for pin in invalid_pins:
        res = client.post("/api/auth/pin-setup", json={"pin": pin})
        assert res.status_code == 422, f"Expected 422 for pin: {pin}"


def test_pin_reset_success_and_failures(client: TestClient) -> None:
    """Resetting PIN requires valid current_pin and updates hash."""
    client.post("/api/auth/pin-setup", json={"pin": "1122"})

    # Failed reset: wrong current PIN
    bad_reset = client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "9999", "new_pin": "3344"},
    )
    assert bad_reset.status_code == 401
    assert "Current PIN is incorrect" in bad_reset.json()["detail"]

    # Successful reset
    good_reset = client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "1122", "new_pin": "3344"},
    )
    assert good_reset.status_code == 200
    assert "reset successfully" in good_reset.json()["message"]

    # Verify old PIN is invalid, new PIN is valid
    res_old = client.post("/api/auth/pin-verify", json={"pin": "1122"})
    assert res_old.json() == {"valid": False}
    res_new = client.post("/api/auth/pin-verify", json={"pin": "3344"})
    assert res_new.json() == {"valid": True}
