from django.shortcuts import get_object_or_404
from rest_framework import exceptions
from shops.models import Shop, ShopMember, Role


class ShopContextMixin:
    """
    SEC-01: Strict tenant isolation mixin.
    Guarantees non-superuser users can ONLY access data from their own shop.
    Attempting to specify another shop's ID raises 403 PermissionDenied.
    Also blocks mutating operations (writes) if subscription is expired/read-only (SEC-03).
    """
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if any(request.path.startswith(p) for p in ('/api/subscriptions/', '/api/reports/')):
            return
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.user and request.user.is_authenticated and not request.user.is_superuser:
            shop = self.get_shop()
            if shop and hasattr(shop, 'subscription') and not shop.subscription.is_write_allowed():
                raise exceptions.PermissionDenied(
                    "Subscription required. Your free trial has ended; please choose a plan to continue.",
                    code='SUBSCRIPTION_REQUIRED',
                )

    def get_shop(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return None

        shop_id = self.request.query_params.get('shop_id') or self.request.data.get('shop')
        if not shop_id and hasattr(self, 'kwargs') and 'shop_id' in self.kwargs:
            shop_id = self.kwargs['shop_id']

        if not shop_id:
            member = ShopMember.objects.filter(user=user).select_related('shop').first()
            if member:
                return member.shop
            return Shop.objects.filter(owner=user).first()

        target_shop = get_object_or_404(Shop, id=shop_id)

        # Platform admin / superuser can access any shop
        if user.is_superuser:
            return target_shop

        # Enforce tenant boundary
        if target_shop.owner_id == user.id or ShopMember.objects.filter(shop=target_shop, user=user).exists():
            return target_shop

        raise exceptions.PermissionDenied("You do not have access to this shop's data.")

    def check_manager_or_owner(self, shop):
        user = self.request.user
        if user.is_superuser or shop.owner == user:
            return True
        return ShopMember.objects.filter(
            shop=shop,
            user=user,
            role__in=[Role.OWNER, Role.MANAGER]
        ).exists()
