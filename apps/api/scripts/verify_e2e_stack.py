"""Verify the live FastAPI backend, Vite frontend, CORS, SQLite, and SSE end-to-end.

Example from repository root:
    .venv/Scripts/python.exe apps/api/scripts/verify_e2e_stack.py
    .venv/Scripts/python.exe apps/api/scripts/verify_e2e_stack.py --test-scheduler
"""

import argparse
import json
import threading
import time
import urllib.parse
from collections.abc import Sequence

import httpx

DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_UI_URL = "http://127.0.0.1:1420"


def _record(
    results: list[tuple[str, str, str]], status: str, name: str, detail: str
) -> None:
    results.append((status, name, detail))
    print(f"[{status}] {name}: {detail}")


def _check_frontend(ui_url: str, results: list[tuple[str, str, str]]) -> None:
    """Confirm the Vite frontend responds with the React SPA shell."""
    try:
        resp = httpx.get(f"{ui_url}/hunt-logs", timeout=5.0)
        ok = resp.status_code == 200 and '<div id="root">' in resp.text
        status = "PASS" if ok else "FAIL"
        detail = f"HTTP {resp.status_code} ({len(resp.text)} bytes)"
        _record(results, status, "Frontend UI", detail)
    except Exception as exc:
        _record(results, "FAIL", "Frontend UI", str(exc))


def _check_cors(api_url: str, ui_url: str, results: list[tuple[str, str, str]]) -> None:
    """Confirm CORS preflight permits requests from the desktop UI origin."""
    try:
        resp = httpx.options(
            f"{api_url}/api/hunt/sessions",
            headers={"Origin": ui_url, "Access-Control-Request-Method": "GET"},
            timeout=5.0,
        )
        allow = resp.headers.get("access-control-allow-origin", "")
        ok = resp.status_code == 200 and allow == ui_url
        detail = f"HTTP {resp.status_code}, Allow-Origin={allow!r}"
        _record(results, "PASS" if ok else "FAIL", "CORS Preflight", detail)
    except Exception as exc:
        _record(results, "FAIL", "CORS Preflight", str(exc))


def _check_core_endpoints(
    api_url: str, ui_url: str, results: list[tuple[str, str, str]]
) -> dict[str, object]:
    """Verify core backend routes and return readiness payload."""
    headers = {"Origin": ui_url}
    routes = (
        "/health",
        "/api/system/readiness",
        "/api/auth/pin-status",
        "/api/scheduler/status",
        "/api/collect/sources/status",
        "/api/resumes",
        "/api/search-profiles",
        "/api/matching/telemetry",
        "/api/hunt/storage/stats",
    )
    readiness: dict[str, object] = {}
    for route in routes:
        try:
            resp = httpx.get(f"{api_url}{route}", headers=headers, timeout=5.0)
            ok = resp.status_code == 200
            if ok and route == "/api/system/readiness":
                data = resp.json()
                if isinstance(data, dict):
                    readiness = data
            _record(
                results,
                "PASS" if ok else "FAIL",
                f"GET {route}",
                f"HTTP {resp.status_code}",
            )
        except Exception as exc:
            _record(results, "FAIL", f"GET {route}", str(exc))
    return readiness


def _check_hunt_logs_and_detail(
    api_url: str, ui_url: str, results: list[tuple[str, str, str]]
) -> None:
    """Verify hunt sessions, date-filtered activities, 422 guard, and job detail."""
    headers = {"Origin": ui_url}
    try:
        sessions_resp = httpx.get(
            f"{api_url}/api/hunt/sessions?limit=10", headers=headers, timeout=5.0
        )
        sessions = (
            sessions_resp.json().get("sessions", [])
            if sessions_resp.status_code == 200
            else []
        )
        _record(
            results,
            "PASS" if sessions_resp.status_code == 200 else "FAIL",
            "GET /api/hunt/sessions",
            f"{len(sessions)} day session(s)",
        )

        if sessions:
            date_id = str(sessions[0]["id"])
            day_resp = httpx.get(
                f"{api_url}/api/hunt/activities?limit=2000&date={date_id}",
                headers=headers,
                timeout=5.0,
            )
            day_acts = (
                day_resp.json().get("activities", [])
                if day_resp.status_code == 200
                else []
            )
            _record(
                results,
                "PASS" if day_resp.status_code == 200 else "FAIL",
                f"GET activities ({date_id})",
                f"{len(day_acts)} lines",
            )

            top_hit_id = _find_first_top_hit_id(sessions)
            if top_hit_id:
                encoded = urllib.parse.quote(top_hit_id, safe="")
                detail_resp = httpx.get(
                    f"{api_url}/api/matching/approved-jobs/{encoded}",
                    headers=headers,
                    timeout=5.0,
                )
                _record(
                    results,
                    "PASS" if detail_resp.status_code == 200 else "FAIL",
                    "Drawer View Job Detail",
                    f"HTTP {detail_resp.status_code} ({top_hit_id})",
                )

        bad_resp = httpx.get(
            f"{api_url}/api/hunt/activities?date=not-a-date",
            headers=headers,
            timeout=5.0,
        )
        _record(
            results,
            "PASS" if bad_resp.status_code == 422 else "FAIL",
            "Invalid Date Guard",
            f"HTTP {bad_resp.status_code}",
        )
    except Exception as exc:
        _record(results, "FAIL", "Hunt Logs Contract", str(exc))


def _find_first_top_hit_id(sessions: list[dict[str, object]]) -> str | None:
    for session in sessions:
        platforms = session.get("platforms")
        if not isinstance(platforms, list):
            continue
        for board in platforms:
            if not isinstance(board, dict):
                continue
            hits = board.get("top_hits")
            if isinstance(hits, list) and hits:
                first_hit = hits[0]
                if isinstance(first_hit, dict) and first_hit.get("job_id"):
                    return str(first_hit["job_id"])
    return None


