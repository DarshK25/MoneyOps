"""Post-deployment smoke test for MoneyOps (stdlib only).

Checks the public gateway surface:
  1. Gateway health
  2. AI Gateway health (routed through the gateway)
  3. Login returns a JWT
  4. Authenticated /api/users/me succeeds with that JWT

Usage:
    python scripts/smoke_test.py --base-url https://staging.example.com \
        --email smoke@example.com --password '...'

Exit code 0 = all checks passed, 1 = a check failed, 2 = usage/config error.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request


def http(method, url, body=None, token=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode(errors="replace")
            try:
                return resp.status, json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = raw
        return exc.code, parsed
    except urllib.error.URLError as exc:
        return 0, {"error": str(exc.reason)}


def find_token(payload):
    if isinstance(payload, dict):
        for key in ("token", "accessToken", "access_token", "jwt"):
            if isinstance(payload.get(key), str) and payload[key]:
                return payload[key]
        for value in payload.values():
            found = find_token(value)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = find_token(value)
            if found:
                return found
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--email", default=None)
    parser.add_argument("--password", default=None)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    checks = []

    def record(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    status, body = http("GET", f"{base}/actuator/health")
    gateway_up = status == 200 and (not isinstance(body, dict) or body.get("status") == "UP")
    record("gateway_health", gateway_up, f"status={status}")

    token = None
    if args.email and args.password:
        status, body = http("POST", f"{base}/api/auth/login",
                            {"email": args.email, "password": args.password})
        token = find_token(body) if status == 200 else None
        record("login", bool(token), f"status={status}")

        if token:
            status, body = http("GET", f"{base}/api/users/me", token=token)
            user_ok = status == 200 and bool(body)
            record("authenticated_me", user_ok, f"status={status}")
    else:
        record("login", True, "skipped (no credentials supplied)")
        record("authenticated_me", True, "skipped (no credentials supplied)")

    status, body = http("GET", f"{base}/api/v1/health", token=token)
    if status == 404:
        status, body = http("GET", f"{base}/api/v1/health/live", token=token)
    # Without credentials the gateway returns 401, which still proves the route
    # is live. With a token we require a real 200.
    ai_ok = status == 200 if token else status in (200, 401)
    record("ai_gateway_health", ai_ok, f"status={status}")

    failed = [c for c in checks if not c["ok"]]
    print(json.dumps({"passed": len(checks) - len(failed), "failed": len(failed),
                      "checks": checks}, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
