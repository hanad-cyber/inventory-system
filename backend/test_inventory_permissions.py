def main():
    import os

    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

    from accounts.models import User, UserRole
    from rest_framework.test import APIClient

    client = APIClient()

    manager = User.objects.filter(role=UserRole.MANAGER).first()
    if manager is None:
        raise SystemExit("No manager user found. Run seed_demo first.")

    print(f"Testing with Manager: {manager.email}")
    client.force_authenticate(user=manager)

    for label, path in [
        ("Purchase Orders GET", "/api/v1/purchase-orders"),
        ("Suppliers GET", "/api/v1/suppliers"),
        ("Products GET", "/api/v1/products"),
    ]:
        res = client.get(path)
        print(label, res.status_code, res.data if res.status_code != 200 else "OK")

    clerk = User.objects.filter(role=UserRole.CLERK).first()
    if clerk is None:
        raise SystemExit("No clerk user found. Run seed_demo first.")

    print(f"Testing with Clerk: {clerk.email}")
    client.force_authenticate(user=clerk)
    res = client.get("/api/v1/purchase-orders")
    print("Purchase Orders GET:", res.status_code, res.data if res.status_code != 200 else "OK")


if __name__ == "__main__":
    main()
