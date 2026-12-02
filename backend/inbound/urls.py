from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import GoodsReceiptViewSet, LeadTimeHistoryView, PurchaseOrderViewSet, SupplierPerformanceView

router = DefaultRouter()
router.register("purchase-orders", PurchaseOrderViewSet, basename="purchaseorder")
router.register("receipts", GoodsReceiptViewSet, basename="goodsreceipt")

urlpatterns = [
    path("supplier-performance/", SupplierPerformanceView.as_view(), name="supplier-performance"),
    path("lead-time-history/", LeadTimeHistoryView.as_view(), name="lead-time-history"),
    path("", include(router.urls)),
]
