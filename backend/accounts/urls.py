from django.urls import path, include
from rest_framework.routers import DefaultRouter
from accounts.views import (
    SendOTPView, VerifyOTPView, LogoutView, ActiveSessionsListView,
    RefreshTokenView, DeviceSessionViewSet, PlatformAdminLoginView, PlatformAdminShopViewSet
)

app_name = 'accounts'

router = DefaultRouter()
router.register(r'devices', DeviceSessionViewSet, basename='devices')
router.register(r'admin/shops', PlatformAdminShopViewSet, basename='admin-shops')

urlpatterns = [
    path('otp/send', SendOTPView.as_view(), name='otp_send'),
    path('otp/send/', SendOTPView.as_view(), name='otp_send_slash'),
    path('otp/verify', VerifyOTPView.as_view(), name='otp_verify'),
    path('otp/verify/', VerifyOTPView.as_view(), name='otp_verify_slash'),
    path('token/refresh', RefreshTokenView.as_view(), name='token_refresh'),
    path('token/refresh/', RefreshTokenView.as_view(), name='token_refresh_slash'),
    path('admin-login', PlatformAdminLoginView.as_view(), name='admin_login'),
    path('admin-login/', PlatformAdminLoginView.as_view(), name='admin_login_slash'),
    path('logout', LogoutView.as_view(), name='logout'),
    path('logout/', LogoutView.as_view(), name='logout_slash'),
    path('sessions', ActiveSessionsListView.as_view(), name='sessions_list'),
    path('sessions/', ActiveSessionsListView.as_view(), name='sessions_list_slash'),
    path('', include(router.urls)),
]
