"""Check a running judges' version from the outside.

usage: python tools/smoke_judge.py BASE_URL [--host HOST] [--run-check]

BASE_URL is where to connect, such as http://localhost:8080 or https://name.example.org.
--host sends a different Host header, for a server reached through an address it does
not know. --run-check also runs one shipped example schema through all six checks
(about a minute) and expects ACCEPT for the true RLQ schema.

Exits 0 when every check holds, 1 otherwise. Uses only the standard library.
"""

import argparse
import http.client
import json
import re
import sys
import time
from urllib.parse import urlparse

RUNS = ("kiro-rlq-1", "kiro-rlq-2", "kiro-rlq-3", "kiro-rlq-4")
EXAMPLES = ("example-rlq", "example-pinfold", "example-gloomspire")


class Client:
    def __init__(self, base, host=None):
        url = urlparse(base)
        self.secure = url.scheme == "https"
        self.address = url.hostname
        self.port = url.port or (443 if self.secure else 80)
        self.host = host or url.netloc
        self.token = None
        self.cookie = None

    def request(self, method, path, body=None, host=None, token=True):
        kind = http.client.HTTPSConnection if self.secure else http.client.HTTPConnection
        connection = kind(self.address, self.port, timeout=120)
        headers = {"Host": host or self.host}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token and self.token:
            headers["X-Necro-Token"] = self.token
        if self.cookie:
            headers["Cookie"] = self.cookie
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        raw = response.read()
        cookie = response.getheader("Set-Cookie")
        connection.close()
        if cookie:
            self.cookie = cookie.split(";")[0]
        return response.status, raw, response


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--host")
    parser.add_argument("--run-check", action="store_true")
    args = parser.parse_args(argv)
    client = Client(args.base, args.host)
    failures = []

    def expect(condition, what):
        print(("ok    " if condition else "FAIL  ") + what, flush=True)
        if not condition:
            failures.append(what)

    status, page, response = client.request("GET", "/verify")
    expect(status == 200, "the Verification page loads")
    match = re.search(rb'name="necro-token" content="([^"]+)"', page)
    expect(bool(match), "the page carries a request token")
    client.token = match.group(1).decode() if match else None
    policy = response.getheader("Content-Security-Policy") or ""
    expect("script-src 'self'" in policy, "the page sends a content security policy")

    status, _, _ = client.request("GET", "/")
    expect(status == 200, "the overview page loads")

    status, raw, _ = client.request("GET", "/api/state")
    state = json.loads(raw) if status == 200 else {}
    expect(state.get("judge") is True, "the server says it is the judges' version")
    names = {item["name"] for item in state.get("sessions", [])}
    expect(set(EXAMPLES) <= names, "one session per invented format")
    expect(set(RUNS) <= names, "all four recorded agent runs")

    status, _, _ = client.request("GET", "/api/state", host="attacker.example")
    expect(status == 403, "an unlisted Host name is refused")

    for path, body in (("/api/sessions", {"example": "rlq"}),
                       ("/api/checks", {"source": "text", "schema": "meta:\n  id: x\n"}),
                       ("/api/final", {})):
        status, raw, _ = client.request("POST", path, body)
        expect(status == 403 and b"judges' version" in raw, f"POST {path} is refused")
    status, _, _ = client.request("POST", "/api/checks", {"source": "example", "id": "schemas/truth"}, token=False)
    expect(status == 403, "a request without the page token is refused")
    for path in ("/static/../necro/app.py", "/static/%2e%2e/README.md", "/api/checks/../../etc"):
        status, _, _ = client.request("GET", path)
        expect(status == 404, f"GET {path} is not served")

    status, raw, _ = client.request("POST", "/api/sessions/current", {"name": "kiro-rlq-4"})
    expect(status == 200 and client.cookie and "kiro-rlq-4" in client.cookie, "a recorded run can be chosen")
    status, raw, _ = client.request("GET", "/api/final")
    final = json.loads(raw) if status == 200 else {}
    report = (final.get("final") or {}).get("report") or {}
    expect(report.get("verdict") == "UNTESTABLE" and report.get("coverage_cap"),
           "run 4's recorded judgement is shown, with the coverage cap")
    status, _, _ = client.request("GET", "/api/state", token=False)
    other = Client(args.base, args.host)
    _, raw, _ = other.request("GET", "/api/state")
    expect(json.loads(raw)["session"]["name"] == "example-rlq", "another viewer's choice is unaffected")

    if args.run_check:
        client.cookie = None
        client.request("POST", "/api/sessions/current", {"name": "example-rlq"})
        status, raw, _ = client.request("POST", "/api/checks", {"source": "example", "id": "schemas/truth"})
        if status == 409:
            print("note  another check is running; waiting", flush=True)
            time.sleep(60)
            status, raw, _ = client.request("POST", "/api/checks", {"source": "example", "id": "schemas/truth"})
        expect(status == 200, "a shipped example schema can be checked")
        job = json.loads(raw) if status == 200 else {}
        number = job.get("id")
        deadline = time.time() + 600
        while number and time.time() < deadline:
            status, raw, _ = client.request("GET", f"/api/checks/{number}")
            job = json.loads(raw)
            if job.get("done"):
                break
            time.sleep(5)
        verdict = (job.get("report") or {}).get("verdict")
        expect(job.get("done") and not job.get("error"), "the check finished without an engine error")
        expect(verdict == "ACCEPT", f"the true RLQ schema is accepted (got {verdict})")

    print(f"{len(failures)} failed" if failures else "all checks held")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
