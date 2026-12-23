import json, urllib.request, http.cookiejar, os
B = os.environ.get("API", "http://localhost:8021")
class C:
    def __init__(s, user):
        s.o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        s('POST', '/api/auth/login', {"user": user, "password": "Demo-pass-2026"})
    def __call__(s, m, p, body=None):
        d = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(B + p, data=d, method=m, headers={"Content-Type": "application/json"} if d is not None else {})
        try:
            with s.o.open(r, timeout=900) as x: t = x.read(); return json.loads(t) if t else {}
        except urllib.error.HTTPError as e: return {"_err": e.code, "detail": e.read().decode()[:600]}
