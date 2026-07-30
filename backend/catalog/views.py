from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import RequirePermission
from .models import Product, Supplier
from .product_import import ProductCSVError, parse_product_csv, validate_import_rows
from .serializers import ProductSerializer, SupplierSerializer
from .sku import suggest_sku


class CatalogPermissionMixin:
    read_permission = "view_catalog"
    write_permission = "manage_catalog"

    def get_permissions(self):
        if self.action in {"create", "update", "partial_update", "destroy"}:
            self.required_permission = self.write_permission
        else:
            self.required_permission = self.read_permission
        return super().get_permissions()


class ProductViewSet(CatalogPermissionMixin, viewsets.ModelViewSet):
    queryset = Product.objects.select_related("inventory_balance").all().order_by("name")
    serializer_class = ProductSerializer
    permission_classes = [RequirePermission]
    search_fields = ["sku", "name", "category"]
    ordering_fields = ["name", "sku", "created_at"]

    def get_queryset(self):
        queryset = super().get_queryset()
        include_inactive = (
            self.request.query_params.get("include_inactive", "").casefold()
            in {"1", "true", "yes"}
        )
        if self.action == "list" and not include_inactive:
            queryset = queryset.filter(is_active=True)
        return queryset

    def destroy(self, request, *args, **kwargs):
        product = self.get_object()
        if product.is_active:
            product.is_active = False
            product.save(update_fields=["is_active", "updated_at"])
        return Response(
            {"detail": "Product archived successfully."},
            status=status.HTTP_200_OK,
        )


class SupplierViewSet(CatalogPermissionMixin, viewsets.ModelViewSet):
    queryset = Supplier.objects.all().order_by("name")
    serializer_class = SupplierSerializer
    permission_classes = [RequirePermission]
    search_fields = ["name", "email", "phone"]
    ordering_fields = ["name", "created_at"]

    def get_queryset(self):
        queryset = super().get_queryset()
        include_inactive = (
            self.request.query_params.get("include_inactive", "").casefold()
            in {"1", "true", "yes"}
        )
        if self.action == "list" and not include_inactive:
            queryset = queryset.filter(is_active=True)
        return queryset

    def destroy(self, request, *args, **kwargs):
        from accounts.models import UserRole
        if request.user.role != UserRole.ADMIN:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only Administrators can delete Suppliers.")
        supplier = self.get_object()
        if supplier.is_active:
            supplier.is_active = False
            supplier.save(update_fields=["is_active", "updated_at"])
        return Response(
            {"detail": "Supplier archived successfully."},
            status=status.HTTP_200_OK,
        )


class ProductCSVImportView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_catalog"

    def post(self, request):
        mode = str(request.data.get("mode", "preview")).casefold()
        try:
            if request.FILES.get("file") is not None:
                rows = parse_product_csv(request.FILES["file"])
            else:
                rows = request.data.get("rows")
            validation = validate_import_rows(rows)
        except ProductCSVError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if mode != "commit":
            return Response({"mode": "preview", **validation})

        if validation["has_errors"]:
            return Response(
                {
                    "detail": "Import has validation errors. No products were saved.",
                    "mode": "commit",
                    **validation,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                for row in validation["rows"]:
                    serializer = ProductSerializer(
                        data={
                            "sku": row["sku"],
                            "name": row["product_name"],
                            "category": row["category"],
                            "unit": "pcs",
                            "reorder_level": row["low_stock_alert"],
                            "selling_price": row["selling_price"],
                            "requires_serial_number": False,
                        },
                        context={"request": request},
                    )
                    serializer.is_valid(raise_exception=True)
                    serializer.save()
        except Exception:
            return Response(
                {"detail": "Import could not be completed. No products were saved."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        imported_count = len(validation["rows"])
        return Response(
            {
                "mode": "commit",
                "imported": imported_count,
                "detail": (
                    f"{imported_count} products imported successfully. "
                    "Current stock: 0."
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class ProductSKUSuggestionView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_catalog"

    def post(self, request):
        name = str(request.data.get("name", "")).strip()
        if not name:
            return Response({"sku": "", "available": True})

        sku = suggest_sku(name)
        available = bool(sku) and not Product.objects.filter(sku__iexact=sku).exists()
        return Response(
            {
                "sku": sku,
                "available": available,
                "error": None if available else f"SKU {sku} already exists.",
            }
        )
