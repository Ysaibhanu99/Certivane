"""Fetch error_message for failed audit tasks."""
import json, os, sys, urllib.request, urllib.error

BASE = "http://localhost:8000"
RES = os.path.join(os.path.dirname(__file__), "audit_results_part1.json")

def http(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

st, b = http("POST", "/auth/login", body={"username": "admin", "password": "Certivane@2026", "org_slug": "mrpl"})
tok = json.loads(b)["access_token"]

results = json.load(open(RES))
for tid, r in sorted(results.items()):
    if r.get("status") != "failed":
        continue
    st, b = http("GET", "/tasks/" + str(r["task_id"]), token=tok)
    if st == 200:
        t = json.loads(b)
        r["error_message"] = t.get("error_message")
        r["agent_plan"] = str(t.get("agent_plan"))[:500]
        print(tid, "=>", t.get("error_message"))
    else:
        print(tid, "GET failed", st)
with open(RES, "w") as f:
    json.dump(results, f, indent=1, ensure_ascii=False)
