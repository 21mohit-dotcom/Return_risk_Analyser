"""Check that the LIVE ReturnGuard site works, end to end.

    python3 scripts/smoke_test.py --api https://returnguard-api.onrender.com \
        --dashboard https://returnguard.vercel.app [--commit <sha>]

Run by .github/workflows/deploy.yml after every deploy, and handy by hand too.
Standard library only, so it runs anywhere with Python 3.10+.

Steps:
1. Wait for the API to answer (a sleeping free server takes about a minute) and,
   with --commit, until it runs that commit (a Render build takes a few minutes).
2. Readiness: database and Redis reachable, and a trained model loaded.
3. Log in as the public demo analyst and read the review queue.
4. Open the dashboard's start page and one deep link (/queue).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEMO_EMAIL = "analyst@returnguard.dev"
DEMO_PASSWORD = "analyst-demo-pass"  # noqa: S105 - public demo login, shown on the login page


class SmokeError(Exception):
    pass


def call(
    url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=90) as response:  # noqa: S310
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def get_json(url: str, token: str | None = None) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    status, body = call(url, headers=headers)
    if status != 200:
        raise SmokeError(f"GET {url} -> HTTP {status}: {body[:200]!r}")
    return json.loads(body)


def wait_for_api(api: str, commit: str | None, timeout_s: int) -> None:
    deadline = time.monotonic() + timeout_s
    last = "no answer yet"
    while time.monotonic() < deadline:
        try:
            status, body = call(f"{api}/api/v1/health")
            if status == 200:
                running = json.loads(body).get("commit")
                if not commit or running is None or running.startswith(commit[:7]):
                    print(f"ok   API is up (commit {running or 'unknown'})")
                    return
                last = f"still running the old commit {running[:7]}"
            else:
                last = f"HTTP {status}"
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            last = str(exc)
        print(f"...  waiting for the API: {last}")
        time.sleep(20)
    raise SmokeError(f"API not ready after {timeout_s}s: {last}")


def check_api(api: str) -> None:
    ready = get_json(f"{api}/api/v1/health/ready")
    if ready["status"] != "ok":
        raise SmokeError(f"readiness failed: {ready}")
    print(f"ok   database {ready['database']}, redis {ready['redis']}")
    if ready["scorer"] != "model":
        # Still usable (rule fallback), but the live demo should show the real model.
        print("WARN no trained model loaded: run the 'Bootstrap live demo' workflow")
    else:
        print(f"ok   model {ready['model_version']}")

    form = urllib.parse.urlencode({"username": DEMO_EMAIL, "password": DEMO_PASSWORD}).encode()
    status, body = call(
        f"{api}/api/v1/auth/login",
        data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if status != 200:
        raise SmokeError(f"demo login failed: HTTP {status} {body[:200]!r}")
    token = json.loads(body)["access_token"]
    print("ok   demo analyst can log in")

    returns = get_json(f"{api}/api/v1/returns?limit=1", token)
    items = returns.get("items", returns) if isinstance(returns, dict) else returns
    if not items:
        raise SmokeError("the review queue is empty: run the 'Bootstrap live demo' workflow")
    print("ok   returns are loaded")


def check_dashboard(dashboard: str) -> None:
    for path in ("/", "/queue"):
        status, body = call(f"{dashboard}{path}")
        if status != 200 or b'id="root"' not in body:
            raise SmokeError(f"dashboard {path} -> HTTP {status}")
    print("ok   dashboard pages load")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", required=True, help="e.g. https://returnguard-api.onrender.com")
    parser.add_argument("--dashboard", default="", help="e.g. https://returnguard.vercel.app")
    parser.add_argument("--commit", default="", help="wait until the API runs this commit")
    parser.add_argument("--timeout", type=int, default=20 * 60, help="seconds to wait for the API")
    args = parser.parse_args()
    api = args.api.rstrip("/")
    try:
        wait_for_api(api, args.commit or None, args.timeout)
        check_api(api)
        if args.dashboard:
            check_dashboard(args.dashboard.rstrip("/"))
    except SmokeError as exc:
        print(f"FAIL {exc}")
        return 1
    print("Live site works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
