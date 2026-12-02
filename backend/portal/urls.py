from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import PortalNoticeViewSet, PortalOrderViewSet, PortalPerformanceView

router = DefaultRouter()
router.register("purchase-orders", PortalOrderViewSet, basename="portal-po")
router.register("notices", PortalNoticeViewSet, basename="portal-notice")

urlpatterns = [
    path("performance/", PortalPerformanceView.as_view(), name="portal-performance"),
    path("", include(router.urls)),
]
