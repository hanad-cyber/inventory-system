import requests

session = requests.Session()
response = session.get("http://localhost:8000/api/v1/auth/csrf")
csrf_token = response.cookies.get("csrftoken")

login_data = {
    "email": "admin@example.com",
    "password": "StrongPass123!"
}
headers = {
    "X-CSRFToken": csrf_token,
    "Content-Type": "application/json",
    "Referer": "http://localhost:3000"
}
response = session.post("http://localhost:8000/api/v1/auth/login", json=login_data, headers=headers)
print("Login Status:", response.status_code)
print("Login Output:", response.text)

# Now create user
user_data = {
    "email": "newuser@example.com",
    "username": "newuser",
    "first_name": "New",
    "last_name": "User",
    "role": "clerk",
    "is_active": "true",
    "password": "TestPassword123"
}

headers["X-CSRFToken"] = session.cookies.get("csrftoken")

# test with multipart/form-data
response = session.post(
    "http://localhost:8000/api/v1/users/",
    data=user_data,
    headers={"X-CSRFToken": headers["X-CSRFToken"], "Referer": "http://localhost:3000"}
)
print("Create Status:", response.status_code)
print("Create Output:", response.text)
