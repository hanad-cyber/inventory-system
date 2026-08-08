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
  useToast,
} from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { apiRequest } from "@/lib/api";
import { sanitizeNumericInput } from "@/lib/form-validation";
import { getErrorMessage, type Product } from "@/lib/types";
import { formatCurrency } from "@/lib/currency";
import { inspectProductCSV, PRODUCT_CSV_COLUMNS } from "@/lib/product-csv";
import {
  AlertTriangle,
  Archive,
  Boxes,
  CheckCircle2,
  PackagePlus,
  Pencil,
  Search,
  Upload,
} from "lucide-react";
import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";
import { hasUnsavedChanges, UNSAVED_CHANGES_MESSAGE } from "@/lib/unsaved-changes";
import { useRouter } from "next/navigation";

type ProductImportRow = {
  row_number: number;
  product_name: string;
  sku: string;
  sku_generated: boolean;
  category: string;
  selling_price: string;
  low_stock_alert: string;
  errors: string[];
  warnings: string[];
  status: "valid" | "warning" | "error";
};

type ProductImportPreview = {
  mode: "preview";
  rows: ProductImportRow[];
  valid_count: number;
  has_errors: boolean;
};

type ProductImportResult = {
  mode: "commit";
  imported: number;
  detail: string;
};

type SKUSuggestion = {
  sku: string;
  available: boolean;
  error?: string | null;
};

