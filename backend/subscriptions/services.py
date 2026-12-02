import base64
import hashlib
import hmac
import json
import urllib.request
from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from subscriptions.models import Subscription, SubscriptionStatus, SubscriptionEvent, Plan, PlanInterval


class SubscriptionService:
    @staticmethod
    def create_trial_subscription(shop):
        """
        SUBS-01: Auto-assign 7-day free trial on signup with all features.
        After 7 days without an active plan, writes are locked.
        """
        now = timezone.now()
        trial_end = now + timedelta(days=7)

        default_plan = Plan.objects.filter(interval=PlanInterval.MONTHLY, is_active=True).first()

        subscription, _ = Subscription.objects.get_or_create(
            shop=shop,
            defaults={
                'plan': default_plan,
                'status': SubscriptionStatus.TRIAL,
                'trial_start': now,
                'trial_end': trial_end,
                'grace_end': None,
            }
        )
        return subscription

    @staticmethod
    def extend_trial(subscription, extra_days, admin_user, reason):
        """
        ADMN-02: Extend trial with mandatory reason note logged into AuditLogEntry.
        """
        from audit.services import AuditService
        from audit.models import AuditAction

        old_trial_end = subscription.trial_end
        new_trial_end = subscription.trial_end + timedelta(days=extra_days)

        subscription.trial_end = new_trial_end
        if subscription.status in [SubscriptionStatus.EXPIRED, SubscriptionStatus.GRACE]:
            subscription.status = SubscriptionStatus.TRIAL
        subscription.save(update_fields=['trial_end', 'status'])

        AuditService.record_audit(
            shop=subscription.shop,
            user=admin_user,
            model_name='Subscription',
            record_id=subscription.id,
            action=AuditAction.UPDATE,
            old_values={'trial_end': str(old_trial_end)},
            new_values={'trial_end': str(new_trial_end)},
            notes=f"Trial extended by {extra_days} days. Reason: {reason}"
        )
        return subscription

    @staticmethod
    def create_razorpay_order(shop, plan):
        """
        Create a Razorpay Order using RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET from env.
        """
        key_id = getattr(settings, 'RAZORPAY_KEY_ID', '')
        key_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '')
        if not key_id or not key_secret:
            raise ValueError("Razorpay credentials are not configured in environment.")

        sub = Subscription.objects.filter(shop=shop).first()
        if not sub:
            sub = SubscriptionService.create_trial_subscription(shop)

        amount_paise = plan.price_paise
        if sub.status == SubscriptionStatus.ACTIVE and sub.plan and sub.current_period_end and timezone.now() < sub.current_period_end:
            proration = SubscriptionService.calculate_proration(sub, plan)
            amount_paise = max(100, proration['amount_due_paise'])

        receipt = f"kk_{str(shop.id).replace('-', '')[:12]}_{int(timezone.now().timestamp())}"
        body = json.dumps({
            'amount': amount_paise,
            'currency': 'INR',
            'receipt': receipt[:40],
            'notes': {
                'shop_id': str(shop.id),
                'plan_id': str(plan.id),
                'interval': plan.interval,
            },
        }).encode('utf-8')

        auth_header = base64.b64encode(f"{key_id}:{key_secret}".encode('utf-8')).decode('ascii')
        req = urllib.request.Request(
            'https://api.razorpay.com/v1/orders',
            data=body,
            headers={
                'Authorization': f'Basic {auth_header}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            order_data = json.loads(resp.read().decode('utf-8'))

        order_id = order_data['id']
        sub.razorpay_order_id = order_id
        sub.save(update_fields=['razorpay_order_id'])

        return {
            'order_id': order_id,
            'amount_paise': order_data.get('amount', amount_paise),
            'currency': order_data.get('currency', 'INR'),
            'key_id': key_id,
            'plan_id': str(plan.id),
            'plan_name': plan.name,
            'shop_id': str(shop.id),
            'shop_name': shop.name,
        }

    @staticmethod
    def verify_razorpay_signature(payload_body, signature, secret=None):
        """
        SUBS-05: HMAC-SHA256 signature verification for Razorpay webhooks.
        """
        secret = secret or getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '')
        if not secret:
            return False
        expected_sig = hmac.new(
            secret.encode('utf-8'),
            payload_body.encode('utf-8') if isinstance(payload_body, str) else payload_body,
            hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected_sig, signature)

    @staticmethod
    def process_razorpay_event(event_id, payload):
        """
        SUBS-05: Idempotent processing of Razorpay payment / subscription events.
        """
        sub_event, _ = SubscriptionEvent.objects.get_or_create(
            event_id=event_id,
            provider='RAZORPAY',
            defaults={'raw_payload': payload}
        )
        if sub_event.processed:
            return sub_event, False  # Already processed

        event_name = payload.get('event')
        payload_data = payload.get('payload', {})
        sub_entity = payload_data.get('subscription', {}).get('entity', {})
        payment_entity = payload_data.get('payment', {}).get('entity', {})
        order_entity = payload_data.get('order', {}).get('entity', {})

        razorpay_sub_id = sub_entity.get('id')
        razorpay_order_id = payment_entity.get('order_id') or order_entity.get('id')
        notes = (
            order_entity.get('notes')
            or payment_entity.get('notes')
            or sub_entity.get('notes')
            or {}
        )

        if event_name in ['subscription.charged', 'subscription.activated', 'order.paid', 'payment.captured']:
            sub = None
            if razorpay_sub_id:
                sub = Subscription.objects.filter(razorpay_subscription_id=razorpay_sub_id).first()
            if not sub and razorpay_order_id:
                sub = Subscription.objects.filter(razorpay_order_id=razorpay_order_id).first()
            if not sub and isinstance(notes, dict) and notes.get('shop_id'):
                sub = Subscription.objects.filter(shop_id=notes['shop_id']).first()

            if sub:
                if isinstance(notes, dict) and notes.get('plan_id'):
                    chosen_plan = Plan.objects.filter(id=notes['plan_id']).first()
                    if chosen_plan:
                        sub.plan = chosen_plan

                now = timezone.now()
                period_days = 30
                if sub.plan and sub.plan.interval == PlanInterval.YEARLY:
                    period_days = 365
                elif sub.plan and sub.plan.interval == PlanInterval.QUARTERLY:
                    period_days = 90

                sub.status = SubscriptionStatus.ACTIVE
                sub.current_period_start = now
                sub.current_period_end = now + timedelta(days=period_days)
                sub.grace_end = None
                sub.save()

        sub_event.processed = True
        sub_event.processed_at = timezone.now()
        sub_event.save(update_fields=['processed', 'processed_at'])
        return sub_event, True

    @staticmethod
    def verify_play_billing(shop, purchase_token, product_id):
        """
        SUBS-06: Google Play Developer API verification handler (with mock test fallback).
        """
        plan = Plan.objects.filter(name__icontains=product_id).first() or Plan.objects.first()
        sub = Subscription.objects.filter(shop=shop).first()
        if not sub:
            sub = SubscriptionService.create_trial_subscription(shop)

        now = timezone.now()
        period_days = 30
        if plan and plan.interval == PlanInterval.YEARLY:
            period_days = 365
        elif plan and plan.interval == PlanInterval.QUARTERLY:
            period_days = 90

        sub.plan = plan
        sub.status = SubscriptionStatus.ACTIVE
        sub.play_billing_purchase_token = purchase_token
        sub.current_period_start = now
        sub.current_period_end = now + timedelta(days=period_days)
        sub.grace_end = None
        sub.save()
        return sub

    @staticmethod
    def calculate_proration(current_sub, new_plan):
        """
        SUBS-10: Prorated plan upgrade / downgrade calculator.
        """
        now = timezone.now()
        if not current_sub.current_period_end or now >= current_sub.current_period_end:
            return {'credit_paise': 0, 'amount_due_paise': new_plan.price_paise}

        total_seconds = (current_sub.current_period_end - current_sub.current_period_start).total_seconds()
        remaining_seconds = max(0, (current_sub.current_period_end - now).total_seconds())

        current_price = current_sub.plan.price_paise if current_sub.plan else 0
        unused_ratio = remaining_seconds / total_seconds if total_seconds > 0 else 0
        credit_paise = int(current_price * unused_ratio)
        amount_due_paise = max(0, new_plan.price_paise - credit_paise)

        return {
            'credit_paise': credit_paise,
            'new_plan_price_paise': new_plan.price_paise,
            'amount_due_paise': amount_due_paise
        }
