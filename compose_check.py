"""Smoke check against the local Compose stack. Run only on disposable data."""
import http.client
import json
import subprocess
import time
from policy import DEMO, STEP


def call(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", 8080, timeout=3)
    try:
        c.request(method, path, json.dumps(body) if body is not None else None,
                  {"Content-Type": "application/json"} if body is not None else {})
        response = c.getresponse()
        return response.status, response.read()
    finally:
        c.close()


def ready():
    for _ in range(30):
        try:
            if call("GET", "/api/health")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Stack not ready")


if __name__ == "__main__":
    ready()
    assert call("GET", "/")[0] == 200
    result, row = call("POST", "/api/records", DEMO)
    assert result == 201, row
    rid = json.loads(row)["id"]
    assert call("POST", f"/api/records/{rid}/action", STEP)[0] == 200
    subprocess.run(["docker", "compose", "restart", "api"], check=True)
    ready()
    code, history = call("GET", f"/api/records/{rid}/history")
    assert code == 200 and len(json.loads(history)) == 2
    print("Browser gateway, API policy, and SQLite revisions survived the API restart.")
