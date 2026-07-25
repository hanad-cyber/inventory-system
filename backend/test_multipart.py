def main():
    import requests

    session = requests.Session()
    response = session.get("http://localhost:8000/api/v1/auth/csrf")
    csrf_token = response.cookies.get("csrftoken")

    login_data = {
        "email": "admin@example.com",
        "password": "StrongPass123!",
    }
    headers = {
        "X-CSRFToken": csrf_token,
        "Content-Type": "application/json",
        "Referer": "http://localhost:3000",
    }
    session.post("http://localhost:8000/api/v1/auth/login", json=login_data, headers=headers)

    user_data = {
        "email": "multipart@example.com",
        "username": "multipart",
        "first_name": "Multi",
        "last_name": "Part",
        "role": "clerk",
        "is_active": "true",
        "password": "TestPassword123",
    }

    headers["X-CSRFToken"] = session.cookies.get("csrftoken")

    files = {key: (None, value) for key, value in user_data.items()}
    response = session.post(
        "http://localhost:8000/api/v1/users/",
        files=files,
        headers={"X-CSRFToken": headers["X-CSRFToken"], "Referer": "http://localhost:3000"},
    )
    print("Create Status:", response.status_code)
    print("Create Output:", response.text)


if __name__ == "__main__":
    main()
