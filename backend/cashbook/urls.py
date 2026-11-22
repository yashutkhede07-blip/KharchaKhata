from django.urls import path, include
from rest_framework.routers import DefaultRouter
from cashbook.views import (
    TodayCashBookView, OpenCashBookView, AddCashBookEntryView,
    CloseCashBookView, CashBookHistoryView, ShiftHandoverViewSet, ExpenseViewSet
)

router = DefaultRouter()
router.register(r'shift-handovers', ShiftHandoverViewSet, basename='shift-handovers')
router.register(r'expenses', ExpenseViewSet, basename='expenses')

urlpatterns = [
    path('today/', TodayCashBookView.as_view(), name='cashbook-today'),
    path('today/open/', OpenCashBookView.as_view(), name='cashbook-today-open'),
    path('today/entry/', AddCashBookEntryView.as_view(), name='cashbook-today-entry'),
    path('today/close/', CloseCashBookView.as_view(), name='cashbook-today-close'),
    path('history/', CashBookHistoryView.as_view(), name='cashbook-history'),
    path('', include(router.urls)),
]
