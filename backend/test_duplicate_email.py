import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from accounts.models import User
from accounts.serializers import UserCreateSerializer

# Create a user first
user1, _ = User.objects.get_or_create(email="unique@example.com", username="unique")

# Try to create another user with same email but different case using serializer
s = UserCreateSerializer(data={
    "email": "Unique@example.com",
    "username": "unique2",
    "password": "StrongPassword123!"
})

try:
    if s.is_valid(raise_exception=True):
        print("Serializer is valid!")
        s.save()
        print("Saved successfully!")
except Exception as e:
    print("Error:", type(e), e)
