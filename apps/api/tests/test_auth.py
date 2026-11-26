"""Exhaustive tests for master PIN authentication and edge cases."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.auth import AuthService
from jobhunt_api.modules.collection.storage.database import (
    get_connection,
    init_database,
)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Provide an initialized SQLite database path for auth tests."""
    db_file = tmp_path / "test_auth.db"
    init_database(db_file)
    return db_file


@pytest.fixture
def auth_service(db_path: Path) -> AuthService:
    """Provide an isolated AuthService with an initialized database."""
    return AuthService(db_path=db_path)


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


def test_pin_reset_when_unconfigured_returns_400(client: TestClient) -> None:
    """Resetting PIN before initial setup fails cleanly with 400."""
    response = client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "1234", "new_pin": "5678"},
    )
    assert response.status_code == 400
    assert "not configured yet" in response.json()["detail"]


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

    ok_res = client.post("/api/auth/pin-verify", json={"pin": "7788"})
    assert ok_res.status_code == 200
    assert ok_res.json() == {"valid": True}

    wrong_res = client.post("/api/auth/pin-verify", json={"pin": "7789"})
    assert wrong_res.status_code == 200
    assert wrong_res.json() == {"valid": False}


def test_pin_leading_zeros_and_whitespace_stripping(client: TestClient) -> None:
    """Leading zeros are kept and outer whitespace trims cleanly on valid PINs."""
    assert client.post("/api/auth/pin-setup", json={"pin": " 0007 "}).status_code == 201
    assert client.post("/api/auth/pin-verify", json={"pin": "0007"}).json() == {
        "valid": True
    }
    assert client.post("/api/auth/pin-verify", json={"pin": " 0007 "}).json() == {
        "valid": True
    }
    assert client.post("/api/auth/pin-verify", json={"pin": "0000"}).json() == {
        "valid": False
    }

    # Reset to all-zeros PIN
    reset_zero = client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "0007", "new_pin": "0000"},
    )
    assert reset_zero.status_code == 200
    assert client.post("/api/auth/pin-verify", json={"pin": "0000"}).json() == {
        "valid": True
    }


def test_pin_validation_edge_cases(client: TestClient) -> None:
    """Payloads violating 4-numeric-digit constraints return 422 on all routes."""
    invalid_pins = [
        "123",  # Too short (3 digits)
        "12345",  # Too long (5 digits)
        "abcd",  # Letters
        "12a4",  # Alphanumeric
        "",  # Empty
        "    ",  # Only spaces
        " 123 ",  # Short after whitespace strip
        "12 4",  # Internal whitespace
        "12.4",  # Punctuation
        "-123",  # Negative sign
    ]
    for pin in invalid_pins:
        assert client.post("/api/auth/pin-setup", json={"pin": pin}).status_code == 422
        assert client.post("/api/auth/pin-verify", json={"pin": pin}).status_code == 422
        assert (
            client.post(
                "/api/auth/pin-reset",
                json={"current_pin": pin, "new_pin": "1234"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/auth/pin-reset",
                json={"current_pin": "1234", "new_pin": pin},
            ).status_code
            == 422
        )


def test_pin_reset_same_pin_rejected(client: TestClient) -> None:
    """Resetting PIN to the exact same PIN returns 400 and preserves existing hash."""
    client.post("/api/auth/pin-setup", json={"pin": "2468"})

    same_reset = client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "2468", "new_pin": "2468"},
    )
    assert same_reset.status_code == 400
    assert "must be different" in same_reset.json()["detail"]

    verify = client.post("/api/auth/pin-verify", json={"pin": "2468"})
    assert verify.status_code == 200
    assert verify.json() == {"valid": True}


def test_pin_reset_success_and_failures(client: TestClient) -> None:
    """Resetting PIN requires valid current_pin and cycles validity cleanly."""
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
    assert client.post("/api/auth/pin-verify", json={"pin": "1122"}).json() == {
        "valid": False
    }
    assert client.post("/api/auth/pin-verify", json={"pin": "3344"}).json() == {
        "valid": True
    }

    # Second reset works (even cycling back to an earlier PIN)
    second_reset = client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "3344", "new_pin": "1122"},
    )
    assert second_reset.status_code == 200
    assert client.post("/api/auth/pin-verify", json={"pin": "1122"}).json() == {
        "valid": True
    }


def test_pin_hashing_salting_and_sqlite_persistence(
    client: TestClient,
    db_path: Path,
) -> None:
    """Stored hashes use salted PBKDF2 digests and persist across restarts."""
    client.post("/api/auth/pin-setup", json={"pin": "5901"})

    with get_connection(db_path) as conn:
        row_before = conn.execute(
            "SELECT pin_hash, pin_salt FROM app_security WHERE id = 1"
        ).fetchone()
    assert row_before is not None
    hash_before = str(row_before["pin_hash"])
    salt_before = str(row_before["pin_salt"])
    assert "5901" not in hash_before
    assert "5901" not in salt_before
    assert len(hash_before) == 64
    assert len(salt_before) == 32

    # Fresh AuthService instance (simulating app restart) still verifies persisted PIN
    restarted_service = AuthService(db_path=db_path)
    assert restarted_service.is_pin_configured() is True
    assert restarted_service.verify_pin("5901") is True
    assert restarted_service.verify_pin("5902") is False

    # Resetting rotates salt and hash
    client.post(
        "/api/auth/pin-reset",
        json={"current_pin": "5901", "new_pin": "9015"},
    )
    with get_connection(db_path) as conn:
        row_after = conn.execute(
            "SELECT pin_hash, pin_salt FROM app_security WHERE id = 1"
        ).fetchone()
    assert row_after is not None
    assert row_after["pin_salt"] != salt_before
    assert row_after["pin_hash"] != hash_before
    assert "9015" not in str(row_after["pin_hash"])
    assert restarted_service.verify_pin("9015") is True
