"use client";

import {
  Badge,
  Button,
  Card,
  Column,
  DataTable,
  Input,
  Modal,
  PaginationControls,
  SkeletonTable,
  Switch,
  useToast,
} from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { apiRequest } from "@/lib/api";
import { sanitizeNumericInput, stripDigits } from "@/lib/form-validation";
import { getErrorMessage, type Product } from "@/lib/types";
import { formatCurrency } from "@/lib/currency";
import { Boxes, PackagePlus, Search, Pencil, Archive } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";

export default function ProductsPage() {
  const { addToast } = useToast();
  const { hasPermission } = useWorkspaceAccess();
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const canManageCatalog = hasPermission("manage_catalog");
  const pageSize = 50;

  // Modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState({
    sku: "",
    name: "",
    category: "",
    unit: "pcs",
    selling_price: "0",
    reorder_level: "0",
    requires_serial_number: false,
  });

  // Delete Modal state
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [productToDelete, setProductToDelete] = useState<Product | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Search state
  const [searchQuery, setSearchQuery] = useState("");
  const debouncedSearch = useDebounce(searchQuery, 300);

  const loadProducts = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiRequest<Product[] | { count?: number; results: Product[] }>(
        `/products?page=${page}&page_size=${pageSize}&search=${encodeURIComponent(debouncedSearch.trim())}`,
      );
      const rows = Array.isArray(data) ? data : data.results ?? [];
      setProducts(rows);
      setTotalCount(Array.isArray(data) ? rows.length : data.count ?? rows.length);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [addToast, page, debouncedSearch]);

  useEffect(() => {
    void loadProducts();
  }, [loadProducts]);

  const openCreateModal = () => {
    setEditingId(null);
    setForm({
      sku: "",
      name: "",
      category: "",
      unit: "pcs",
      selling_price: "0",
      reorder_level: "0",
      requires_serial_number: false,
    });
    setModalOpen(true);
  };

  const openEditModal = (p: Product) => {
    setEditingId(p.id);
    setForm({
      sku: p.sku,
      name: p.name,
      category: p.category || "",
      unit: p.unit || "pcs",
      selling_price: p.selling_price.toString(),
      reorder_level: p.reorder_level?.toString() || "0",
      requires_serial_number: Boolean(p.requires_serial_number),
    });
    setModalOpen(true);
  };

  const [formErrors, setFormErrors] = useState<Record<string, string>>({});

  function validateForm(): boolean {
    const errors: Record<string, string> = {};
    if (!form.sku.trim()) errors.sku = "SKU is required";
    if (!form.name.trim()) errors.name = "Product name is required";
    if (!form.selling_price || Number(form.selling_price) < 0) errors.selling_price = "Price must be 0 or more";
    setFormErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function saveProduct() {
    if (!validateForm()) return;
    setSaving(true);
    try {
      if (editingId) {
        await apiRequest(`/products/${editingId}`, {
          method: "PATCH",
          body: form,
        });
        addToast("success", "Product updated successfully");
      } else {
        await apiRequest("/products", {
          method: "POST",
          body: form,
        });
        addToast("success", "Product created successfully");
      }
      setModalOpen(false);
      setFormErrors({});
      await loadProducts();
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void saveProduct();
  }

  const openDeleteModal = (p: Product) => {
    setProductToDelete(p);
    setDeleteModalOpen(true);
  };

  async function confirmDeleteProduct() {
    if (!productToDelete) return;
    setDeleting(true);
    try {
      await apiRequest(`/products/${productToDelete.id}`, { method: "DELETE" });
      addToast("success", "Product archived");
      setDeleteModalOpen(false);
      setProductToDelete(null);
      await loadProducts();
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setDeleting(false);
    }
  }

  const columns: Column<Product>[] = [
    {
      key: "sku",
      header: "SKU",
      sortable: true,
      render: (p) => (
        <span
          className="font-mono text-xs font-semibold px-2 py-1 rounded-[var(--radius-sm)]"
          style={{
            background: "var(--gray-100)",
            color: "var(--text-secondary)",
          }}
        >
          {p.sku}
        </span>
      ),
    },
    {
      key: "name",
      header: "Product Name",
      sortable: true,
      render: (p) => <span className="font-medium">{p.name}</span>,
    },
    {
      key: "category",
      header: "Category",
      sortable: true,
      render: (p) => p.category || "-",
    },
    {
      key: "selling_price",
      header: "Price",
      sortable: true,
      align: "right",
      render: (p) => formatCurrency(p.selling_price),
    },
    {
      key: "status",
      header: "Stock Status",
      sortable: false,
      render: (p) => {
        const onHand = Number(p.quantity_on_hand ?? 0);
        const reorder = Number(p.reorder_level ?? 0);

        if (onHand <= 0) {
          return <Badge variant="danger" pulse>Out of Stock</Badge>;
        }
        if (onHand <= reorder) {
          return <Badge variant="warning">Low Stock</Badge>;
        }
        return <Badge variant="success">Healthy</Badge>;
      },
    },
    {
      key: "quantity_on_hand",
      header: "On Hand",
      sortable: true,
      align: "right",
      render: (p) => (
        <span className="font-semibold">
          {p.quantity_on_hand ?? "0"} <span className="text-xs font-normal text-slate-500 ml-0.5">{p.unit}</span>
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (p) => (
        <div className="flex items-center justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openEditModal(p)}
            className="h-8 w-8 !p-0 text-slate-500 hover:text-[var(--primary-600)] hover:bg-[var(--primary-50)]"
            title="Edit product"
          >
            <Pencil size={15} />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openDeleteModal(p)}
            className="h-8 w-8 !p-0 text-slate-500 hover:text-[var(--warning-600)] hover:bg-[var(--warning-50)]"
            title="Deactivate product"
          >
            <Archive size={15} />
          </Button>
        </div>
      ),
    },
  ];

  const visibleColumns: Column<Product>[] = canManageCatalog
    ? columns
    : columns.filter((column) => column.key !== "actions");

  return (
    <div className="space-y-5 pb-10">
      <Card className="!p-1">
        {/* Header Actions */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 border-b border-[var(--border-subtle)]">
          <Input
            placeholder="Search products..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setPage(1);
            }}
            leadingIcon={<Search size={16} />}
            className="sm:max-w-xs"
          />

          {canManageCatalog ? (
            <Button onClick={openCreateModal} icon={<PackagePlus size={16} />}>
              New Product
            </Button>
          ) : (
            <Badge variant="default">Read only access</Badge>
          )}
        </div>

        {/* Data Table */}
        <div className="p-1">
          {loading ? (
            <div className="p-4">
              <SkeletonTable rows={6} />
            </div>
          ) : (
            <DataTable
              columns={visibleColumns}
              data={products}
              rowKey={(p) => p.id}
              emptyIcon={<Boxes size={32} />}
              emptyTitle="No products found"
              emptyMessage={
                searchQuery
                  ? "No products match your search query."
                  : "Your catalog is empty. Add your first product to get started."
              }
            />
          )}
        </div>
        <PaginationControls
          page={page}
          pageSize={pageSize}
          totalCount={totalCount}
          loading={loading}
          onPageChange={setPage}
        />
      </Card>

      {/* ── Create/Edit Modal ── */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingId ? "Edit Product" : "Add New Product"}
        subtitle={editingId ? "Modify product details and pricing." : "Create a new SKU in your master catalog."}
        size="lg"
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => setModalOpen(false)}
              disabled={saving}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={saveProduct}
              loading={saving}
              disabled={!form.sku.trim() || !form.name.trim()}
            >
              {editingId ? "Update Product" : "Save Product"}
            </Button>
          </>
        }
      >
        <form
          id="product-form"
          className="grid gap-6 sm:grid-cols-2"
          onSubmit={handleSubmit}
        >
          <Input
            label="SKU"
            id="sku"
            placeholder="e.g. PRD-001"
            value={form.sku}
            onChange={(e) => { setForm({ ...form, sku: e.target.value }); setFormErrors((prev) => ({ ...prev, sku: "" })); }}
            required
            disabled={!!editingId}
            error={formErrors.sku}
          />
          <Input
            label="Product Name"
            id="name"
            placeholder="e.g. Wireless Mouse"
            value={form.name}
            onChange={(e) => { setForm({ ...form, name: e.target.value }); setFormErrors((prev) => ({ ...prev, name: "" })); }}
            required
            error={formErrors.name}
          />
          <Input
            label="Category"
            id="category"
            placeholder="e.g. Electronics"
            value={form.category}
            onChange={(e) => setForm({ ...form, category: stripDigits(e.target.value) })}
          />
          <Input
            label="Unit of Measure"
            id="unit"
            placeholder="pcs, kg, box"
            value={form.unit}
            onChange={(e) => setForm({ ...form, unit: stripDigits(e.target.value) })}
          />
          <Input
            label="Selling Price ($)"
            id="selling_price"
            type="text"
            step="0.01"
            min="0"
            value={form.selling_price}
            inputMode="decimal"
            onChange={(e) => {
              setForm({
                ...form,
                selling_price: sanitizeNumericInput(e.target.value, { allowDecimal: true }),
              });
              setFormErrors((prev) => ({ ...prev, selling_price: "" }));
            }}
            required
            error={formErrors.selling_price}
          />
          <Input
            label="Reorder Level"
            id="reorder_level"
            type="text"
            min="0"
            helperText="Trigger AI low-stock alert when below this"
            value={form.reorder_level}
            inputMode="decimal"
            onChange={(e) =>
              setForm({
                ...form,
                reorder_level: sanitizeNumericInput(e.target.value, { allowDecimal: true }),
              })
            }
            required
          />
          <div className="sm:col-span-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] p-4">
            <Switch
              checked={form.requires_serial_number}
              onChange={(checked) => setForm({ ...form, requires_serial_number: checked })}
              label="Requires serial numbers"
              description="Require one serial number for each unit sold or returned."
            />
          </div>
        </form>
      </Modal>

      {/* ── Deactivate Confirmation Modal ── */}
      <Modal
        open={deleteModalOpen}
        onClose={() => !deleting && setDeleteModalOpen(false)}
        title="Deactivate Product"
        subtitle="Deactivated products can no longer be sold, but remain in reports and history."
        size="sm"
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => setDeleteModalOpen(false)}
              disabled={deleting}
            >
              Cancel
            </Button>
            <Button
              variant="warning"
              onClick={confirmDeleteProduct}
              loading={deleting}
            >
              Deactivate Product
            </Button>
          </>
        }
      >
        <div className="py-2">
          <p style={{ color: "var(--text-secondary)" }}>
            Deactivate <strong style={{ color: "var(--text-primary)" }}>{productToDelete?.name}</strong> (SKU: {productToDelete?.sku})? This will hide it from the catalog but preserve all sales and inventory history.
          </p>
        </div>
      </Modal>
    </div>
  );
}
