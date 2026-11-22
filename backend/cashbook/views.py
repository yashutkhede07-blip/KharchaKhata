from datetime import date
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.db.models import Sum, Q, Value, IntegerField
from django.db.models.functions import Coalesce
from rest_framework import viewsets, status, permissions, exceptions
from rest_framework.views import APIView
from rest_framework.response import Response

from shops.models import Shop, ShopMember, Role
from billing.models import Bill, PaymentMode, BillStatus
from cashbook.models import (
    CashBookDay, CashBookEntry, CashEntryType, ShiftHandover, ShiftHandoverStatus,
    Expense, ExpenseCategory, ExpensePaymentMode
)
from cashbook.serializers import (
    CashBookDaySerializer, CashBookEntrySerializer,
    ShiftHandoverSerializer, StartShiftHandoverInputSerializer, CompleteShiftHandoverInputSerializer,
    ExpenseSerializer, CreateExpenseInputSerializer
)
from cashbook.services import ShiftHandoverService
from rest_framework.decorators import action

class ShopContextMixin:
    def get_shop(self):
        shop_id = self.request.query_params.get('shop_id') or self.request.data.get('shop')
        if not shop_id and hasattr(self, 'kwargs') and 'shop_id' in self.kwargs:
            shop_id = self.kwargs['shop_id']
        if not shop_id:
            member = ShopMember.objects.filter(user=self.request.user).first()
            if member:
                return member.shop
            return Shop.objects.filter(owner=self.request.user).first()
        return get_object_or_404(Shop, id=shop_id)

    def check_manager_or_owner(self, shop):
        if shop.owner == self.request.user:
            return True
        return ShopMember.objects.filter(
            shop=shop,
            user=self.request.user,
            role__in=[Role.OWNER, Role.MANAGER]
        ).exists()


class TodayCashBookView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_or_create_today(self, shop):
        today = timezone.now().date()
        day, _ = CashBookDay.objects.get_or_create(
            shop=shop,
            date=today,
            defaults={'opening_cash_paise': 0}
        )
        return day

    def calculate_expected_closing(self, day):
        # 1. Opening cash
        opening = day.opening_cash_paise

        # 2. Cash sales from bills on this date
        cash_sales = Bill.objects.filter(
            shop=day.shop,
            created_at__date=day.date,
            status=BillStatus.COMPLETED
        ).aggregate(
            total=Coalesce(Sum('cash_amount_paise'), Value(0, output_field=IntegerField()))
        )['total']

        # 3. Cash in entries
        cash_in = day.entries.filter(
            entry_type=CashEntryType.CASH_IN
        ).aggregate(
            total=Coalesce(Sum('amount_paise'), Value(0, output_field=IntegerField()))
        )['total']

        # 4. Cash out entries
        cash_out = day.entries.filter(
            entry_type=CashEntryType.CASH_OUT
        ).aggregate(
            total=Coalesce(Sum('amount_paise'), Value(0, output_field=IntegerField()))
        )['total']

        return opening + cash_sales + cash_in - cash_out, cash_sales, cash_in, cash_out

    def get(self, request):
        shop = self.get_shop()
        day = self.get_or_create_today(shop)
        expected, cash_sales, cash_in, cash_out = self.calculate_expected_closing(day)

        if not day.is_closed:
            day.expected_closing_paise = expected
            day.save(update_fields=['expected_closing_paise'])

        data = CashBookDaySerializer(day).data
        data['cash_sales_paise'] = cash_sales
        data['total_cash_in_paise'] = cash_in
        data['total_cash_out_paise'] = cash_out
        return Response(data)


class OpenCashBookView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can open the cash book.")

        today = timezone.now().date()
        day, _ = CashBookDay.objects.get_or_create(shop=shop, date=today)
        if day.is_closed:
            return Response({'error': 'Cash book for today is already closed.'}, status=status.HTTP_400_BAD_REQUEST)

        opening_cash = request.data.get('opening_cash_paise', 0)
        day.opening_cash_paise = int(opening_cash)
        day.save(update_fields=['opening_cash_paise'])
        return Response(CashBookDaySerializer(day).data)


