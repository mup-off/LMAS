from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("models", views.ModelVersionViewSet)
router.register("demand-history", views.DemandHistoryViewSet)
router.register("forecasts", views.ForecastViewSet)
router.register("lead-time-estimates", views.LeadTimeEstimateViewSet)
router.register("risk-predictions", views.RiskPredictionViewSet)
router.register("reorder-policies", views.ReorderPolicyViewSet)

urlpatterns = [
    path("predict/<str:model>/", views.PredictView.as_view(), name="ai-predict"),
    path("assess/", views.AssessView.as_view(), name="ai-assess"),
    path("overview/", views.OverviewView.as_view(), name="ai-overview"),
    path("known-products/", views.KnownProductsView.as_view(), name="ai-known-products"),
    path("", include(router.urls)),
]
