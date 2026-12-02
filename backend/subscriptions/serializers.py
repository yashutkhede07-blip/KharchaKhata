from django.utils import timezone
from rest_framework import serializers
from subscriptions.models import Plan, Subscription, FeatureFlag


class FeatureFlagSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeatureFlag
        fields = ['id', 'name', 'is_enabled']


class PlanSerializer(serializers.ModelSerializer):
    feature_flags = FeatureFlagSerializer(many=True, read_only=True)

    class Meta:
        model = Plan
        fields = [
            'id', 'name', 'interval', 'price_paise', 'limits',
            'max_employee_logins', 'max_devices_per_login',
            'is_best_value', 'is_active', 'feature_flags'
        ]


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    is_write_allowed = serializers.BooleanField(read_only=True)
    is_locked = serializers.SerializerMethodField()
    days_remaining = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = [
            'id', 'shop', 'plan', 'status', 'trial_start', 'trial_end',
            'current_period_start', 'current_period_end', 'grace_end',
            'is_write_allowed', 'is_locked', 'days_remaining'
        ]

    def get_is_locked(self, obj):
        return not obj.is_write_allowed()

    def get_days_remaining(self, obj):
        now = timezone.now()
        end = obj.current_period_end if obj.status == 'ACTIVE' and obj.current_period_end else obj.trial_end
        if not end:
            return 0
        delta = end - now
        return max(0, delta.days + (1 if delta.seconds > 0 else 0))
