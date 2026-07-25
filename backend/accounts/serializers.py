from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from .models import ROLE_PERMISSIONS, User, UserRole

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


def _validate_pin_value(value, label):
    if value and (not value.isdigit() or len(value) < 4 or len(value) > 6):
        raise serializers.ValidationError(f"{label} must be 4 to 6 digits.")
    return value


def validate_cashier_pin_value(value):
    return _validate_pin_value(value, "Cashier PIN")


def validate_approval_pin_value(value):
    return _validate_pin_value(value, "Manager approval PIN")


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
    approval_pin = serializers.CharField(write_only=True, required=False, allow_blank=True)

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
            "approval_pin",
        )
        read_only_fields = ("id",)

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_profile_image(self, value):
        return validate_profile_image_file(value)

    def validate_cashier_pin(self, value):
        return validate_cashier_pin_value(value)

    def validate_approval_pin(self, value):
        return validate_approval_pin_value(value)

    def validate(self, attrs):
        role = attrs.get("role", UserRole.CLERK)
        cashier_pin = attrs.get("cashier_pin", "")
        approval_pin = attrs.get("approval_pin", "")
        errors = {}

        if role == UserRole.CASHIER:
            if not cashier_pin:
                errors["cashier_pin"] = "Cashier accounts require a cashier PIN."
            if approval_pin:
                errors["approval_pin"] = "Only manager accounts can have an approval PIN."
        elif cashier_pin:
            errors["cashier_pin"] = "Only cashier accounts can have a cashier PIN."

        if role == UserRole.MANAGER:
            if not approval_pin:
                errors["approval_pin"] = "Manager accounts require an approval PIN."
        elif approval_pin:
            errors["approval_pin"] = "Only manager accounts can have an approval PIN."

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data):
        pin = validated_data.pop("cashier_pin", "")
        approval_pin = validated_data.pop("approval_pin", "")
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        if pin:
            user.cashier_pin_hash = make_password(pin)
        if approval_pin:
            user.approval_pin_hash = make_password(approval_pin)
        user.save()
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    cashier_pin = serializers.CharField(write_only=True, required=False, allow_blank=True)
    approval_pin = serializers.CharField(write_only=True, required=False, allow_blank=True)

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
            "approval_pin",
        )

    def validate_profile_image(self, value):
        return validate_profile_image_file(value)

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_cashier_pin(self, value):
        return validate_cashier_pin_value(value)

    def validate_approval_pin(self, value):
        return validate_approval_pin_value(value)

    def validate(self, attrs):
        instance = self.instance
        role = attrs.get("role", instance.role)
        cashier_pin_provided = "cashier_pin" in attrs
        approval_pin_provided = "approval_pin" in attrs
        cashier_pin = attrs.get("cashier_pin", "")
        approval_pin = attrs.get("approval_pin", "")
        errors = {}

        if role == UserRole.CASHIER:
            effective_cashier_pin = cashier_pin if cashier_pin_provided else instance.cashier_pin_hash
            if not effective_cashier_pin:
                errors["cashier_pin"] = "Cashier accounts require a cashier PIN."
            if approval_pin:
                errors["approval_pin"] = "Only manager accounts can have an approval PIN."
        elif cashier_pin:
            errors["cashier_pin"] = "Only cashier accounts can have a cashier PIN."

        if role == UserRole.MANAGER:
            # Existing legacy managers are allowed to be edited without a PIN,
            # but every new manager or role transition must configure one.
            effective_approval_pin = approval_pin if approval_pin_provided else instance.approval_pin_hash
            if instance.role != UserRole.MANAGER and not effective_approval_pin:
                errors["approval_pin"] = "Manager accounts require an approval PIN."
        elif approval_pin:
            errors["approval_pin"] = "Only manager accounts can have an approval PIN."

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def update(self, instance, validated_data):
        pin = validated_data.pop("cashier_pin", None)
        approval_pin = validated_data.pop("approval_pin", None)
        password = validated_data.pop("password", None)
        target_role = validated_data.get("role", instance.role)

        with transaction.atomic():
            for field, value in validated_data.items():
                setattr(instance, field, value)

            if password:
                validate_password(password, user=instance)
                instance.set_password(password)

            if target_role == UserRole.CASHIER:
                if pin:
                    instance.cashier_pin_hash = make_password(pin)
                instance.approval_pin_hash = None
            elif target_role == UserRole.MANAGER:
                instance.cashier_pin_hash = None
                if approval_pin:
                    instance.approval_pin_hash = make_password(approval_pin)
            else:
                instance.cashier_pin_hash = None
                instance.approval_pin_hash = None

            instance.save()
        return instance


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField()


class CashierLoginSerializer(LoginSerializer):
    pin = serializers.CharField()

    def validate_pin(self, value):
        return validate_cashier_pin_value(value)


class CashierPinSerializer(serializers.Serializer):
    pin = serializers.CharField()

    def validate_pin(self, value):
        value = validate_cashier_pin_value(value)
        user = self.context["user"]
        if not user.cashier_pin_hash or not check_password(value, user.cashier_pin_hash):
            raise serializers.ValidationError("Invalid cashier PIN")
        return value


class SelfSecurityUpdateSerializer(serializers.Serializer):
    """Rotate the authenticated user's own security credentials only."""

    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)
    approval_pin = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    def validate_new_password(self, value):
        user = self.context["user"]
        validate_password(value, user=user)
        return value

    def validate_approval_pin(self, value):
        return validate_approval_pin_value(value)

    def validate(self, attrs):
        user = self.context["user"]
        new_password = attrs.get("new_password")
        approval_pin = attrs.get("approval_pin")

        if not new_password and not approval_pin:
            raise serializers.ValidationError("Provide a new password or manager approval PIN.")

        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError({"current_password": "Current password is incorrect."})

        if approval_pin is not None and user.role != UserRole.MANAGER:
            raise serializers.ValidationError({"approval_pin": "Only manager accounts can set an approval PIN."})

        return attrs

    def save(self, **kwargs):
        user = self.context["user"]
        new_password = self.validated_data.get("new_password")
        approval_pin = self.validated_data.get("approval_pin")

        if new_password:
            user.set_password(new_password)
        if approval_pin:
            user.approval_pin_hash = make_password(approval_pin)

        user.save()
        return user
