import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class SaleStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_PAYMENT = "pending_payment", "Pending Payment"
    PAID = "paid", "Paid"
    VOIDED = "voided", "Voided"
    REFUNDED = "refunded", "Refunded"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    CARD = "card", "Card"
    MOBILE_MONEY = "mobile_money", "Mobile Money"


class PaymentStatus(models.TextChoices):
    RECORDED = "recorded", "Recorded"
    CONFIRMED = "confirmed", "Confirmed"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class ReturnStatus(models.TextChoices):
    COMPLETED = "completed", "Completed"


class ReturnExchangeRequestStatus(models.TextChoices):
    PENDING = "pending", "Pending Manager Approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    COMPLETED = "completed", "Completed"


class Sale(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt_no = models.CharField(max_length=30, unique=True)
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales")
    status = models.CharField(max_length=20, choices=SaleStatus.choices, default=SaleStatus.DRAFT)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_reason = models.CharField(max_length=255, blank=True)
    discount_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approved_sale_discounts",
        blank=True,
        null=True,
    )
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    customer_phone = models.CharField(max_length=32, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=128, blank=True, null=True, unique=True)
    forced_offline_sync = models.BooleanField(default=False, help_text="True if sale bypassed stock validation during offline sync")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["receipt_no"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["cashier", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(subtotal__gte=0), name="sale_subtotal_non_negative"),
            models.CheckConstraint(condition=Q(tax__gte=0), name="sale_tax_non_negative"),
            models.CheckConstraint(condition=Q(discount__gte=0), name="sale_discount_non_negative"),
            models.CheckConstraint(condition=Q(total__gte=0), name="sale_total_non_negative"),
            models.CheckConstraint(condition=Q(paid_total__gte=0), name="sale_paid_total_non_negative"),
        ]


class DiscountApproval(models.Model):
    """A one-time manager approval for a specific cashier cart.

    The approval is deliberately bound to the cashier, catalog prices, quantities,
    tax amount, and a short expiry.  A copied approval ID therefore cannot be used
    for a different sale or replayed after it is consumed.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="discount_approvals_requested",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="discount_approvals_granted",
    )
    cart_fingerprint = models.CharField(max_length=64)
    approved_subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=255)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(blank=True, null=True)
    sale = models.OneToOneField(
        "Sale",
        on_delete=models.PROTECT,
        related_name="discount_approval",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["cashier", "expires_at"], name="pos_discapp_cashier_exp_idx"),
            models.Index(fields=["approved_by", "created_at"], name="pos_discapp_mgr_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(approved_subtotal__gt=0), name="discountapproval_subtotal_positive"),
            models.CheckConstraint(condition=Q(tax_amount__gte=0), name="discountapproval_tax_non_negative"),
            models.CheckConstraint(condition=Q(discount_amount__gt=0), name="discountapproval_amount_positive"),
        ]


class DiscountRequestStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    EXPIRED = "expired", "Expired"
    CANCELLED = "cancelled", "Cancelled"
    APPLIED = "applied", "Applied"


class DiscountApprovalRequest(models.Model):
    """A cashier's request for a discount on one exact POS cart.

    The approval action is deliberately not present here.  A later manager/admin
    workflow can safely review this record without ever exposing credentials at
    the cashier terminal.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="discount_requests",
    )
    pos_session = models.ForeignKey(
        "accounts.PosSession",
        on_delete=models.PROTECT,
        related_name="discount_requests",
    )
    cart_fingerprint = models.CharField(max_length=64)
    cart_subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    requested_discount = models.DecimalField(max_digits=12, decimal_places=2)
    final_total = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=255)
    status = models.CharField(
        max_length=20,
        choices=DiscountRequestStatus.choices,
        default=DiscountRequestStatus.PENDING,
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviewed_discount_requests",
        blank=True,
        null=True,
    )
    reviewed_at = models.DateTimeField(blank=True, null=True)
    rejection_reason = models.CharField(max_length=255, blank=True)
    applied_at = models.DateTimeField(blank=True, null=True)
    sale = models.OneToOneField(
        "Sale",
        on_delete=models.PROTECT,
        related_name="discount_request",
        blank=True,
        null=True,
    )

    class Meta:
        ordering = ["-requested_at"]
        indexes = [
            models.Index(fields=["cashier", "status", "expires_at"], name="pos_discreq_cashier_status_idx"),
            models.Index(fields=["status", "requested_at"], name="pos_dreq_status_req_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(cart_subtotal__gt=0), name="discreq_subtotal_positive"),
            models.CheckConstraint(condition=Q(requested_discount__gt=0), name="discreq_amount_positive"),
            models.CheckConstraint(condition=Q(final_total__gte=0), name="discreq_final_non_negative"),
            models.UniqueConstraint(
                fields=["cashier", "pos_session", "cart_fingerprint"],
                condition=Q(status=DiscountRequestStatus.PENDING),
                name="pos_discreq_unique_pending_cart",
            ),
        ]


class SaleItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    qty = models.DecimalField(max_digits=12, decimal_places=2)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)
    serial_numbers = models.JSONField(default=list, blank=True)

    def clean(self):
        if self.qty <= 0:
            raise ValidationError("Quantity must be greater than zero")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(qty__gt=0), name="saleitem_qty_positive"),
            models.CheckConstraint(condition=Q(line_total__gte=0), name="saleitem_line_total_non_negative"),
        ]