class AddCashBookEntryView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        today = timezone.now().date()
        day, _ = CashBookDay.objects.get_or_create(shop=shop, date=today)
        if day.is_closed:
            return Response({'error': 'Cannot add entries to a closed cash book.'}, status=status.HTTP_400_BAD_REQUEST)

        serializer = CashBookEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = serializer.save(
            shop=shop,
            cashbook_day=day,
            created_by=request.user
        )
        return Response(CashBookEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class CloseCashBookView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can close the cash book.")

        today = timezone.now().date()
        day = get_object_or_404(CashBookDay, shop=shop, date=today)

        actual_closing = request.data.get('actual_closing_paise')
        if actual_closing is None:
            return Response({'error': 'actual_closing_paise is required.'}, status=status.HTTP_400_BAD_REQUEST)

        notes = request.data.get('notes', '')

        # Recalculate expected closing
        helper = TodayCashBookView()
        expected, _, _, _ = helper.calculate_expected_closing(day)

        day.expected_closing_paise = expected
        day.actual_closing_paise = int(actual_closing)
        day.discrepancy_paise = day.actual_closing_paise - day.expected_closing_paise
        day.is_closed = True
        day.closed_at = timezone.now()
        day.closed_by = request.user
        if notes:
            day.notes = notes
        day.save()

        return Response(CashBookDaySerializer(day).data)


class ShiftHandoverViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = ShiftHandoverSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return ShiftHandover.objects.none()
        return ShiftHandover.objects.filter(shop=shop).select_related('closing_cashier', 'opening_cashier')

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = StartShiftHandoverInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        handover = ShiftHandoverService.start_handover(
            shop=shop,
            closing_user=request.user,
            closing_cash_paise=serializer.validated_data['closing_cash_paise'],
            notes=serializer.validated_data.get('notes', '')
        )
        return Response(ShiftHandoverSerializer(handover).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='complete')
    def complete(self, request, pk=None):
        handover = self.get_object()
        serializer = CompleteShiftHandoverInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        completed = ShiftHandoverService.complete_handover(
            handover=handover,
            opening_user=request.user,
            opening_cash_paise=serializer.validated_data['opening_cash_paise']
        )
        return Response(ShiftHandoverSerializer(completed).data, status=status.HTTP_200_OK)



class CashBookHistoryView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        days = CashBookDay.objects.filter(shop=shop).order_by('-date')[:30]
        return Response(CashBookDaySerializer(days, many=True).data)


class ExpenseViewSet(ShopContextMixin, viewsets.ModelViewSet):
    """
    EXPN-01: Shop expenses CRUD.
    """
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = ExpenseSerializer

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return Expense.objects.none()
        qs = Expense.objects.filter(shop=shop).select_related('created_by')
        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')
        category = self.request.query_params.get('category')
        if date_from:
            qs = qs.filter(date__gte=date_from)
        if date_to:
            qs = qs.filter(date__lte=date_to)
        if category:
            qs = qs.filter(category=category)
        return qs

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = CreateExpenseInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        expense_date = data.get('date') or timezone.now().date()

        expense = Expense.objects.create(
            shop=shop,
            category=data['category'],
            amount_paise=data['amount_paise'],
            date=expense_date,
            payment_mode=data.get('payment_mode', ExpensePaymentMode.CASH),
            notes=data.get('notes', ''),
            created_by=request.user
        )

        # If paid via Cash, automatically record cashbook entry so cash drawer balances
        if expense.payment_mode == ExpensePaymentMode.CASH:
            day, _ = CashBookDay.objects.get_or_create(
                shop=shop,
                date=expense_date,
                defaults={'opening_cash_paise': 0}
            )
            CashBookEntry.objects.create(
                shop=shop,
                cashbook_day=day,
                entry_type=CashEntryType.CASH_OUT,
                amount_paise=expense.amount_paise,
                reason=f"Expense ({expense.get_category_display()}): {expense.notes or 'No notes'}",
                created_by=request.user
            )

        return Response(ExpenseSerializer(expense).data, status=status.HTTP_201_CREATED)