def _listen_sse_for_match(
    api_url: str,
    needle: str,
    received: list[dict[str, object]],
    connected_evt: threading.Event,
    stop_evt: threading.Event,
) -> None:
    """Subscribe to /api/logs/stream and capture the first JSON event with needle."""
    with httpx.stream("GET", f"{api_url}/api/logs/stream", timeout=10.0) as stream:
        for line in stream.iter_lines():
            if line.startswith(": connected"):
                connected_evt.set()
            elif line.startswith("data:"):
                payload = json.loads(line[5:].strip())
                if isinstance(payload, dict) and needle in str(
                    payload.get("message", "")
                ):
                    received.append(payload)
                    return
            if stop_evt.is_set():
                return


def _check_sse_and_purge_roundtrip(
    api_url: str, ui_url: str, results: list[tuple[str, str, str]]
) -> None:
    """Trigger safe 20-day compaction and verify live SSE push + SQLite save."""
    received: list[dict[str, object]] = []
    connected_evt = threading.Event()
    stop_evt = threading.Event()
    thread = threading.Thread(
        target=_listen_sse_for_match,
        args=(api_url, "SQLite", received, connected_evt, stop_evt),
        daemon=True,
    )
    thread.start()
    try:
        if not connected_evt.wait(timeout=3.0):
            _record(
                results,
                "FAIL",
                "SSE /api/logs/stream",
                "Did not receive ': connected' handshake",
            )
            return
        resp = httpx.post(
            f"{api_url}/api/hunt/maintenance/purge?retention_days=20",
            headers={"Origin": ui_url},
            timeout=15.0,
        )
        thread.join(timeout=3.0)
        if resp.status_code != 200:
            _record(
                results,
                "FAIL",
                "Purge + Live SSE",
                f"Purge returned HTTP {resp.status_code}",
            )
            return
        if not received:
            _record(
                results,
                "FAIL",
                "Purge + Live SSE",
                "Purge succeeded but no SSE event arrived",
            )
            return
        acts = (
            httpx.get(f"{api_url}/api/hunt/activities?limit=5", timeout=5.0)
            .json()
            .get("activities", [])
        )
        in_db = any(a.get("message") == received[0].get("message") for a in acts)
        _record(
            results,
            "PASS" if in_db else "FAIL",
            "Purge + Live SSE + SQLite",
            str(received[0].get("message", "")),
        )
    except Exception as exc:
        _record(results, "FAIL", "Purge + Live SSE + SQLite", str(exc))
    finally:
        stop_evt.set()
        thread.join(timeout=1.0)


def _check_scheduler_cycle(
    api_url: str,
    ui_url: str,
    readiness: dict[str, object],
    results: list[tuple[str, str, str]],
) -> None:
    """Optionally test Start -> ACTIVE -> Stop cycle when readiness permits."""
    if not readiness.get("can_start"):
        missing = readiness.get("missing_requirements")
        _record(
            results,
            "SKIP",
            "Scheduler Start/Stop",
            f"Readiness unmet: {missing}",
        )
        return
    if readiness.get("scheduler_active"):
        _record(
            results,
            "SKIP",
            "Scheduler Start/Stop",
            "Scheduler already active; leaving untouched",
        )
        return
    headers = {"Origin": ui_url}
    try:
        start_resp = httpx.post(
            f"{api_url}/api/scheduler/start", headers=headers, timeout=10.0
        )
        time.sleep(0.5)
        sessions = (
            httpx.get(f"{api_url}/api/hunt/sessions?limit=3", headers=headers)
            .json()
            .get("sessions", [])
        )
        is_active = bool(sessions and sessions[0].get("status") == "ACTIVE")
        stop_resp = httpx.post(
            f"{api_url}/api/scheduler/stop", headers=headers, timeout=10.0
        )
        ok = (
            start_resp.status_code == 200 and stop_resp.status_code == 200 and is_active
        )
        detail = (
            f"start={start_resp.status_code}, active={is_active}, "
            f"stop={stop_resp.status_code}"
        )
        _record(
            results,
            "PASS" if ok else "FAIL",
            "Scheduler Start/Stop",
            detail,
        )
    except Exception as exc:
        _record(results, "FAIL", "Scheduler Start/Stop", str(exc))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI options for the live Stage 3 verification runner."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default=DEFAULT_API_URL)
    parser.add_argument("--ui-url", default=DEFAULT_UI_URL)
    parser.add_argument(
        "--test-scheduler",
        action="store_true",
        help="Also exercise Start -> ACTIVE -> Stop if system is ready.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run all live frontend-backend checks and exit non-zero on failure."""
    args = parse_args(argv)
    results: list[tuple[str, str, str]] = []
    _check_frontend(args.ui_url, results)
    _check_cors(args.api_url, args.ui_url, results)
    readiness = _check_core_endpoints(args.api_url, args.ui_url, results)
    _check_hunt_logs_and_detail(args.api_url, args.ui_url, results)
    _check_sse_and_purge_roundtrip(args.api_url, args.ui_url, results)
    if args.test_scheduler:
        _check_scheduler_cycle(args.api_url, args.ui_url, readiness, results)
    else:
        _record(
            results,
            "SKIP",
            "Scheduler Start/Stop",
            "Pass --test-scheduler to test Start -> ACTIVE -> Stop",
        )
    failures = sum(1 for status, _, _ in results if status == "FAIL")
    total = len(results)
    print(f"\nSummary: {total - failures}/{total} non-failing ({failures} failed)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
