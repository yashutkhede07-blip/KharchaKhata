import hashlib
import hmac
import json
from django.conf import settings
from django.shortcuts import get_object_or_404
from django_q.tasks import async_task
from rest_framework import views, viewsets, permissions, status
from rest_framework.response import Response

from shops.models import Shop, ShopMember, Role
from subscriptions.models import Plan, Subscription, SubscriptionStatus, WebhookEvent
from subscriptions.serializers import PlanSerializer, SubscriptionSerializer
from subscriptions.services import SubscriptionService


from common.mixins import ShopContextMixin


class PlanListView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        plans = Plan.objects.filter(is_active=True).prefetch_related('feature_flags')
        serializer = PlanSerializer(plans, many=True)
        return Response(serializer.data)


class CurrentSubscriptionView(ShopContextMixin, views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        sub = getattr(shop, 'subscription', None)
        if not sub:
            sub = SubscriptionService.create_trial_subscription(shop)
        serializer = SubscriptionSerializer(sub)
        return Response(serializer.data)


class ProrationPreviewView(ShopContextMixin, views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        new_plan_id = request.data.get('plan_id')
        new_plan = get_object_or_404(Plan, id=new_plan_id)

        sub = getattr(shop, 'subscription', None)
        if not sub:
            sub = SubscriptionService.create_trial_subscription(shop)

        result = SubscriptionService.calculate_proration(sub, new_plan)
        return Response(result)


class CreateCheckoutView(ShopContextMixin, views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        plan_id = request.data.get('plan_id')
        plan = get_object_or_404(Plan, id=plan_id, is_active=True)

        try:
            checkout_data = SubscriptionService.create_razorpay_order(shop, plan)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception:
            return Response(
                {'error': 'Unable to initiate Razorpay checkout right now. Please try again.'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(checkout_data, status=status.HTTP_200_OK)


class RazorpayWebhookView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        signature = request.headers.get('X-Razorpay-Signature')
        if not signature:
            return Response({'error': 'Missing signature header'}, status=status.HTTP_400_BAD_REQUEST)

        payload_bytes = request.body
        is_valid = SubscriptionService.verify_razorpay_signature(payload_bytes, signature)
        if not is_valid:
            return Response({'error': 'Invalid webhook signature'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = json.loads(payload_bytes.decode('utf-8'))
        except Exception:
            return Response({'error': 'Invalid JSON'}, status=status.HTTP_400_BAD_REQUEST)

        event_id = payload.get('event_id') or payload.get('id') or payload.get('payload', {}).get('subscription', {}).get('entity', {}).get('id')
        if not event_id:
            event_id = f"evt_{hashlib.sha256(payload_bytes).hexdigest()[:32]}"

        event, _ = WebhookEvent.objects.get_or_create(
            event_id=event_id,
            defaults={'provider': 'RAZORPAY', 'raw_payload': payload}
        )
        if not event.processed:
            async_task('subscriptions.tasks.process_webhook_event', event_id)

        return Response(
            {
                'status': 'received',
                'event_id': event_id,
                'queued': not event.processed,
                'processed': event.processed,
            },
            status=status.HTTP_200_OK
        )


class PlayBillingVerifyView(ShopContextMixin, views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        secret = getattr(settings, 'PLAY_BILLING_WEBHOOK_SECRET', '')
        sig = request.headers.get('X-Play-Signature')
        if secret or sig is not None:
            expected = hmac.new(
                (secret or 'test_secret').encode('utf-8'),
                request.body,
                hashlib.sha256,
            ).hexdigest()
            if not sig or not hmac.compare_digest(expected, sig):
                return Response({'error': 'Invalid Play Billing signature'}, status=status.HTTP_400_BAD_REQUEST)

        purchase_token = request.data.get('purchase_token')
        product_id = request.data.get('product_id', 'monthly')

        if not purchase_token:
            return Response({'error': 'purchase_token is required'}, status=status.HTTP_400_BAD_REQUEST)

        event_id = request.data.get('event_id') or f"play_{hashlib.sha256(f'{shop.id}:{purchase_token}'.encode()).hexdigest()[:32]}"
        raw_payload = {
            'shop_id': str(shop.id),
            'purchase_token': purchase_token,
            'product_id': product_id,
        }
        event, _ = WebhookEvent.objects.get_or_create(
            event_id=event_id,
            defaults={'provider': 'PLAY_BILLING', 'raw_payload': raw_payload}
        )
        if not event.processed:
            async_task('subscriptions.tasks.process_webhook_event', event_id)

        return Response(
            {
                'status': 'received',
                'event_id': event_id,
                'queued': not event.processed,
                'processed': event.processed,
            },
            status=status.HTTP_200_OK
        )
