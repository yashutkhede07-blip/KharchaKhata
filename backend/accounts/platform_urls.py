from django.urls import path, include
from rest_framework.routers import DefaultRouter
from accounts.views import PlatformAdminLoginView, PlatformAdminShopViewSet

router = DefaultRouter()
router.register(r'shops', PlatformAdminShopViewSet, basename='platform-admin-shops')

urlpatterns = [
    path('login/', PlatformAdminLoginView.as_view(), name='platform_admin_login'),
    path('', include(router.urls)),
]
