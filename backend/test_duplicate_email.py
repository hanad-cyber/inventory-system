def main():
    import os

    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

    from accounts.models import User
    from accounts.serializers import UserCreateSerializer

    User.objects.get_or_create(email="unique@example.com", username="unique")

    serializer = UserCreateSerializer(
        data={
            "email": "Unique@example.com",
            "username": "unique2",
            "password": "StrongPassword123!",
        }
    )

    try:
        if serializer.is_valid(raise_exception=True):
            print("Serializer is valid!")
            serializer.save()
            print("Saved successfully!")
    except Exception as exc:
        print("Error:", type(exc), exc)


if __name__ == "__main__":
    main()
