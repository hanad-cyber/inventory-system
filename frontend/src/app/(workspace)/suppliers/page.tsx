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
import { sanitizePhoneInput, stripDigits } from "@/lib/form-validation";
import { getErrorMessage, type Supplier } from "@/lib/types";
import { Search, Truck, UserPlus, Pencil, Trash2 } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";

/** Helper to get initials from supplier name */
function getInitials(name: string): string {
  if (!name) return "?";
  const parts = name.split(" ");
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return name.slice(0, 2).toUpperCase();
}

/** Pre-defined set of colors for supplier avatars based on string hash */
const avatarColors = [
  { bg: "var(--primary-100)", text: "var(--primary-700)" },
  { bg: "var(--success-100)", text: "var(--success-700)" },
  { bg: "var(--warning-100)", text: "var(--warning-800)" },
  { bg: "var(--danger-100)", text: "var(--danger-700)" },
  { bg: "var(--info-100)", text: "var(--info-700)" },
];

function getAvatarColor(name: string) {
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash);
  }
  return avatarColors[Math.abs(hash) % avatarColors.length];
}

export default function SuppliersPage() {
  const { addToast } = useToast();
  const { hasPermission } = useWorkspaceAccess();
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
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
    name: "",
    phone: "",
    email: "",
    address: "",
  });

  // Delete Modal state
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [supplierToDelete, setSupplierToDelete] = useState<Supplier | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Search state
  const [searchQuery, setSearchQuery] = useState("");
  const debouncedSearch = useDebounce(searchQuery, 300);

  const loadSuppliers = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiRequest<Supplier[] | { count?: number; results: Supplier[] }>(
        `/suppliers?page=${page}&page_size=${pageSize}&search=${encodeURIComponent(debouncedSearch.trim())}`,
      );
      const rows = Array.isArray(data) ? data : data.results ?? [];
      setSuppliers(rows);
      setTotalCount(Array.isArray(data) ? rows.length : data.count ?? rows.length);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [addToast, page, debouncedSearch]);

  useEffect(() => {
    void loadSuppliers();
  }, [loadSuppliers]);

  const openCreateModal = () => {
    setEditingId(null);
    setForm({ name: "", phone: "", email: "", address: "" });
    setModalOpen(true);
  };

  const openEditModal = (s: Supplier) => {
    setEditingId(s.id);
    setForm({
      name: s.name,
      phone: s.phone || "",
      email: s.email || "",
      address: s.address || "",
    });
    setModalOpen(true);
  };

  const [formErrors, setFormErrors] = useState<Record<string, string>>({});

  function validateForm(): boolean {
    const errors: Record<string, string> = {};
    if (!form.name.trim()) errors.name = "Supplier name is required";
    if (form.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
      errors.email = "Invalid email format";
    }
    setFormErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function saveSupplier() {
    if (!validateForm()) return;
    setSaving(true);
    try {
      if (editingId) {
        await apiRequest(`/suppliers/${editingId}`, {
          method: "PATCH",
          body: form,
        });
        addToast("success", "Supplier updated successfully");
      } else {
        await apiRequest("/suppliers", {
          method: "POST",
          body: form,
        });
        addToast("success", "Supplier created successfully");
      }
      setModalOpen(false);
      setFormErrors({});
      await loadSuppliers();
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void saveSupplier();
  }

  const openDeleteModal = (s: Supplier) => {
    setSupplierToDelete(s);
    setDeleteConfirmText("");
    setDeleteModalOpen(true);
  };

  async function confirmDeleteSupplier() {
    if (!supplierToDelete) return;
    setDeleting(true);
    try {
      await apiRequest(`/suppliers/${supplierToDelete.id}`, { method: "DELETE" });
      addToast("success", "Supplier archived");
      setDeleteModalOpen(false);
      setSupplierToDelete(null);
      await loadSuppliers();
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setDeleting(false);
    }
  }

  const columns: Column<Supplier>[] = [
    {
      key: "name",
      header: "Supplier Name",
      sortable: true,
      render: (s) => {
        const color = getAvatarColor(s.name);
        return (
          <div className="flex items-center gap-3">
            <div
              className="flex items-center justify-center w-8 h-8 rounded-full flex-shrink-0 text-xs font-bold"
              style={{ background: color.bg, color: color.text }}
            >
              {getInitials(s.name)}
            </div>
            <span className="font-semibold">{s.name}</span>
          </div>
        );
      },
    },
    {
      key: "phone",
      header: "Phone",
      sortable: false,
      render: (s) => (
        <span style={{ color: "var(--text-secondary)" }}>
          {s.phone || "-"}
        </span>
      ),
    },
    {
      key: "email",
      header: "Email",
      sortable: false,
      render: (s) => {
        if (!s.email) return <span style={{ color: "var(--text-tertiary)" }}>-</span>;
        return (
          <a
            href={`mailto:${s.email}`}
            className="hover:underline transition-all"
            style={{ color: "var(--primary-600)" }}
          >
            {s.email}
          </a>
        );
      },
    },
    {
      key: "address",
      header: "Address",
      sortable: false,
      render: (s) => (
        <span
          className="truncate max-w-[200px] inline-block"
          title={s.address}
          style={{ color: "var(--text-secondary)" }}
        >
          {s.address || " - "}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (s) => (
        <div className="flex items-center justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openEditModal(s)}
            className="h-8 w-8 !p-0 text-slate-500 hover:text-[var(--primary-600)] hover:bg-[var(--primary-50)]"
            title="Edit supplier"
          >
            <Pencil size={15} />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openDeleteModal(s)}
            className="h-8 w-8 !p-0 text-slate-500 hover:text-[var(--danger-600)] hover:bg-[var(--danger-50)]"
            title="Delete supplier"
          >
            <Trash2 size={15} />
          </Button>
        </div>
      ),
    },
  ];

  const visibleColumns: Column<Supplier>[] = canManageCatalog
    ? columns
    : columns.filter((column) => column.key !== "actions");

  return (
    <div className="space-y-5 pb-10">
      <Card className="!p-1">
        {/* Header Actions */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 border-b border-[var(--border-subtle)]">
          <Input
            placeholder="Search suppliers..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setPage(1);
            }}
            leadingIcon={<Search size={16} />}
            className="sm:max-w-xs"
          />

          {canManageCatalog ? (
            <Button onClick={openCreateModal} icon={<UserPlus size={16} />}>
              New Supplier
            </Button>
          ) : (
            <Badge variant="default">Read only access</Badge>
          )}
        </div>

        {/* Data Table */}
        <div className="p-1">
          {loading ? (
            <div className="p-4">
              <SkeletonTable rows={5} />
            </div>
          ) : (
            <DataTable
              columns={visibleColumns}
              data={suppliers}
              rowKey={(s) => s.id}
              emptyIcon={<Truck size={32} />}
              emptyTitle="No suppliers found"
              emptyMessage={
                searchQuery
                  ? "No suppliers match your search query."
                  : "Your directory is empty. Add your first supplier to track procurement."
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
        title={editingId ? "Edit Supplier" : "Add New Supplier"}
        subtitle={editingId ? "Modify vendor contact details." : "Create a new vendor contact in your directory."}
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
              onClick={saveSupplier}
              loading={saving}
              disabled={!form.name.trim()}
            >
              {editingId ? "Update Supplier" : "Save Supplier"}
            </Button>
          </>
        }
      >
        <form
          id="supplier-form"
          className="grid gap-6 sm:grid-cols-2"
          onSubmit={handleSubmit}
        >
          <div className="sm:col-span-2">
            <Input
              label="Supplier Name"
              id="name"
              placeholder="e.g. Acme Corporation"
              value={form.name}
              onChange={(e) => { setForm({ ...form, name: stripDigits(e.target.value) }); setFormErrors((prev) => ({ ...prev, name: "" })); }}
              required
              error={formErrors.name}
            />
          </div>
          <Input
            label="Phone Number"
            id="phone"
            type="tel"
            placeholder="+1 (555) 000-0000"
            value={form.phone}
            inputMode="tel"
            onChange={(e) => setForm({ ...form, phone: sanitizePhoneInput(e.target.value) })}
          />
          <Input
            label="Email Address"
            id="email"
            type="email"
            placeholder="contact@supplier.com"
            value={form.email}
            onChange={(e) => { setForm({ ...form, email: e.target.value }); setFormErrors((prev) => ({ ...prev, email: "" })); }}
            error={formErrors.email}
          />
          <div className="sm:col-span-2">
            <Input
              label="Physical Address"
              id="address"
              placeholder="123 Warehouse Row, City, Country"
              value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })}
            />
          </div>
        </form>
      </Modal>

      {/* ── Delete Confirmation Modal ── */}
      <Modal
        open={deleteModalOpen}
        onClose={() => !deleting && setDeleteModalOpen(false)}
        title="Confirm Permanent Deletion"
        subtitle="This action cannot be undone."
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
              variant="danger"
              onClick={confirmDeleteSupplier}
              loading={deleting}
              disabled={deleteConfirmText !== supplierToDelete?.name}
            >
              Delete Permanently
            </Button>
          </>
        }
      >
        <div className="space-y-4 py-2">
          <p style={{ color: "var(--text-secondary)" }}>
            Are you sure you want to permanently delete <strong style={{ color: "var(--text-primary)" }}>{supplierToDelete?.name}</strong>? All associated procurement history and contacts will be affected.
          </p>
          <div>
            <label className="block text-xs font-semibold mb-1.5" style={{ color: "var(--text-tertiary)" }}>
              Type <strong style={{ color: "var(--danger-600)" }}>{supplierToDelete?.name}</strong> to confirm
            </label>
            <Input
              placeholder="Type supplier name here..."
              value={deleteConfirmText}
              onChange={(e) => setDeleteConfirmText(e.target.value)}
              autoFocus
            />
          </div>
        </div>
      </Modal>
    </div>
  );
}
