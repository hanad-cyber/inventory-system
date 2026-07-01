import os
import django
import requests
import json

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from accounts.models import User, UserRole
from rest_framework.test import APIClient

client = APIClient()

# Get a manager
manager = User.objects.filter(role=UserRole.MANAGER).first()
print(f"Testing with Manager: {manager.email}")
client.force_authenticate(user=manager)

# Test Purchase Orders
res = client.get('/api/v1/purchase-orders')
print("Purchase Orders GET:", res.status_code, res.data if res.status_code != 200 else "OK")

# Test Suppliers
res = client.get('/api/v1/suppliers')
print("Suppliers GET:", res.status_code, res.data if res.status_code != 200 else "OK")

# Test Products
res = client.get('/api/v1/products')
print("Products GET:", res.status_code, res.data if res.status_code != 200 else "OK")

# Get a clerk
clerk = User.objects.filter(role=UserRole.CLERK).first()
print(f"Testing with Clerk: {clerk.email}")
client.force_authenticate(user=clerk)
res = client.get('/api/v1/purchase-orders')
print("Purchase Orders GET:", res.status_code, res.data if res.status_code != 200 else "OK")

