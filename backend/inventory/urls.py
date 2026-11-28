from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AdjustmentRequestViewSet, LotViewSet, StockMovementViewSet, StockView

router = DefaultRouter()
router.register("lots", LotViewSet)
router.register("movements", StockMovementViewSet)
router.register("adjustments", AdjustmentRequestViewSet, basename="adjustmentrequest")

urlpatterns = [
    path("stock/", StockView.as_view(), name="stock"),
    path("", include(router.urls)),
]
