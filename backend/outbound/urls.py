from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import PickListViewSet, SalesOrderViewSet, ShipmentViewSet

router = DefaultRouter()
router.register("sales-orders", SalesOrderViewSet, basename="salesorder")
router.register("pick-lists", PickListViewSet, basename="picklist")
router.register("shipments", ShipmentViewSet, basename="shipment")

urlpatterns = [path("", include(router.urls))]
