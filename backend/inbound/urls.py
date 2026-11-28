from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import GoodsReceiptViewSet, PurchaseOrderViewSet

router = DefaultRouter()
router.register("purchase-orders", PurchaseOrderViewSet, basename="purchaseorder")
router.register("receipts", GoodsReceiptViewSet)

urlpatterns = [path("", include(router.urls))]