export default function ProductsPage() {
  const router = useRouter();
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
  const [skuManuallyEdited, setSkuManuallyEdited] = useState(false);
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [createdProductName, setCreatedProductName] = useState<string | null>(null);
  const [form, setForm] = useState({
    sku: "",
    name: "",
    category: "",
    selling_price: "0",
    reorder_level: "0",
  });
  const initialFormRef = useRef(form);

  // CSV import state
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [selectedCSVFile, setSelectedCSVFile] = useState<File | null>(null);
  const [importPreview, setImportPreview] = useState<ProductImportPreview | null>(null);
  const [importBusy, setImportBusy] = useState(false);
  const [importError, setImportError] = useState("");
  const [selectedCSVProductCount, setSelectedCSVProductCount] = useState(0);
  const csvInputRef = useRef<HTMLInputElement>(null);
  const importSubmissionRef = useRef(false);

  // Delete Modal state
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [productToDelete, setProductToDelete] = useState<Product | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Search state
  const [searchQuery, setSearchQuery] = useState("");
  const debouncedSearch = useDebounce(searchQuery, 300);
  const debouncedProductName = useDebounce(form.name, 350);

  const loadProducts = useCallback(async (overrides?: { page?: number; search?: string }) => {
    setLoading(true);
    try {
      const requestedPage = overrides?.page ?? page;
      const requestedSearch = overrides?.search ?? debouncedSearch.trim();
      const data = await apiRequest<Product[] | { count?: number; results: Product[] }>(
        `/products?page=${requestedPage}&page_size=${pageSize}&search=${encodeURIComponent(requestedSearch)}`,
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

  useEffect(() => {
    if (
      !modalOpen ||
      editingId ||
      skuManuallyEdited ||
      !debouncedProductName.trim()
    ) {
      return;
    }

    let active = true;
    void apiRequest<SKUSuggestion>("/products/suggest-sku", {
      method: "POST",
      body: { name: debouncedProductName },
    })
      .then((result) => {
        if (!active) return;
        setForm((current) => ({ ...current, sku: result.sku }));
        setFormErrors((current) => ({
          ...current,
          sku: result.available ? "" : result.error || "This SKU already exists.",
        }));
      })
      .catch(() => {
        // Saving still performs authoritative backend validation.
      });

    return () => {
      active = false;
    };
  }, [debouncedProductName, editingId, modalOpen, skuManuallyEdited]);

  const openCreateModal = () => {
    setEditingId(null);
    setForm({
      sku: "",
      name: "",
      category: "",
      selling_price: "0",
      reorder_level: "0",
    });
    initialFormRef.current = { sku: "", name: "", category: "", selling_price: "0", reorder_level: "0" };
    setSkuManuallyEdited(false);
    setFormErrors({});
    setModalOpen(true);
  };

  const openEditModal = (p: Product) => {
    setEditingId(p.id);
    setForm({
      sku: p.sku,
      name: p.name,
      category: p.category || "",
      selling_price: p.selling_price.toString(),
      reorder_level: p.reorder_level?.toString() || "0",
    });
    initialFormRef.current = { sku: p.sku, name: p.name, category: p.category || "", selling_price: p.selling_price.toString(), reorder_level: p.reorder_level?.toString() || "0" };
    setSkuManuallyEdited(true);
    setFormErrors({});
    setModalOpen(true);
  };

  function validateForm(): boolean {
    const errors: Record<string, string> = {};
    if (!form.sku.trim()) errors.sku = "SKU is required.";
    if (!form.name.trim()) errors.name = "Product Name is required.";
    if (!form.selling_price || Number(form.selling_price) < 0) {
      errors.selling_price = "Selling Price must be zero or greater.";
    }
    if (
      form.reorder_level === "" ||
      !Number.isInteger(Number(form.reorder_level)) ||
      Number(form.reorder_level) < 0
    ) {
      errors.reorder_level = "Low-Stock Alert must be a whole number of zero or greater.";
    }
    setFormErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function saveProduct() {
    if (!validateForm()) return;
    setSaving(true);
    try {
      const payload: Record<string, string> = {
        name: form.name,
        category: form.category,
        selling_price: form.selling_price,
        reorder_level: form.reorder_level,
      };
      if (!editingId) {
        payload.sku = form.sku;
      }
      if (editingId) {
        await apiRequest<Product>(`/products/${editingId}`, {
          method: "PATCH",
          body: payload,
        });
        addToast("success", "Product updated successfully");
      } else {
        const created = await apiRequest<Product>("/products", {
          method: "POST",
          body: payload,
        });
        const successMessage = `${created.name} created successfully. Current stock: 0.`;
        addToast("success", successMessage);
        setCreatedProductName(created.name);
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

  function closeProductModal() {
    if (saving) return;
    if (hasUnsavedChanges(form, initialFormRef.current) && !window.confirm(UNSAVED_CHANGES_MESSAGE)) return;
    setModalOpen(false);
  }

  function resetImportDialog() {
    setSelectedCSVFile(null);
    setSelectedCSVProductCount(0);
    setImportPreview(null);
    setImportError("");
    if (csvInputRef.current) csvInputRef.current.value = "";
  }

  function openImportDialog() {
    resetImportDialog();
    setImportModalOpen(true);
  }

  function closeImportDialog() {
    if (importBusy) return;
    setImportModalOpen(false);
    resetImportDialog();
  }

  async function handleCSVFileChange(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = event.target.files?.[0] ?? null;
    setSelectedCSVFile(null);
    setSelectedCSVProductCount(0);
    setImportPreview(null);
    setImportError("");

    if (!file) {
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setImportError("Choose a CSV file.");
      input.value = "";
      return;
    }
    if (file.size === 0) {
      setImportError("CSV file is empty.");
      input.value = "";
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      setImportError("CSV file must be 2 MB or smaller.");
      input.value = "";
      return;
    }
    try {
      const metadata = inspectProductCSV(await file.text());
      setSelectedCSVFile(file);
      setSelectedCSVProductCount(metadata.productCount);
    } catch (error) {
      setImportError(getErrorMessage(error));
      input.value = "";
    }
  }

  async function previewCSVFile() {
    if (!selectedCSVFile) {
      setImportError("Choose a CSV file first.");
      return;
    }

    setImportBusy(true);
    setImportError("");
    try {
      const body = new FormData();
      body.append("file", selectedCSVFile);
      body.append("mode", "preview");
      const preview = await apiRequest<ProductImportPreview>("/import/products-csv", {
        method: "POST",
        body,
      });
      setImportPreview(preview);
    } catch (err) {
      setImportError(getErrorMessage(err));
    } finally {
      setImportBusy(false);
    }
  }

  async function confirmProductImport() {
    if (
      !importPreview ||
      importPreview.has_errors ||
      importBusy ||
      importSubmissionRef.current
    ) return;
    importSubmissionRef.current = true;
    setImportBusy(true);
    setImportError("");
    try {
      const result = await apiRequest<ProductImportResult>("/import/products-csv", {
        method: "POST",
        body: { mode: "commit", rows: importPreview.rows },
      });
      addToast("success", result.detail);
      setImportModalOpen(false);
      resetImportDialog();
      setSearchQuery("");
      setPage(1);
      await loadProducts({ page: 1, search: "" });
    } catch (err) {
      setImportError(getErrorMessage(err));
    } finally {
      importSubmissionRef.current = false;
      setImportBusy(false);
    }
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
      header: "Selling Price",
      sortable: true,
      align: "right",
      render: (p) => formatCurrency(p.selling_price),
    },
    {
      key: "quantity_on_hand",
      header: "Available Stock",
      sortable: true,
      align: "right",
      render: (p) => (
        <span className="font-semibold">
          {p.quantity_on_hand ?? "0"} <span className="text-xs font-normal text-slate-500 ml-0.5">{p.unit}</span>
        </span>
      ),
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
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                onClick={openImportDialog}
                icon={<Upload size={16} />}
                aria-label="Import products from CSV"
              >
                Import CSV
              </Button>
              <Button onClick={openCreateModal} icon={<PackagePlus size={16} />}>
                New Product
              </Button>
            </div>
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
        onClose={closeProductModal}
        title={editingId ? "Edit Product" : "Add New Product"}
        subtitle={
          editingId
            ? "Modify product details and pricing."
            : "Create this product once. Add stock when products arrive."
        }
        size="lg"
        footer={
          <>
            <Button
              variant="ghost"
              onClick={closeProductModal}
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
            label="Product Name"
            id="name"
            placeholder="e.g. Wireless Mouse"
            value={form.name}
            onChange={(e) => {
              setForm({ ...form, name: e.target.value });
              setFormErrors((prev) => ({ ...prev, name: "" }));
            }}
            required
            error={formErrors.name}
          />
          <Input
            label="SKU"
            id="sku"
            placeholder="Suggested from the product name"
            value={form.sku}
            onChange={(e) => {
              setSkuManuallyEdited(true);
              setForm({
                ...form,
                sku: e.target.value
                  .toUpperCase()
                  .replace(/[^A-Z0-9]+/g, "-")
                  .replace(/^-|-$/g, ""),
              });
              setFormErrors((prev) => ({ ...prev, sku: "" }));
            }}
            required
            disabled={!!editingId}
            error={formErrors.sku}
            helperText={
              editingId
                ? "Existing SKUs stay unchanged."
                : "A readable SKU is suggested automatically. You can edit it before saving."
            }
          />
          <Input
            label="Category"
            id="category"
            placeholder="e.g. Electronics"
            value={form.category}
            onChange={(e) => setForm({ ...form, category: e.target.value })}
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
            label="Low-Stock Alert"
            id="reorder_level"
            type="text"
            min="0"
            helperText="Warn me when stock reaches this quantity."
            value={form.reorder_level}
            inputMode="numeric"
            onChange={(e) => {
              setForm({
                ...form,
                reorder_level: sanitizeNumericInput(e.target.value, { allowDecimal: false }),
              });
              setFormErrors((prev) => ({ ...prev, reorder_level: "" }));
            }}
            required
            error={formErrors.reorder_level}
          />
        </form>
      </Modal>

      {/* Product creation next steps */}
      <Modal
        open={Boolean(createdProductName)}
        onClose={() => setCreatedProductName(null)}
        title="Product Created"
        subtitle={`${createdProductName ?? "Product"} created successfully. Current stock: 0.`}
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setCreatedProductName(null)}>
              Done
            </Button>
            <Button
              variant="secondary"
              onClick={() => router.push("/inventory/movements")}
            >
              Add Existing Stock
            </Button>
            <Button onClick={() => router.push("/inventory/purchase-orders")}>
              Create Supplier Order
            </Button>
          </>
        }
      >
        <div className="flex gap-3 rounded-[var(--radius-lg)] border border-[var(--success-100)] bg-[var(--success-50)] p-4">
          <CheckCircle2 size={20} className="mt-0.5 flex-shrink-0 text-[var(--success-600)]" />
          <p className="text-sm text-[var(--success-800)]">
            The catalog entry is ready. Stock remains zero until you receive a supplier order or record real opening stock.
          </p>
        </div>
      </Modal>

      {/* CSV import */}
      <Modal
        open={importModalOpen}
        onClose={closeImportDialog}
        title="Import Products"
        subtitle="Upload a CSV file to add multiple products."
        size="xl"
        footer={
          importPreview ? (
            <>
              <Button variant="ghost" onClick={closeImportDialog} disabled={importBusy}>
                Cancel
              </Button>
              {!importPreview.has_errors && (
                <Button
                  onClick={confirmProductImport}
                  loading={importBusy}
                  disabled={importBusy}
                >
                  Import Products
                </Button>
              )}
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={closeImportDialog} disabled={importBusy}>
                Cancel
              </Button>
              <Button
                onClick={previewCSVFile}
                loading={importBusy}
                disabled={!selectedCSVFile}
              >
                Review Products
              </Button>
            </>
          )
        }
      >
        <div className="space-y-5">
          <p className="text-xs text-[var(--text-secondary)]">
            Accepted columns: {PRODUCT_CSV_COLUMNS.join(", ")}
          </p>

          <input
            ref={csvInputRef}
            id="product-csv-file"
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => void handleCSVFileChange(event)}
            className="sr-only"
          />

          {!selectedCSVFile ? (
            <label
              htmlFor="product-csv-file"
              className="inline-flex cursor-pointer items-center justify-center rounded-[var(--radius-lg)] border border-[var(--border-default)] bg-[var(--surface-card)] px-4 py-2 text-sm font-semibold text-[var(--text-primary)] transition-colors hover:bg-[var(--gray-50)]"
            >
              Choose File
            </label>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] p-4">
              <div>
                <p className="text-sm font-semibold text-[var(--text-primary)]">
                  {selectedCSVFile.name}
                </p>
                <p className="text-xs text-[var(--text-secondary)]">
                  {selectedCSVProductCount} products found
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={resetImportDialog}
                  disabled={importBusy}
                >
                  Remove File
                </Button>
                <label
                  htmlFor="product-csv-file"
                  className="inline-flex cursor-pointer items-center justify-center rounded-[var(--radius-md)] border border-[var(--border-default)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] hover:bg-[var(--gray-50)]"
                >
                  Choose Another File
                </label>
              </div>
            </div>
          )}

          {importError && (
            <div className="flex gap-2 rounded-[var(--radius-lg)] border border-[var(--danger-100)] bg-[var(--danger-50)] p-3 text-sm text-[var(--danger-700)]">
              <AlertTriangle size={17} className="mt-0.5 flex-shrink-0" />
              <span>{importError}</span>
            </div>
          )}

          {importPreview && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-[var(--text-primary)]">
                    {importPreview.rows.length} product rows found
                  </p>
                  <p className="text-xs text-[var(--text-secondary)]">
                    {importPreview.has_errors
                      ? "Fix blocking errors and check the preview again before importing."
                      : "All rows are ready. Warnings do not block import."}
                  </p>
                </div>
                <Badge variant={importPreview.has_errors ? "danger" : "success"}>
                  {importPreview.has_errors
                    ? `${importPreview.rows.length - importPreview.valid_count} rows need attention`
                    : "Ready to import"}
                </Badge>
              </div>

              <div className="overflow-x-auto rounded-[var(--radius-lg)] border border-[var(--border-subtle)]">
                <table className="min-w-[1000px] w-full text-left text-xs">
                  <thead className="bg-[var(--gray-50)] text-[var(--text-secondary)]">
                    <tr>
                      <th className="px-3 py-3 font-semibold">Row</th>
                      <th className="px-3 py-3 font-semibold">Product Name</th>
                      <th className="px-3 py-3 font-semibold">SKU</th>
                      <th className="px-3 py-3 font-semibold">Category</th>
                      <th className="px-3 py-3 font-semibold">Selling Price</th>
                      <th className="px-3 py-3 font-semibold">Low-Stock Alert</th>
                      <th className="px-3 py-3 font-semibold">Validation Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {importPreview.rows.map((row) => (
                      <tr key={row.row_number} className="border-t border-[var(--border-subtle)] align-top">
                        <td className="px-3 py-3 font-mono">{row.row_number}</td>
                        <td className="px-3 py-3 font-medium">{row.product_name || "—"}</td>
                        <td className="px-3 py-3">
                          <span className="font-mono font-semibold">{row.sku || "—"}</span>
                          {row.sku_generated && (
                            <span className="mt-1 block text-[10px] text-[var(--text-tertiary)]">Generated</span>
                          )}
                        </td>
                        <td className="px-3 py-3">{row.category || "—"}</td>
                        <td className="px-3 py-3 font-mono">{row.selling_price || "—"}</td>
                        <td className="px-3 py-3 font-mono">{row.low_stock_alert || "0"}</td>
                        <td className="px-3 py-3">
                          <Badge
                            variant={
                              row.status === "error"
                                ? "danger"
                                : row.status === "warning"
                                  ? "warning"
                                  : "success"
                            }
                          >
                            {row.status === "error"
                              ? "Error"
                              : row.status === "warning"
                                ? "Warning"
                                : "Valid"}
                          </Badge>
                          {row.errors.map((error) => (
                            <p key={error} className="mt-1 max-w-xs text-[var(--danger-700)]">
                              Row {row.row_number}: {error}
                            </p>
                          ))}
                          {row.warnings.map((warning) => (
                            <p key={warning} className="mt-1 max-w-xs text-[var(--warning-700)]">
                              Row {row.row_number}: {warning}
                            </p>
                          ))}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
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
