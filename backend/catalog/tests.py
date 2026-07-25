from decimal import Decimal

from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from .models import Product, Supplier


class CatalogPermissionTests(APITestCase):
    def setUp(self):
        self.clerk = User.objects.create_user(
            email="clerk@example.com",
            username="clerk",
            password="StrongPass123!",
            role=UserRole.CLERK,
        )
        self.manager = User.objects.create_user(
            email="manager@example.com",
            username="manager",
            password="StrongPass123!",
            role=UserRole.MANAGER,
        )
        self.cashier = User.objects.create_user(
            email="cashier@example.com",
            username="cashier",
            password="StrongPass123!",
            role=UserRole.CASHIER,
        )
        self.product = Product.objects.create(
            sku="SKU-001",
            name="Demo Product",
            unit="pcs",
            selling_price=Decimal("10.00"),
            avg_cost=Decimal("6.25"),
        )
        self.supplier = Supplier.objects.create(name="Demo Supplier")

    def test_clerk_can_read_but_cannot_write_products(self):
        self.client.force_authenticate(self.clerk)

        list_response = self.client.get("/api/v1/products/")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)

        create_response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "SKU-002",
                "name": "Second Product",
                "unit": "pcs",
                "selling_price": "12.50",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)

        patch_response = self.client.patch(
            f"/api/v1/products/{self.product.id}/",
            {"name": "Changed Product"},
            format="json",
        )
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

        delete_response = self.client.delete(f"/api/v1/products/{self.product.id}/")
        self.assertEqual(delete_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_clerk_can_read_but_cannot_write_suppliers(self):
        self.client.force_authenticate(self.clerk)

        list_response = self.client.get("/api/v1/suppliers/")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)

        create_response = self.client.post(
            "/api/v1/suppliers/",
            {
                "name": "Second Supplier",
                "phone": "123456789",
                "email": "supplier2@example.com",
                "address": "Main Road",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)

        patch_response = self.client.patch(
            f"/api/v1/suppliers/{self.supplier.id}/",
            {"name": "Changed Supplier"},
            format="json",
        )
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

        delete_response = self.client.delete(f"/api/v1/suppliers/{self.supplier.id}/")
        self.assertEqual(delete_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_manager_can_create_catalog_records(self):
        self.client.force_authenticate(self.manager)

        product_response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "SKU-003",
                "name": "Manager Product",
                "unit": "pcs",
                "selling_price": "15.00",
            },
            format="json",
        )
        self.assertEqual(product_response.status_code, status.HTTP_201_CREATED)

        supplier_response = self.client.post(
            "/api/v1/suppliers/",
            {
                "name": "Manager Supplier",
                "phone": "222333444",
                "email": "supplier3@example.com",
                "address": "Warehouse District",
            },
            format="json",
        )
        self.assertEqual(supplier_response.status_code, status.HTTP_201_CREATED)

    def test_manager_can_configure_serial_number_requirement(self):
        self.client.force_authenticate(self.manager)

        create_response = self.client.post(
            "/api/v1/products/",
            {
                "sku": "SER-001",
                "name": "Serialized Product",
                "unit": "pcs",
                "selling_price": "99.00",
                "requires_serial_number": True,
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(create_response.data["requires_serial_number"])

        product_id = create_response.data["id"]
        patch_response = self.client.patch(
            f"/api/v1/products/{product_id}/",
            {"requires_serial_number": False},
            format="json",
        )
        self.assertEqual(patch_response.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_response.data["requires_serial_number"])

    def test_cashier_catalog_response_does_not_expose_average_cost(self):
        self.client.force_authenticate(self.cashier)

        response = self.client.get("/api/v1/products/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertNotIn("avg_cost", results[0])

    def test_manager_catalog_response_includes_average_cost(self):
        self.client.force_authenticate(self.manager)

        response = self.client.get("/api/v1/products/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data["results"] if isinstance(response.data, dict) else response.data
        self.assertEqual(results[0]["avg_cost"], "6.25")