class Payment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.CONFIRMED)
    provider_ref = models.CharField(max_length=120, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["method", "created_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive"),
        ]


class Return(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="processed_returns")
    reason = models.CharField(max_length=255)
    refund_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=ReturnStatus.choices, default=ReturnStatus.COMPLETED)
    condition = models.CharField(max_length=32, default="sellable")
    restocked = models.BooleanField(default=True)
    receipt_confirmed = models.BooleanField(default=True)
    exchange_sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="exchange_returns", blank=True, null=True)
    customer_difference = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="approved_returns", blank=True, null=True)
    approved_at = models.DateTimeField(blank=True, null=True)
    approval_reason = models.CharField(max_length=255, blank=True)
    exception_reason = models.CharField(max_length=255, blank=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    idempotency_key = models.CharField(max_length=128, blank=True, null=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["cashier", "created_at"]),
            models.Index(fields=["sale", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(refund_total__gte=0), name="return_refund_total_non_negative"),
        ]


class ReturnItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    return_record = models.ForeignKey(Return, on_delete=models.CASCADE, related_name="items")
    sale_item = models.ForeignKey(SaleItem, on_delete=models.PROTECT)
    qty = models.DecimalField(max_digits=12, decimal_places=2)
    line_refund = models.DecimalField(max_digits=12, decimal_places=2)
    serial_numbers = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(qty__gt=0), name="returnitem_qty_positive"),
            models.CheckConstraint(condition=Q(line_refund__gte=0), name="returnitem_line_refund_non_negative"),
        ]


class ReturnExchangeRequest(models.Model):
    """A reviewed, immutable-in-practice snapshot of a risky return or exchange."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="return_exchange_requests")
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="return_exchange_requests")
    reason = models.CharField(max_length=255)
    condition = models.CharField(max_length=32)
    receipt_confirmed = models.BooleanField(default=True)
    returned_items = models.JSONField(default=list)
    replacement_items = models.JSONField(default=list)
    return_credit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    replacement_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    customer_difference = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=ReturnExchangeRequestStatus.choices, default=ReturnExchangeRequestStatus.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviewed_return_exchange_requests", blank=True, null=True)
    reviewed_at = models.DateTimeField(blank=True, null=True)
    rejection_reason = models.CharField(max_length=255, blank=True)
    completed_return = models.OneToOneField(Return, on_delete=models.PROTECT, related_name="approval_request", blank=True, null=True)
    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [
            models.Index(fields=["status", "requested_at"], name="pos_retx_status_idx"),
            models.Index(fields=["cashier", "requested_at"], name="pos_retx_cashier_idx"),
        ]


class CashierShift(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="shifts")
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(blank=True, null=True)
    opening_float = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    expected_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    counted_total = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    variance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        indexes = [models.Index(fields=["cashier", "opened_at"])]


class IdempotencyKey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=128)
    scope = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["scope", "created_at"])]
        constraints = [
            models.UniqueConstraint(fields=["scope", "key"], name="idempotencykey_scope_key_unique"),
        ]
