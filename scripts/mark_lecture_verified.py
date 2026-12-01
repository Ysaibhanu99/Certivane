import json, urllib.request

body = (b"----MarkBoundary7d99f\r\n"
        b"Content-Disposition: form-data; name=\"verified\"\r\n\r\n"
        b"true\r\n"
        b"----MarkBoundary7d99f\r\n"
        b"Content-Disposition: form-data; name=\"trust_level\"\r\n\r\n"
        b"high\r\n"
        b"----MarkBoundary7d99f--\r\n")

lr = json.loads(urllib.request.urlopen(urllib.request.Request(
    'http://localhost:8000/auth/login',
    data=json.dumps({'username': 'admin', 'password': 'Certivane@2026',
                     'org_slug': 'mrpl'}).encode(),
    headers={'Content-Type': 'application/json'})).read())

req = urllib.request.Request(
    'http://localhost:8000/ingest/okf/6f255cd4-3e3a-476a-894c-a1fcb9106733/verify',
    data=body, method='POST',
    headers={'Content-Type': 'multipart/form-data; boundary=----MarkBoundary7d99f',
             'Authorization': 'Bearer ' + lr['access_token']})
print(urllib.request.urlopen(req, timeout=60).read().decode())
