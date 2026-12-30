"""Docker runs this every 30 seconds inside the server's container (deploy/compose.yml).

Docker restarts a program that crashed, but not one that is running and no longer answers. After five failed checks in a
row this asks the server to stop, and Docker then starts it again. It asks only whether the server answers: a database
that is down is not cured by restarting the server.
"""

import json
import os
import signal
import sys
import urllib.request
from pathlib import Path

COUNT = Path(os.environ.get("HEALTH_COUNT_FILE", "/dev/shm/camtrack-health"))  # in memory: a restart begins at zero
LIMIT = 5


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=8) as res:
            return json.load(res).get("status") == "ok"
    except (OSError, ValueError):
        return False


def main(url: str = "http://127.0.0.1:5000/api/health", stop=lambda: os.kill(1, signal.SIGTERM)) -> int:
    if answers(url):
        COUNT.unlink(missing_ok=True)
        return 0
    try:
        failed = int(COUNT.read_text()) + 1
    except (OSError, ValueError):
        failed = 1
    COUNT.write_text(str(failed))
    print(f"no answer, {failed} in a row")
    if failed >= LIMIT:
        COUNT.unlink(missing_ok=True)
        stop()
    return 1


if __name__ == "__main__":
    sys.exit(main())
