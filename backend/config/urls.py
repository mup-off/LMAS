from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("masterdata.urls")),
    path("api/inventory/", include("inventory.urls")),
    path("api/ai/", include("ai_engine.urls")),
    path("api/alerts/", include("alerts.urls")),
    path("api/system/", include("system.urls")),
    path("api/inbound/", include("inbound.urls")),
    path("api/outbound/", include("outbound.urls")),
    path("api/replenishment/", include("replenishment.urls")),
    path("api/portal/", include("portal.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
