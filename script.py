"""Quick smoke-test: hit the login endpoint to verify the backend is reachable."""
import json
import os
import urllib.error
import urllib.request

API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000/api/v1")
EMAIL = os.getenv("TEST_EMAIL", "admin@example.com")
PASSWORD = os.getenv("TEST_PASSWORD", "StrongPass123!")

req = urllib.request.Request(
    f"{API_BASE}/auth/login",
    data=json.dumps({"email": EMAIL, "password": PASSWORD}).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)
try:
    with urllib.request.urlopen(req) as resp:
        print(f"✅ Login OK ({resp.status})")
except urllib.error.HTTPError as e:
    print(f"❌ Login failed ({e.code}): {e.read().decode('utf-8')}")
