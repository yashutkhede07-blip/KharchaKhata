from rest_framework import permissions
from shops.models import Shop, ShopMember


class EnforceSubscriptionStatus(permissions.BasePermission):
    """
    SUBS-07, SUBS-08, SUBS-09, SEC-03:
    Allows SAFE methods (GET, HEAD, OPTIONS), subscription checkout/management,
    auth endpoints, and export endpoints.
    Blocks mutating methods (POST, PUT, PATCH, DELETE) with 403 SUBSCRIPTION_REQUIRED
    once the 7-day trial expires without an active plan or if the shop is suspended.
    """
    code = 'SUBSCRIPTION_REQUIRED'
    message = 'Subscription required. Your free trial has ended; please choose a plan to continue.'

    EXEMPT_PATH_PREFIXES = (
        '/api/subscriptions/',
        '/api/auth/',
        '/api/devices/',
        '/api/reports/',
    )

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True

        if any(request.path.startswith(prefix) for prefix in self.EXEMPT_PATH_PREFIXES):
            return True

        if not request.user or not request.user.is_authenticated:
            return True

        if request.user.is_superuser:
            return True

        # Resolve shop
        shop = getattr(request, 'shop', None)
        if not shop and hasattr(view, 'get_shop'):
            try:
                shop = view.get_shop()
            except Exception:
                shop = None

        if not shop:
            shop = Shop.objects.filter(owner=request.user).first()
            if not shop:
                member = ShopMember.objects.filter(user=request.user).select_related('shop').first()
                if member:
                    shop = member.shop

        if not shop:
            return True

        sub = getattr(shop, 'subscription', None)
        if not sub:
            return True

        if not sub.is_write_allowed():
            return False

        return True
