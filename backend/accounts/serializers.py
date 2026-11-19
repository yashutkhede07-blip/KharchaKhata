import re
from rest_framework import serializers
from accounts.models import User, OTP, ActiveSession
from common.phone import normalize_e164_indian_phone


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

    def validate_phone(self, value):
        return clean_phone_number(value)


class VerifyOTPSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=15)
    code = serializers.CharField(max_length=6, min_length=6)
    device_id = serializers.CharField(max_length=128, required=False, default='')
    device_name = serializers.CharField(max_length=128, required=False, default='')

    def validate_phone(self, value):
        return clean_phone_number(value)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'phone', 'full_name', 'is_active', 'created_at')
        read_only_fields = ('id', 'created_at')


class ActiveSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActiveSession
        fields = ('id', 'device_id', 'device_name', 'ip_address', 'last_activity')
