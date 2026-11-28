from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("products", views.ProductViewSet)
router.register("suppliers", views.SupplierViewSet)
router.register("supplier-products", views.SupplierProductViewSet)
router.register("warehouses", views.WarehouseViewSet)
router.register("locations", views.LocationViewSet)
router.register("customers", views.CustomerViewSet)

urlpatterns = [path("", include(router.urls))]
