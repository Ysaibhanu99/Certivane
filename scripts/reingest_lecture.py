"""Re-ingest the big lecture chunk (it has no OKF DB row) as a clean txt corpus file."""
import json, os, sys, urllib.request, urllib.error

BASE = "http://localhost:8000"
SRC = r"D:\VaultMind\data\orgs\738c6c87-f9b4-46a7-a212-57f2190b1e0d\okf\concepts\python_programming_notes___2026_pdf_chunk_1.md"

def http(method, path, token=None, raw=None, ct=None):
    headers = {"Content-Type": ct} if ct else {}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=raw, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def multipart(fields, filefield, filename, mtype, content):
    boundary = b"----IngestBoundary7d99f"
    body = b""
    for k, v in fields.items():
        body += b"--" + boundary + b"\r\n"
        body += ('Content-Disposition: form-data; name="%s"\r\n\r\n' % k).encode() + str(v).encode() + b"\r\n"
    body += b"--" + boundary + b"\r\n"
    body += ('Content-Disposition: form-data; name="%s"; filename="%s"\r\n' % (filefield, filename)).encode()
    body += ("Content-Type: %s\r\n\r\n" % mtype).encode() + content + b"\r\n"
    body += b"--" + boundary + b"--\r\n"
    return body, "multipart/form-data; boundary=----IngestBoundary7d99f"

text = open(SRC, encoding="utf-8").read()
if text.startswith("---"):
    parts = text.split("---", 2)
    body = parts[2].strip() if len(parts) >= 3 else text
else:
    body = text

st, b = http("POST", "/auth/login", raw=json.dumps(
    {"username": "admin", "password": "Certivane@2026", "org_slug": "mrpl"}).encode(),
    ct="application/json")
tok = json.loads(b)["access_token"]

raw, ct = multipart({"doc_type": "concept"}, "file",
                    "PYTHON PROGRAMMING NOTES - 2026.txt", "text/plain",
                    body.encode("utf-8"))
st, b = http("POST", "/ingest/upload", token=tok, raw=raw, ct=ct)
print("upload:", st, b[:300].decode(errors="replace"))

st, b = http("GET", "/ingest/okf", token=tok)
files = json.loads(b)
print("okf files:", [(f["title"][:50], f["verified"]) for f in files])
