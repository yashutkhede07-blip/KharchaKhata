from django.utils import timezone
from shops.models import Shop
from subscriptions.models import WebhookEvent
from subscriptions.services import SubscriptionService


def process_webhook_event(event_id: str) -> bool:
    """Idempotent django-q2 task to process a stored WebhookEvent."""
    event = WebhookEvent.objects.get(event_id=event_id)
    if event.processed:
        return False

    try:
        if event.provider == 'RAZORPAY':
            SubscriptionService.process_razorpay_event(event.event_id, event.raw_payload)
        elif event.provider == 'PLAY_BILLING':
            payload = event.raw_payload or {}
            shop = Shop.objects.get(id=payload['shop_id'])
            SubscriptionService.verify_play_billing(
                shop=shop,
                purchase_token=payload['purchase_token'],
                product_id=payload.get('product_id', 'monthly'),
            )
        else:
            raise ValueError(f"Unsupported webhook provider: {event.provider}")
    except Exception as exc:
        event.last_error = str(exc)
        event.save(update_fields=['last_error'])
        raise

    event.processed = True
    event.processed_at = timezone.now()
    event.last_error = ''
    event.save(update_fields=['processed', 'processed_at', 'last_error'])
    return True
