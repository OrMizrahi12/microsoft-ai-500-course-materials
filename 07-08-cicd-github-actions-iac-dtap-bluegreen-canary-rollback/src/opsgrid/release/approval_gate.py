"""Release approval gate for the prod environment (AI-500 D4.9).

Runs inside the workflow with the job's GITHUB_TOKEN. It opens one approval
issue for the run and waits until the repository owner comments /approve or
/reject. Nothing reaches prod traffic before that decision.
"""

from __future__ import annotations

import json
import os
import sys
import time
from urllib.request import Request, urlopen

API = f"https://api.github.com/repos/{os.environ.get('GITHUB_REPOSITORY', '')}"


def gh(method: str, path: str, body: dict | None = None) -> dict | list:
    req = Request(API + path, method=method,
                  data=json.dumps(body).encode() if body else None)
    req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    req.add_header("Accept", "application/vnd.github+json")
    with urlopen(req, timeout=30) as r:
        return json.loads(r.read() or "{}")


def main(timeout_minutes: int = 60) -> int:
    run, sha = os.environ["GITHUB_RUN_NUMBER"], os.environ["GITHUB_SHA"][:7]
    approver = os.environ["RELEASE_APPROVER"]
    issue = gh("POST", "/issues", {
        "title": f"Release approval: run {run} ({sha}) to prod",
        "body": "Comment /approve to start the prod canary, or /reject."})
    print(f"APPROVAL issue #{issue['number']} open, waiting for a reviewer")
    end = time.time() + timeout_minutes * 60
    while time.time() < end:
        comments = gh("GET", f"/issues/{issue['number']}/comments")
        for c in comments:
            words = c["body"].strip().lower()
            if c["user"]["login"] == approver and words in ("/approve", "/reject"):
                decision = "approved" if words == "/approve" else "rejected"
                gh("PATCH", f"/issues/{issue['number']}", {"state": "closed"})
                print(f"APPROVAL {decision} by the release reviewer")
                return 0 if decision == "approved" else 1
        time.sleep(10)
    gh("PATCH", f"/issues/{issue['number']}", {"state": "closed"})
    print("APPROVAL timed out: prod untouched")
    return 1


if __name__ == "__main__":
    sys.exit(main())
