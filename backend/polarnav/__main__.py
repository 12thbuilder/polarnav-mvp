"""Command line: python -m polarnav <command>

  sync                     daily incremental check of all NSIDC products (what the scheduler runs)
  backfill                 same as sync but tagged 'backfill' (window starts POLARNAV_HISTORY_START, default 2021-01)
  import-local PATH...     register NSIDC files you downloaded yourself (same validation)
  status                   print product coverage and the last ingestion runs
  serve [--port 8000]      run the API (add POLARNAV_ENABLE_SCHEDULER=true for the daily job)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in ("sync", "backfill"):
        from .ingestion.sync import sync_all
        res = sync_all("backfill" if cmd == "backfill" else "manual")
        print(json.dumps(res, default=str, indent=1))
        return 0 if all(r["status"] != "failed" for r in res) else 2
    if cmd == "import-local":
        from .ingestion.sync import import_local_files
        files = [p for a in rest for p in (sorted(Path(a).glob("*")) if Path(a).is_dir() else [Path(a)])]
        print(json.dumps(import_local_files(files), default=str, indent=1))
        return 0
    if cmd == "status":
        from .services.freshness import status_report
        print(json.dumps(status_report(), default=str, indent=1))
        return 0
    if cmd == "serve":
        import uvicorn
        port = int(rest[rest.index("--port") + 1]) if "--port" in rest else 8000
        uvicorn.run("polarnav.api.app:app", host="0.0.0.0", port=port)
        return 0
    print(f"unknown command {cmd!r}\n{__doc__}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
