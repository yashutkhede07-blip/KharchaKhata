from django.urls import path, include
from rest_framework.routers import DefaultRouter
from billing.views import BillViewSet, HeldBillViewSet, CreditNoteViewSet, NextBillSequenceView

router = DefaultRouter()
router.register(r'bills', BillViewSet, basename='bill')
router.register(r'held-bills', HeldBillViewSet, basename='held-bills')
router.register(r'credit-notes', CreditNoteViewSet, basename='credit-notes')

urlpatterns = [
    path('next-sequence/', NextBillSequenceView.as_view(), name='next-bill-sequence'),
    path('', include(router.urls)),
]
