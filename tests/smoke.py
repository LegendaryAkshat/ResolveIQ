"""Check the running image over HTTP on an isolated CI runner."""

import json
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def smoke():
    for attempt in range(60):
        try:
            with urlopen(BASE + "/api/health", timeout=3) as health:
                assert json.load(health) == {"status": "ok"}
            break
        except URLError:
            if attempt == 59:
                raise
            sleep(1)
    with urlopen(BASE + "/", timeout=5) as home:
        assert b"ResolveIQ" in home.read()
    try:
        with urlopen(BASE + "/api/workspace", timeout=5):
            raise AssertionError("Guest could access the workspace")
    except HTTPError as error:
        assert error.code == 401
        error.close()
    request = Request(
        BASE + "/api/auth/login",
        data=b'{"username":"tester","password":"ci-only"}',
        headers={"X-ResolveIQ": "workspace", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=5) as result:
        assert json.load(result) == {"username": "tester", "role": "viewer"}
        cookie = result.headers["Set-Cookie"]
        assert "Secure" in cookie and "HttpOnly" in cookie
    # The local CI runner talks directly to the internal HTTP container port.
    headers = {"Cookie": cookie.split(";", 1)[0]}
    with urlopen(Request(BASE + "/api/workspace", headers=headers), timeout=10) as workspace:
        data = json.load(workspace)
        assert len(data["cases"]) == 7 and not data["manager_enabled"]
    print("Image serves the web build and authenticated PostgreSQL workspace.")


if __name__ == "__main__":
    smoke()
