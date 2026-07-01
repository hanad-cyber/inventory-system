import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError

class TestSerializer(serializers.Serializer):
    password = serializers.CharField()
    
    def validate_password(self, value):
        from django.contrib.auth.password_validation import validate_password
        validate_password(value)
        return value

s = TestSerializer(data={"password": "123"})
try:
    s.is_valid(raise_exception=True)
    print("Valid!")
except Exception as e:
    print("Exception type:", type(e))
    print("Exception dict:", getattr(e, "detail", str(e)))
