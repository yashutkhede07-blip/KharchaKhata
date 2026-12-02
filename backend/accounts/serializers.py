import re
from rest_framework import serializers
from accounts.models import User, OTP, ActiveSession, DeviceSession
from common.phone import normalize_e164_indian_phone


def mask_phone(phone: str) -> str:
    if not phone or len(phone) < 4:
        return phone
    return f"******{phone[-4:]}"


def mask_ip(ip: str | None) -> str:
    if not ip:
        return ''
    parts = ip.split('.')
    if len(parts) == 4:
        return f"{parts[0]}.{parts[1]}.***.***"
    return "***.***"


def clean_phone_number(phone: str) -> str:
    """
    Validate and normalize a raw phone input to E.164 (+91XXXXXXXXXX).
    Raises serializers.ValidationError if the number is invalid.
    """
    try:
        return normalize_e164_indian_phone(phone)
    except ValueError as exc:
        raise serializers.ValidationError(str(exc)) from exc


class SendOTPSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=15)
    email = serializers.EmailField(required=False, allow_blank=True, default='')
    require_account = serializers.BooleanField(required=False, default=False)

    def validate_phone(self, value):
        return clean_phone_number(value)

    def validate_email(self, value):
        return value.strip().lower() if value else ''


class VerifyOTPSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=15)
    email = serializers.EmailField(required=False, allow_blank=True, default='')
    code = serializers.CharField(max_length=6, min_length=6)
    device_id = serializers.CharField(max_length=128, required=False, default='')
    device_name = serializers.CharField(max_length=128, required=False, default='')

    def validate_phone(self, value):
        return clean_phone_number(value)

    def validate_email(self, value):
        return value.strip().lower() if value else ''


class SignupSendOTPSerializer(serializers.Serializer):
    shop_name = serializers.CharField(max_length=255)
    owner_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=15)
    email = serializers.EmailField(max_length=255)
    owner_pin = serializers.CharField(min_length=4, max_length=6)

    def validate_shop_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Shop name is required.')
        return cleaned

    def validate_owner_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Owner name is required.')
        return cleaned

    def validate_phone(self, value):
        return clean_phone_number(value)

    def validate_email(self, value):
        return value.strip().lower()

    def validate_owner_pin(self, value):
        cleaned = value.strip()
        if not re.fullmatch(r'\d{4,6}', cleaned):
            raise serializers.ValidationError('Owner PIN must be 4 to 6 digits.')
        return cleaned


class SignupVerifySerializer(SignupSendOTPSerializer):
    code = serializers.CharField(max_length=6, min_length=6)
    device_id = serializers.CharField(max_length=128, required=False, default='')
    device_name = serializers.CharField(max_length=128, required=False, default='')


class ResolveDeviceConflictSerializer(serializers.Serializer):
    conflict_token = serializers.CharField(required=True)
    device_session_id = serializers.UUIDField(required=True)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'phone', 'email', 'full_name', 'is_active', 'created_at')
        read_only_fields = ('id', 'created_at')


class ActiveSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActiveSession
        fields = ('id', 'device_id', 'device_name', 'ip_address', 'last_activity')


class DeviceSessionSerializer(serializers.ModelSerializer):
    user_phone = serializers.SerializerMethodField()
    user_name = serializers.SerializerMethodField()
    device_name = serializers.SerializerMethodField()
    ip_address = serializers.SerializerMethodField()
    masked_ip = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = DeviceSession
        fields = (
            'id', 'device_id', 'device_name', 'user_name', 'user_phone', 'user_agent',
            'ip_address', 'masked_ip', 'last_seen_at', 'created_at', 'revoked_at', 'is_active'
        )

    def get_user_name(self, obj):
        return getattr(obj.user, 'full_name', '') or mask_phone(obj.user.phone)

    def get_user_phone(self, obj):
        return mask_phone(obj.user.phone)

    def get_device_name(self, obj):
        if obj.device_name:
            return obj.device_name
        ua = (obj.user_agent or '').strip()
        if ua:
            return ua[:48]
        return f"Device {obj.device_id[:8]}"

    def get_ip_address(self, obj):
        return mask_ip(obj.ip_address)

    def get_masked_ip(self, obj):
        return mask_ip(obj.ip_address)


class RefreshTokenInputSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=True)


class PlatformAdminLoginSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=15)
    password = serializers.CharField(write_only=True)
    code = serializers.CharField(max_length=6, min_length=6)

    def validate_phone(self, value):
        return clean_phone_number(value)
