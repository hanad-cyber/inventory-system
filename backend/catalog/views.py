import csv
import io

from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import RequirePermission
from .models import Product, Supplier
from .serializers import ProductSerializer, SupplierSerializer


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

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        product = self.get_object()
        from accounts.models import UserRole
        from django.db.models.deletion import ProtectedError
        from rest_framework.exceptions import ValidationError

        if request.user.role == UserRole.ADMIN:
            try:
                product.delete()
            except ProtectedError:
                product.is_active = False
                product.save(update_fields=["is_active", "updated_at"])
                raise ValidationError({
                    "detail": "This product has transaction history (sales, purchases, or counts) and cannot be permanently deleted. It has been deactivated instead."
                })
        else:
            product.is_active = False
            product.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class SupplierViewSet(CatalogPermissionMixin, viewsets.ModelViewSet):
    queryset = Supplier.objects.all().order_by("name")
    serializer_class = SupplierSerializer
    permission_classes = [RequirePermission]
    search_fields = ["name", "email", "phone"]
    ordering_fields = ["name", "created_at"]

    def destroy(self, request, *args, **kwargs):
        from accounts.models import UserRole
        if request.user.role != UserRole.ADMIN:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only Administrators can delete Suppliers.")
        return super().destroy(request, *args, **kwargs)


class ProductCSVImportView(APIView):
    permission_classes = [RequirePermission]
    required_permission = "manage_catalog"

    def post(self, request):
        upload = request.FILES.get("file")
        commit = str(request.data.get("commit", "false")).lower() == "true"
        if upload is None:
            return Response({"detail": "Missing CSV file in 'file' form field."}, status=status.HTTP_400_BAD_REQUEST)

        raw = upload.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(raw))
        required_columns = {"sku", "name", "unit", "selling_price"}
        if not required_columns.issubset(set(reader.fieldnames or [])):
            return Response(
                {"detail": f"CSV must include columns: {sorted(required_columns)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created = 0
        updated = 0
        errors = []

        for i, row in enumerate(reader, start=2):
            sku = (row.get("sku") or "").strip()
            name = (row.get("name") or "").strip()
            if not sku or not name:
                errors.append({"row": i, "error": "sku and name are required"})
                continue

            try:
                selling_price = row.get("selling_price") or "0"
                payload = {
                    "name": name,
                    "category": (row.get("category") or "").strip(),
                    "unit": (row.get("unit") or "pcs").strip(),
                    "reorder_level": row.get("reorder_level") or 0,
                    "selling_price": selling_price,
                    "is_active": str(row.get("is_active", "true")).lower() != "false",
                }
                product = Product.objects.filter(sku=sku).first()
                if commit:
                    if product:
                        for field, value in payload.items():
                            setattr(product, field, value)
                        product.save()
                        updated += 1
                    else:
                        Product.objects.create(sku=sku, **payload)
                        created += 1
                else:
                    if product:
                        updated += 1
                    else:
                        created += 1
            except Exception as exc:
                errors.append({"row": i, "error": str(exc)})

        return Response(
            {
                "mode": "commit" if commit else "preview",
                "created": created,
                "updated": updated,
                "errors": errors,
            },
            status=status.HTTP_200_OK,
        )
