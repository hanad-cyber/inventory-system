def main():
    import os

    import django
    from rest_framework import serializers

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

    class TestSerializer(serializers.Serializer):
        password = serializers.CharField()

        def validate_password(self, value):
            from django.contrib.auth.password_validation import validate_password

            validate_password(value)
            return value

    serializer = TestSerializer(data={"password": "123"})
    try:
        serializer.is_valid(raise_exception=True)
        print("Valid!")
    except Exception as exc:
        print("Exception type:", type(exc))
        print("Exception dict:", getattr(exc, "detail", str(exc)))


if __name__ == "__main__":
    main()
