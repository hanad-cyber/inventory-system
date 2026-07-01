from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import User, ROLE_PERMISSIONS

MAX_PROFILE_IMAGE_BYTES = 2 * 1024 * 1024
ALLOWED_PROFILE_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def validate_profile_image_file(value):
    if not value:
        return value
    content_type = getattr(value, "content_type", "")
    if content_type not in ALLOWED_PROFILE_IMAGE_TYPES:
        raise serializers.ValidationError("Profile image must be a JPEG, PNG, or WebP file.")
    if value.size > MAX_PROFILE_IMAGE_BYTES:
        raise serializers.ValidationError("Profile image must be 2MB or smaller.")
    return value


def validate_cashier_pin_value(value):
    if value and (not value.isdigit() or len(value) < 4 or len(value) > 6):
        raise serializers.ValidationError("Cashier PIN must be 4 to 6 digits.")
    return value


class UserSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()
    profile_image = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "username",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "profile_image",
            "created_at",
            "updated_at",
            "permissions",
        )
        read_only_fields = ("id", "created_at", "updated_at", "permissions", "profile_image")

    def get_permissions(self, obj):
        return ROLE_PERMISSIONS.get(obj.role, [])

    def get_profile_image(self, obj):
        if not obj.profile_image:
            return None

        image_url = obj.profile_image.url
        request = self.context.get("request")
        if request is not None:
            return request.build_absolute_uri(image_url)
        return image_url


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    cashier_pin = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "username",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "profile_image",
            "password",
            "cashier_pin",
        )
        read_only_fields = ("id",)

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_profile_image(self, value):
        return validate_profile_image_file(value)

    def validate_cashier_pin(self, value):
        return validate_cashier_pin_value(value)

    def create(self, validated_data):
        pin = validated_data.pop("cashier_pin", "")
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        if pin:
            user.cashier_pin_hash = make_password(pin)
        user.save()
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    cashier_pin = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = (
            "email",
            "username",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "profile_image",
            "password",
            "cashier_pin",
        )

    def validate_profile_image(self, value):
        return validate_profile_image_file(value)

    def validate_cashier_pin(self, value):
        return validate_cashier_pin_value(value)

    def update(self, instance, validated_data):
        pin = validated_data.pop("cashier_pin", None)
        password = validated_data.pop("password", None)

        for field, value in validated_data.items():
            setattr(instance, field, value)

        if password:
            validate_password(password)
            instance.set_password(password)

        if pin is not None:
            instance.cashier_pin_hash = make_password(pin) if pin else None

        instance.save()
        return instance


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField()


class CashierLoginSerializer(LoginSerializer):
    pin = serializers.CharField()


class CashierPinSerializer(serializers.Serializer):
    pin = serializers.CharField()

    def validate_pin(self, value):
        user = self.context["user"]
        if not user.cashier_pin_hash or not check_password(value, user.cashier_pin_hash):
            raise serializers.ValidationError("Invalid cashier PIN")
        return value
