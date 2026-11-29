"""Standalone launcher for JobHunt API backend."""

import os
import sys
from pathlib import Path

# Add src directory to path if running from source
src_dir = Path(__file__).resolve().parent / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

import uvicorn
from jobhunt_api.api.app import create_app

def main():
    app = create_app()
    port = int(os.environ.get("JOBHUNT_PORT", "8000"))
    host = os.environ.get("JOBHUNT_HOST", "127.0.0.1")
    uvicorn.run(app, host=host, port=port, log_level="info")

if __name__ == "__main__":
    main()