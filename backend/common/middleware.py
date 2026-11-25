import ipaddress
import os
from django.conf import settings
from django.http import HttpResponseForbidden


def _parse_networks(raw: str) -> list:
    if not raw:
        return []
    items = raw.split(',') if isinstance(raw, str) else raw
    nets = []
    for item in items:
        s = item.strip()
        if not s:
            continue
        try:
            nets.append(ipaddress.ip_network(s, strict=False))
        except ValueError:
            continue
    return nets


def get_client_ip(request) -> str:
    """Return real client IP, honoring X-Forwarded-For only from TRUSTED_PROXY_IPS."""
    remote_addr = request.META.get('REMOTE_ADDR', '').strip()
    trusted_raw = getattr(settings, 'TRUSTED_PROXY_IPS', None) or os.environ.get('TRUSTED_PROXY_IPS', '')
    trusted_nets = _parse_networks(trusted_raw)

    if remote_addr and trusted_nets:
        try:
            remote_ip = ipaddress.ip_address(remote_addr)
            if any(remote_ip in net for net in trusted_nets):
                xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
                if xff:
                    for part in reversed(xff.split(',')):
                        candidate = part.strip()
                        try:
                            cand_ip = ipaddress.ip_address(candidate)
                            if not any(cand_ip in net for net in trusted_nets):
                                return candidate
                        except ValueError:
                            continue
        except ValueError:
            pass
    return remote_addr


def is_ip_allowed(client_ip: str, allowed_raw: str) -> bool:
    if not client_ip:
        return False
    nets = _parse_networks(allowed_raw)
    if not nets:
        return False
    try:
        ip_obj = ipaddress.ip_address(client_ip)
        return any(ip_obj in net for net in nets)
    except ValueError:
        return False


class AdminIPAllowlistMiddleware:
    """Block /admin/ and /api/platform-admin/ routes unless client IP is in ADMIN_ALLOWED_IPS."""

    PROTECTED_PREFIXES = ('/admin/', '/api/platform-admin/', '/api/auth/admin/', '/api/auth/admin-login')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == '/admin' or request.path.startswith(self.PROTECTED_PREFIXES):
            allowed_ips = getattr(settings, 'ADMIN_ALLOWED_IPS', None)
            if allowed_ips is None:
                allowed_ips = os.environ.get('ADMIN_ALLOWED_IPS', '')

            if allowed_ips or not settings.DEBUG:
                if not is_ip_allowed(get_client_ip(request), allowed_ips):
                    return HttpResponseForbidden()

        return self.get_response(request)
