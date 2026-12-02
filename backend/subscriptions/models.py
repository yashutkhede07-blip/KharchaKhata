from django.db import models
from django.conf import settings
from common.models import UUIDModel, TimeStampedModel


class PlanInterval(models.TextChoices):
    MONTHLY = 'MONTHLY', 'Monthly'
    QUARTERLY = 'QUARTERLY', 'Quarterly'
    YEARLY = 'YEARLY', 'Yearly'


class SubscriptionStatus(models.TextChoices):
    TRIAL = 'TRIAL', 'Trial'
    ACTIVE = 'ACTIVE', 'Active'
    GRACE = 'GRACE', 'Grace Period'
    EXPIRED = 'EXPIRED', 'Expired (Read Only)'
    CANCELLED = 'CANCELLED', 'Cancelled'
    SUSPENDED = 'SUSPENDED', 'Suspended'


class Plan(UUIDModel, TimeStampedModel):
    name = models.CharField(max_length=100)
    interval = models.CharField(max_length=20, choices=PlanInterval.choices, default=PlanInterval.MONTHLY)
    price_paise = models.BigIntegerField()
    limits = models.JSONField(default=dict, blank=True)
    max_employee_logins = models.PositiveIntegerField(default=5)
    max_devices_per_login = models.PositiveIntegerField(default=2)
    backup_retention_days = models.PositiveIntegerField(default=90)
    export_access = models.BooleanField(default=True)
    is_best_value = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['price_paise']

    def __str__(self):
        return f"{self.name} ({self.interval}) - ₹{self.price_paise / 100:.2f}"


class FeatureFlag(UUIDModel, TimeStampedModel):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name='feature_flags')
    name = models.CharField(max_length=100)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        unique_together = ('plan', 'name')

    def __str__(self):
        status = "Enabled" if self.is_enabled else "Disabled"
        return f"{self.name} for {self.plan.name}: {status}"


class Subscription(UUIDModel, TimeStampedModel):
    shop = models.OneToOneField(
        'shops.Shop',
        on_delete=models.CASCADE,
        related_name='subscription'
    )
    plan = models.ForeignKey(
        Plan,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='subscriptions'
    )
    status = models.CharField(
        max_length=20,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.TRIAL
    )
    trial_start = models.DateTimeField()
    trial_end = models.DateTimeField()
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    grace_end = models.DateTimeField(null=True, blank=True)
    razorpay_order_id = models.CharField(max_length=100, blank=True, default='')
    razorpay_subscription_id = models.CharField(max_length=100, blank=True)
    play_billing_purchase_token = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.shop.name} - {self.status} ({self.plan.name if self.plan else 'Trial'})"

    def is_login_allowed(self):
        """
        SEC-03: Login is allowed in trial, active, grace, and expired states.
        Suspended shops cannot log in.
        """
        return self.status != SubscriptionStatus.SUSPENDED

    def is_write_allowed(self):
        """
        SUBS-07, SUBS-08, SEC-03:
        Write is allowed during Trial, Active, and Grace periods.
        Blocked once in EXPIRED read-only status and in SUSPENDED status.
        """
        if self.status == SubscriptionStatus.SUSPENDED:
            return False

        from django.utils import timezone
        now = timezone.now()

        if self.status == SubscriptionStatus.ACTIVE:
            if self.current_period_end and now > self.current_period_end:
                if self.grace_end and now <= self.grace_end:
                    return True  # Within grace period
                return False
            return True

        if self.status == SubscriptionStatus.TRIAL:
            return now <= self.trial_end

        if self.status == SubscriptionStatus.GRACE:
            if self.grace_end and now <= self.grace_end:
                return True
            return False

        return False


class SubscriptionEvent(UUIDModel, TimeStampedModel):
    """
    Raw webhook / billing event log for idempotency (SUBS-05).
    """
    event_id = models.CharField(max_length=150, unique=True, db_index=True)
    provider = models.CharField(max_length=50, default='RAZORPAY')
    raw_payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        status = "Processed" if self.processed else "Pending"
        return f"{self.provider} Event {self.event_id} - {status}"


class WebhookEvent(UUIDModel, TimeStampedModel):
    """
    Raw webhook / Play Billing payload persisted before async django-q2 processing.
    """
    event_id = models.CharField(max_length=150, unique=True, db_index=True)
    provider = models.CharField(max_length=50, default='RAZORPAY')
    raw_payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    processed_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        status = "Processed" if self.processed else "Pending"
        return f"{self.provider} Webhook {self.event_id} - {status}"
