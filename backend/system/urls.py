from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AuditLogViewSet, SystemSettingsView

router = DefaultRouter()
router.register("audit-logs", AuditLogViewSet)

urlpatterns = [
    path("settings/", SystemSettingsView.as_view(), name="system-settings"),
    path("", include(router.urls)),
]
