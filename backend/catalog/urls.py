from django.urls import path, re_path

from .views import (
    ProductCSVImportView,
    ProductSKUSuggestionView,
    ProductViewSet,
    SupplierViewSet,
)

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
    path("products/suggest-sku", ProductSKUSuggestionView.as_view(), name="products-suggest-sku"),
    re_path(r"^products/?$", product_list, name="products-list"),
    re_path(r"^products/(?P<pk>[^/.]+)/?$", product_detail, name="products-detail"),
    re_path(r"^suppliers/?$", supplier_list, name="suppliers-list"),
    re_path(r"^suppliers/(?P<pk>[^/.]+)/?$", supplier_detail, name="suppliers-detail"),
]
