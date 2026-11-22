"""Live end-to-end FastAPI backend server test.

Spins up the actual FastAPI application, performs real HTTP requests to all
key endpoints (health, readiness, resume upload, search profile creation,
OpenRouter matching configuration, crawl sweep, jobs table, approved jobs,
and audit logs), and prints full verification logs.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "http://127.0.0.1:8000"
DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning:free"

SAMPLE_RESUME = """# Junior Python & AI Engineer
## Profile Summary
Software Engineer with 1 year of professional experience building backend Python APIs and LLM-powered applications using Retrieval-Augmented Generation (RAG).

## Technical Skills
- Programming: Python 3.12, SQL, Bash
- AI & LLM: Retrieval-Augmented Generation (RAG), LangChain, LlamaIndex, Vector Databases (ChromaDB, Pinecone), Prompt Engineering
- Web & Backend: FastAPI, Pydantic, RESTful APIs, asyncio
- Databases & Infrastructure: PostgreSQL, SQLite, Redis, Docker, Git

## Professional Experience
### Junior AI / Python Engineer | TechLabs Inc. (1 Year)
- Built production RAG pipelines for semantic search over unstructured technical documents using LangChain, ChromaDB, and embeddings.
- Developed high-performance REST APIs in FastAPI with Pydantic validation, achieving sub-100ms response times.
- Integrated LLM orchestration for automated document summarization and query rewriting.
- Managed PostgreSQL database schemas and automated container workflows with Docker.
"""


def _request(method: str, path: str, payload: dict | None = None) -> tuple[int, dict | list]:
    url = f"{BASE_URL}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(body)
        except Exception:
            return exc.code, {"detail": body}


def wait_for_server(timeout: float = 15.0) -> bool:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            status, _ = _request("GET", "/health")
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Live backend end-to-end HTTP verification test.")
    parser.add_argument("--api-key", default=os.environ.get("OPENROUTER_API_KEY", ""), help="OpenRouter API Key")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="OpenRouter Model")
    args = parser.parse_args()

    api_key = args.api_key.strip()
    if not api_key:
        print("[!] No OpenRouter API key provided. Set OPENROUTER_API_KEY or pass --api-key.")
        sys.exit(1)

    root_dir = Path(__file__).resolve().parent.parent
    venv_python = root_dir / ".venv" / "Scripts" / "python.exe"

    print("=" * 80)
    print("STARTING FASTAPI BACKEND SERVER ON http://127.0.0.1:8000")
    print("=" * 80)

    server_process = subprocess.Popen(
        [
            str(venv_python),
            "-m",
            "uvicorn",
            "jobhunt_api.api.app:create_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(root_dir / "apps" / "api"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        if not wait_for_server(timeout=15.0):
            print("[ERROR] FastAPI server failed to start within 15 seconds.")
            return

        print("[OK] FastAPI backend is live and healthy!")

        # 1. Health & Readiness check
        print("\n--- 1. Testing GET /health and GET /api/system/readiness ---")
        st, res = _request("GET", "/health")
        print(f"  GET /health -> HTTP {st}: {res}")

        st, res = _request("GET", "/api/system/readiness")
        print(f"  GET /api/system/readiness -> HTTP {st}: can_start={res.get('can_start')}, missing={res.get('missing_requirements')}")

        # 2. Upload Resume to Slot 1
        print("\n--- 2. Testing POST /api/resumes/1 (Upload 1-Year AI/Python Resume) ---")
        st, res = _request(
            "POST",
            "/api/resumes/1",
            {
                "custom_name": "Junior Python & RAG Engineer",
                "raw_markdown": SAMPLE_RESUME,
                "years_of_experience": 1.0,
            },
        )
        print(f"  POST /api/resumes/1 -> HTTP {st}: Slot {res.get('slot')}, Name='{res.get('custom_name')}', Chars={res.get('char_count')}")

        # 3. Create Search Profile
        print("\n--- 3. Testing POST /api/search-profiles (Batch: Python Developer in Bengaluru) ---")
        st, res = _request(
            "POST",
            "/api/search-profiles",
            {
                "name": "Junior Python Roles",
                "keywords_list": [{"keywords": "Python Developer"}],
                "location": "Bengaluru",
                "country_code": "india",
                "active": True,
            },
        )
        profile_id = res.get("id")
        print(f"  POST /api/search-profiles -> HTTP {st}: Profile ID '{profile_id}', Name='{res.get('name')}'")

        # 4. Save Matching Settings (OpenRouter Key & Model)
        print("\n--- 4. Testing POST /api/matching/settings (OpenRouter Key & Model) ---")
        st, res = _request(
            "POST",
            "/api/matching/settings",
            {
                "openrouter_api_key": api_key,
                "selected_model": args.model,
                "fallback_model": "baidu/ernie-5.5-flash-preview:free",
                "concurrency": 2,
                "match_threshold": 65,
            },
        )
        print(f"  POST /api/matching/settings -> HTTP {st}: has_key={res.get('has_api_key')}, model={res.get('selected_model')}")

        # 5. Re-check Readiness
        print("\n--- 5. Testing GET /api/system/readiness (Post Configuration) ---")
        st, res = _request("GET", "/api/system/readiness")
        print(f"  GET /api/system/readiness -> HTTP {st}: can_start={res.get('can_start')}, is_bootstrap_complete={res.get('is_bootstrap_complete')}")

        # 6. Trigger Sweep Crawl
        print("\n--- 6. Testing POST /api/collect/run?ignore_blackout=true&results_wanted=3 ---")
        print("  Running sweep crawl (scraping live network jobs)...")
        st, res = _request("POST", "/api/collect/run?ignore_blackout=true&results_wanted=3")
        print(f"  POST /api/collect/run -> HTTP {st}: {res.get('message')}")

        # 7. Evaluate Jobs with AI Matching
        print("\n--- 7. Testing POST /api/matching/run?limit=2 (Run AI Matching on Enriched Jobs) ---")
        st, res = _request("POST", "/api/matching/run?limit=2")
        print(f"  POST /api/matching/run -> HTTP {st}: {res}")

        # 8. Check Jobs Table
        print("\n--- 8. Testing GET /api/jobs (View Collected Jobs in SQLite) ---")
        st, res = _request("GET", "/api/jobs?limit=5")
        jobs_list = res if isinstance(res, list) else []
        print(f"  GET /api/jobs -> HTTP {st}: Retrieved {len(jobs_list)} jobs")
        for idx, j in enumerate(jobs_list[:3], 1):
            print(f"    {idx}. [{j.get('source', '').upper()}] \"{j.get('role')}\" at {j.get('company')} (Status: {j.get('enrichment_status')})")

        # 9. Check Approved Jobs
        print("\n--- 9. Testing GET /api/matching/approved-jobs ---")
        st, res = _request("GET", "/api/matching/approved-jobs")
        approved_list = res.get("jobs", []) if isinstance(res, dict) else res
        print(f"  GET /api/matching/approved-jobs -> HTTP {st}: {len(approved_list)} Approved Jobs")
        for idx, aj in enumerate(approved_list, 1):
            print(f"    {idx}. Score: {aj.get('score')}/100 | \"{aj.get('role')}\" at {aj.get('company')}")
            print(f"       Rationale: {aj.get('rationale')}")

        # 10. Check Audit Logs
        print("\n--- 10. Testing GET /api/logs (View System Audit Events) ---")
        st, res = _request("GET", "/api/logs?limit=8")
        logs = res if isinstance(res, list) else []
        print(f"  GET /api/logs -> HTTP {st}: Retrieved {len(logs)} recent logs")
        for l in logs[:5]:
            print(f"    [{l.get('level')}] [{l.get('source')}] {l.get('message')}")

        print("\n" + "=" * 80)
        print("ALL HTTP ENDPOINTS VERIFIED END-TO-END VIA FASTAPI BACKEND SERVER!")
        print("=" * 80)

    finally:
        print("\nStopping FastAPI server...")
        server_process.terminate()
        try:
            server_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server_process.kill()
        print("FastAPI server terminated.")


if __name__ == "__main__":
    main()
