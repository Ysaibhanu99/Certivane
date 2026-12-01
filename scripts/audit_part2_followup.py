"""
Part 2 follow-ups: create org2 user directly (provisioning gap), re-run IDOR probes
with valid org2 token, re-probe /reviews paths (correct prefix), check review queue
behaviour for FAIL-verified tasks.
"""
import json
import os
import sys
import time
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BASE = "http://localhost:8000"
HERE = os.path.dirname(os.path.abspath(__file__))
ORG2 = json.load(open(os.path.join(HERE, "audit_results_part2.json")))["org2_create"]["id"]
ORG2_SLUG = "auditorg2"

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

def login(u, p, slug):
    st, b = http("POST", "/auth/login", body={"username": u, "password": p, "org_slug": slug})
    if st == 200:
        return json.loads(b)["access_token"]
    return None

# --- create org2 user directly ---
import asyncio, asyncpg, bcrypt, uuid

async def make_user():
    c = await asyncpg.connect(host="localhost", port=5432, user="vaultmind",
                              password=os.getenv("POSTGRES_PASSWORD", ""), database="certivane")
    try:
        global ORG2_SLUG
        ORG2_SLUG = await c.fetchval("SELECT slug FROM organisations WHERE id=$1", uuid.UUID(ORG2))
        exists = await c.fetchrow("SELECT count(*) AS n FROM users WHERE username='audituser2'")
        if exists["n"] == 0:
            h = bcrypt.hashpw(b"AuditUser2@2026", bcrypt.gensalt()).decode()
            await c.execute(
                "INSERT INTO users (org_id, username, email, password_hash, role, is_active) "
                "VALUES ($1,'audituser2','audituser2@example.com',$2,'operator',true)",
                uuid.UUID(ORG2), h)
            print("audituser2 created")
        else:
            print("audituser2 exists")
    finally:
        await c.close()

asyncio.get_event_loop().run_until_complete(make_user())

u2 = login("audituser2", "AuditUser2@2026", ORG2_SLUG)
# recalc slug2 same as saved
saved = json.load(open(os.path.join(HERE, "audit_results_part2.json")))

p1 = json.load(open(os.path.join(HERE, "audit_results_part1.json")))
target_task = p1["g1"]["task_id"]

out = {}
out["org2_login"] = bool(u2)
print("org2 login:", bool(u2))

if u2:
    idor = {}
    st, b = http("GET", "/tasks", token=u2)
    idor["GET /tasks (own, expect 0)"] = {"status": st, "count": len(json.loads(b)) if st == 200 else None}
    st, b = http("GET", "/tasks/%s" % target_task, token=u2)
    idor["GET mrpl task"] = {"status": st}
    st, b = http("GET", "/tasks/%s/verification" % target_task, token=u2)
    idor["GET mrpl verification"] = {"status": st}
    st, b = http("GET", "/tasks/%s/export?fmt=json" % target_task, token=u2)
    idor["GET mrpl export"] = {"status": st, "leaked": st == 200}
    st, b = http("POST", "/reviews/%s" % target_task, token=u2, body={"decision": "approved"})
    idor["POST /reviews/{mrpl task}"] = {"status": st, "body": b[:100].decode(errors="replace")}
    st, b = http("GET", "/audit", token=u2)
    idor["GET /audit"] = {"status": st, "entries": len(json.loads(b)) if st == 200 else None}
    st, b = http("GET", "/ingest/okf", token=u2)
    idor["GET /ingest/okf"] = {"status": st, "files": len(json.loads(b)) if st == 200 else None}
    st, b = http("GET", "/ingest/uploads", token=u2)
    idor["GET /ingest/uploads"] = {"status": st, "files": len(json.loads(b)) if st == 200 else None}
    out["idor2"] = idor
    for k, v in idor.items():
        flag = " <<<" if v.get("status") == 200 or v.get("leaked") else ""
        print(" ", k, v, flag)

# --- review queue behaviour on FAIL-verified tasks (as admin = org_admin) ---
admin = login("admin", "Certivane@2026", "mrpl")
st, b = http("GET", "/reviews/pending", token=admin)
pend = json.loads(b) if st == 200 else None
if pend is not None:
    ids = set(t["id"] for t in pend)
    fail_tasks = [p1[x]["task_id"] for x in ("g2", "r3", "n1") if p1[x].get("status") == "completed"]
    out["reviews_pending"] = {"count": len(pend), "fail_verified_tasks_queued": sum(1 for t in fail_tasks if t in ids)}
    print("reviews/pending count:", len(pend), "| FAIL-verified tasks queued:", out["reviews_pending"]["fail_verified_tasks_queued"])
else:
    out["reviews_pending"] = {"status": st, "body": b[:200].decode(errors="replace")}
    print("reviews/pending:", st, b[:200])

# unauth re-probe of /reviews with correct prefix
st1, _ = http("GET", "/reviews/pending")
st2, _ = http("POST", "/reviews/%s" % target_task, body={"decision": "approved"})
st3, _ = http("GET", "/reviews/history")
out["reviews_unauth"] = {"pending": st1, "post": st2, "history": st3}
print("reviews unauth statuses:", st1, st2, st3)

saved.update(out)
with open(os.path.join(HERE, "audit_results_part2.json"), "w") as f:
    json.dump(saved, f, indent=1, ensure_ascii=False, default=str)
