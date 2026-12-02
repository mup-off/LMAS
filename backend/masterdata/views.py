from django.db.models import Count, Q
from rest_framework import viewsets

from accounts.models import User
from accounts.permissions import AdminWrite, ReadAnyWriteRoles
from system.audit import AuditedViewSetMixin

from .models import Customer, Location, Product, Supplier, SupplierProduct, Warehouse
from .serializers import (
    CustomerSerializer, LocationSerializer, ProductSerializer, SupplierProductSerializer,
    SupplierSerializer, WarehouseSerializer,
)


class MasterDataViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    """Everyone can read master data; only the Admin can change it (changes are audited)."""

    permission_classes = [AdminWrite]


class ProductViewSet(MasterDataViewSet):
    queryset = Product.objects.annotate(
        supplier_count=Count("suppliers", filter=Q(suppliers__supplier__is_active=True), distinct=True),
        history_days=Count("demand_history", distinct=True),
    )
    serializer_class = ProductSerializer
    filterset_fields = ["category", "abc_class", "is_active"]
    search_fields = ["sku", "name", "category"]
    ordering_fields = ["sku", "name", "unit_cost", "category", "abc_class"]


Role = User.Role
# Everyone signed in can read master data (forms need it). Who may change it:
#   products, warehouses, customers: Admin; suppliers and their offers: Procurement Officer;
#   storage locations: Warehouse Staff.
ProcurementWrite = ReadAnyWriteRoles.of(Role.PROCUREMENT)
WarehouseWrite = ReadAnyWriteRoles.of(Role.STOREKEEPER)


class SupplierViewSet(MasterDataViewSet):
    permission_classes = [ProcurementWrite]
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    filterset_fields = ["is_active"]
    search_fields = ["code", "name"]


class SupplierProductViewSet(MasterDataViewSet):
    permission_classes = [ProcurementWrite]
    queryset = SupplierProduct.objects.select_related("supplier", "product")
    serializer_class = SupplierProductSerializer
    filterset_fields = ["supplier", "product", "is_preferred"]


class WarehouseViewSet(MasterDataViewSet):
    queryset = Warehouse.objects.all()
    serializer_class = WarehouseSerializer
    search_fields = ["code", "name"]


class LocationViewSet(MasterDataViewSet):
    permission_classes = [WarehouseWrite]
    queryset = Location.objects.select_related("warehouse")
    serializer_class = LocationSerializer
    filterset_fields = ["warehouse", "kind", "zone", "is_active"]
    search_fields = ["code"]


class CustomerViewSet(MasterDataViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    filterset_fields = ["is_active"]
    search_fields = ["code", "name"]
