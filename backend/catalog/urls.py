from django.urls import path, re_path

from .views import ProductCSVImportView, ProductViewSet, SupplierViewSet

product_list = ProductViewSet.as_view({"get": "list", "post": "create"})
product_detail = ProductViewSet.as_view(
    {"get": "retrieve", "put": "update", "patch": "partial_update", "delete": "destroy"}
)
supplier_list = SupplierViewSet.as_view({"get": "list", "post": "create"})
supplier_detail = SupplierViewSet.as_view(
    {"get": "retrieve", "put": "update", "patch": "partial_update", "delete": "destroy"}
)

urlpatterns = [
    path("import/products-csv", ProductCSVImportView.as_view(), name="import-products-csv"),
    re_path(r"^products/?$", product_list, name="products-list"),
    re_path(r"^products/(?P<pk>[^/.]+)/?$", product_detail, name="products-detail"),
    re_path(r"^suppliers/?$", supplier_list, name="suppliers-list"),
    re_path(r"^suppliers/(?P<pk>[^/.]+)/?$", supplier_detail, name="suppliers-detail"),
]
