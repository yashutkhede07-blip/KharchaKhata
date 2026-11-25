from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from shops.models import Shop, ShopMember
from sync.models import SyncJournalEntry
from sync.serializers import SyncPushSerializer, SyncJournalEntrySerializer
from sync.engine import SyncEngineService


from common.mixins import ShopContextMixin
from accounts.models import DeviceSession


class SyncPushView(ShopContextMixin, APIView):
    """
    POST /api/sync/push/
    Accepts a batch of offline operations, processes them transactionally
    with idempotency key deduplication, and returns confirmed keys.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        if not shop:
            return Response(
                {'error': 'No shop found for this user.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # SEC-02: Check device session revocation on pull
        device_id = request.query_params.get('device_id') or getattr(request, 'device_id', None)
        if device_id:
            session = DeviceSession.objects.filter(
                user=request.user,
                device_id=device_id
            ).order_by('-last_seen_at').first()
            if session and session.revoked_at is not None:
                return Response(
                    {'error': 'Device session has been revoked.', 'revoked': True},
                    status=status.HTTP_403_FORBIDDEN
                )

        serializer = SyncPushSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        device_id = serializer.validated_data['device_id']
        operations = serializer.validated_data['operations']

        # SEC-02: Sync push checks that the session is still active (not revoked)
        session = DeviceSession.objects.filter(
            user=request.user,
            device_id=device_id
        ).order_by('-last_seen_at').first()

        if session and session.revoked_at is not None:
            return Response(
                {
                    'error': 'Device session has been revoked. Writes rejected.',
                    'revoked': True
                },
                status=status.HTTP_403_FORBIDDEN
            )

        result = SyncEngineService.process_batch(
            shop=shop,
            device_id=device_id,
            operations=operations,
            user=request.user,
        )

        return Response({
            'success': True,
            'processed_keys': result['processed_keys'],
            'skipped_keys': result['skipped_keys'],
            'failed_keys': result['failed_keys'],
            'current_cursor': result['current_cursor'],
        }, status=status.HTTP_200_OK)


class SyncPullView(ShopContextMixin, APIView):
    """
    GET /api/sync/pull/?cursor=0&limit=100
    Returns journal entries since the given cursor (monotonic sequence),
    with pagination metadata.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        if not shop:
            return Response(
                {'error': 'No shop found for this user.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # SEC-02: Check device session revocation on pull
        device_id = request.query_params.get('device_id') or getattr(request, 'device_id', None)
        if device_id:
            session = DeviceSession.objects.filter(
                user=request.user,
                device_id=device_id
            ).order_by('-last_seen_at').first()
            if session and session.revoked_at is not None:
                return Response(
                    {'error': 'Device session has been revoked.', 'revoked': True},
                    status=status.HTTP_403_FORBIDDEN
                )

        try:
            cursor = int(request.query_params.get('cursor', 0))
        except (ValueError, TypeError):
            cursor = 0

        try:
            limit = min(int(request.query_params.get('limit', 100)), 500)
        except (ValueError, TypeError):
            limit = 100

        entries = SyncJournalEntry.objects.filter(
            shop=shop,
            sequence__gt=cursor,
        ).order_by('sequence')[:limit + 1]

        entries_list = list(entries)
        has_more = len(entries_list) > limit
        if has_more:
            entries_list = entries_list[:limit]

        if entries_list:
            next_cursor = entries_list[-1].sequence
        else:
            next_cursor = cursor

        serializer = SyncJournalEntrySerializer(entries_list, many=True)

        return Response({
            'changes': serializer.data,
            'next_cursor': next_cursor,
            'has_more': has_more,
        })
