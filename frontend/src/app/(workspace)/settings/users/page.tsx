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
  Select,
  SkeletonTable,
  Switch,
  useToast,
} from "@/components/ui";
import { useWorkspaceAccess } from "@/components/workspace-shell";
import { apiRequest, getApiOrigin } from "@/lib/api";
import { sanitizeNumericInput, stripDigits } from "@/lib/form-validation";
import { getErrorMessage, type User } from "@/lib/types";
import {
  Archive,
  ImagePlus,
  Pencil,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import { type ChangeEvent, FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useDebounce } from "@/lib/use-debounce";

type UserFormState = {
  email: string;
  first_name: string;
  last_name: string;
  role: User["role"];
  is_active: boolean;
  password: string;
  password_confirm: string;
  cashier_pin: string;
  cashier_pin_confirm: string;
};

type UserRequestPayload = {
  email: string;
  first_name: string;
  last_name: string;
  role: User["role"];
  is_active: boolean;
  password?: string;
  password_confirm?: string;
  cashier_pin?: string;
  cashier_pin_confirm?: string;
};

const emptyForm: UserFormState = {
  email: "",
  first_name: "",
  last_name: "",
  role: "clerk",
  is_active: true,
  password: "",
  password_confirm: "",
  cashier_pin: "",
  cashier_pin_confirm: "",
};

function getInitials(first: string, last: string, username: string): string {
  if (first && last) return (first[0] + last[0]).toUpperCase();
  if (first) return first.slice(0, 2).toUpperCase();
  if (username) return username.slice(0, 2).toUpperCase();
  return "?";
}

const avatarColors = [
  { bg: "var(--primary-100)", text: "var(--primary-700)" },
  { bg: "var(--success-100)", text: "var(--success-700)" },
  { bg: "var(--warning-100)", text: "var(--warning-800)" },
  { bg: "var(--danger-100)", text: "var(--danger-700)" },
  { bg: "var(--info-100)", text: "var(--info-700)" },
];

function getAvatarColor(username: string) {
  let hash = 0;
  for (let i = 0; i < username.length; i += 1) {
    hash = username.charCodeAt(i) + ((hash << 5) - hash);
  }
  return avatarColors[Math.abs(hash) % avatarColors.length];
}

function resolveMediaUrl(url?: string | null) {
  if (!url) return null;
  if (/^https?:\/\//i.test(url)) return url;
  return new URL(url, getApiOrigin()).toString();
}

export default function UsersSettingsPage() {
  const { addToast } = useToast();
  const currentUser = useWorkspaceAccess();
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [searchQuery, setSearchQuery] = useState("");
  const debouncedSearch = useDebounce(searchQuery, 300);
  const [showArchived, setShowArchived] = useState(false);
  const pageSize = 50;

  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [form, setForm] = useState<UserFormState>(emptyForm);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<User | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [resetTarget, setResetTarget] = useState<User | null>(null);
  const [resetKind, setResetKind] = useState<"password" | "pin" | null>(null);
  const [resetValue, setResetValue] = useState("");
  const [resetConfirm, setResetConfirm] = useState("");
  const [resetting, setResetting] = useState(false);

  // Managers set their own approval PIN.  This deliberately uses a separate
  // endpoint from team administration so another manager never needs to know
  // or handle this manager's credential.
  const [selfSecurityOpen, setSelfSecurityOpen] = useState(false);
  const [selfSecuritySaving, setSelfSecuritySaving] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newApprovalPin, setNewApprovalPin] = useState("");

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiRequest<User[] | { count?: number; results: User[] }>(
        `/users?page=${page}&page_size=${pageSize}&search=${encodeURIComponent(debouncedSearch.trim())}`,
      );
      const rows = Array.isArray(data) ? data : data.results ?? [];
      setUsers(rows);
      setTotalCount(Array.isArray(data) ? rows.length : data.count ?? rows.length);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [addToast, page, debouncedSearch]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  useEffect(() => {
    return () => {
      if (imagePreview && imagePreview.startsWith("blob:")) {
        URL.revokeObjectURL(imagePreview);
      }
    };
  }, [imagePreview]);

  const filteredUsers = useMemo(() => {
    const source = showArchived ? users : users.filter((user) => user.is_active);
    if (!searchQuery.trim()) return source;
    const q = searchQuery.toLowerCase();
    return source.filter(
      (u) =>
        u.email.toLowerCase().includes(q) ||
        `${u.first_name} ${u.last_name}`.trim().toLowerCase().includes(q) ||
        u.role.toLowerCase().includes(q),
    );
  }, [searchQuery, showArchived, users]);

  const openCreateModal = () => {
    setEditingUser(null);
    setForm(emptyForm);
    setImageFile(null);
    setImagePreview(null);
    setModalOpen(true);
  };

  const openEditModal = (user: User) => {
    if (user.id === currentUser.id && currentUser.role === "manager") {
      setSelfSecurityOpen(true);
      return;
    }

    setEditingUser(user);
    setForm({
      email: user.email,
      first_name: user.first_name,
      last_name: user.last_name,
      role: user.role,
      is_active: user.is_active,
      password: "",
      password_confirm: "",
      cashier_pin: "",
      cashier_pin_confirm: "",
    });
    setImageFile(null);
    setImagePreview(resolveMediaUrl(user.profile_image));
    setModalOpen(true);
  };

  const closeModal = () => {
    setModalOpen(false);
    setEditingUser(null);
    setForm(emptyForm);
    setImageFile(null);
    setImagePreview(null);
  };

  const closeDeleteModal = () => {
    setDeleteOpen(false);
    setDeleteTarget(null);
  };

  const closeSelfSecurityModal = () => {
    if (selfSecuritySaving) return;
    setSelfSecurityOpen(false);
    setCurrentPassword("");
    setNewPassword("");
    setNewApprovalPin("");
  };

  async function saveSelfSecurity() {
    if (!currentPassword) {
      addToast("error", "Enter your current password to change manager credentials.");
      return;
    }
    if (!newPassword && !newApprovalPin) {
      addToast("error", "Enter a new approval PIN, a new password, or both.");
      return;
    }
    if (newPassword && newPassword.length < 8) {
      addToast("error", "Your new password must be at least 8 characters.");
      return;
    }
    if (newApprovalPin && (newApprovalPin.length < 4 || newApprovalPin.length > 6)) {
      addToast("error", "Your manager approval PIN must be 4 to 6 digits.");
      return;
    }

    setSelfSecuritySaving(true);
    try {
      await apiRequest("/auth/me/security", {
        method: "PATCH",
        body: {
          current_password: currentPassword,
          ...(newPassword ? { new_password: newPassword } : {}),
          ...(newApprovalPin ? { approval_pin: newApprovalPin } : {}),
        },
      });
      addToast("success", "Your manager credentials were updated.");
      setSelfSecurityOpen(false);
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      // Never retain either secret after an attempt.
      setCurrentPassword("");
      setNewPassword("");
      setNewApprovalPin("");
      setSelfSecuritySaving(false);
    }
  }

  function handleImageChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    if (!file) return;

    setImageFile(file);
    const nextPreview = URL.createObjectURL(file);
    setImagePreview((prev) => {
      if (prev && prev.startsWith("blob:")) {
        URL.revokeObjectURL(prev);
      }
      return nextPreview;
    });
  }

  function handleRoleChange(role: User["role"]) {
    setForm((prev) => ({
      ...prev,
      role,
      cashier_pin: role === "cashier" ? prev.cashier_pin : "",
      cashier_pin_confirm: role === "cashier" ? prev.cashier_pin_confirm : "",
    }));
  }

  function buildPayload() {
    if (!imageFile) {
      const payload: UserRequestPayload = {
        email: form.email.trim(),
        first_name: form.first_name.trim(),
        last_name: form.last_name.trim(),
        role: form.role,
        is_active: form.is_active,
      };

      if (form.password.trim()) {
        payload.password = form.password;
        payload.password_confirm = form.password_confirm;
      }

      if (form.cashier_pin.trim()) {
        payload.cashier_pin = form.cashier_pin;
        payload.cashier_pin_confirm = form.cashier_pin_confirm;
      } else if (editingUser?.role === "cashier" && form.role !== "cashier") {
        payload.cashier_pin = "";
      }

      return payload;
    }

    const payload = new FormData();
    payload.append("email", form.email.trim());
    payload.append("first_name", form.first_name.trim());
    payload.append("last_name", form.last_name.trim());
    payload.append("role", form.role);
    payload.append("is_active", String(form.is_active));

    if (form.password.trim()) {
      payload.append("password", form.password);
      payload.append("password_confirm", form.password_confirm);
    }

    if (form.cashier_pin.trim()) {
      payload.append("cashier_pin", form.cashier_pin);
      payload.append("cashier_pin_confirm", form.cashier_pin_confirm);
    } else if (editingUser?.role === "cashier" && form.role !== "cashier") {
      payload.append("cashier_pin", "");
    }

    payload.append("profile_image", imageFile);

    return payload;
  }

  const [formErrors, setFormErrors] = useState<Record<string, string>>({});

  function validateUserForm(): boolean {
    const errors: Record<string, string> = {};
    if (!form.email.trim()) errors.email = "Email is required";
    if (!editingUser && !form.password) {
      errors.password = "Password is required";
    }
    if (form.password && form.password !== form.password_confirm) {
      errors.password_confirm = "Passwords do not match";
    }
    if (form.role === "cashier" && (!editingUser || editingUser.role !== "cashier") && !form.cashier_pin.trim()) {
      errors.cashier_pin = "Cashier accounts need a PIN";
    }
    if (form.role === "cashier" && form.cashier_pin !== form.cashier_pin_confirm) errors.cashier_pin_confirm = "PINs do not match";
    setFormErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function saveUser() {
    if (!validateUserForm()) return;

    setSaving(true);
    try {
      const payload = buildPayload();
      if (editingUser) {
        await apiRequest(`/users/${editingUser.id}`, {
          method: "PATCH",
          body: payload,
        });
        addToast("success", "User updated successfully");
      } else {
        await apiRequest("/users", {
          method: "POST",
          body: payload,
        });
        addToast("success", "User created successfully");
      }

      closeModal();
      setFormErrors({});
      await loadUsers();
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  function submitUser(event: FormEvent) {
    event.preventDefault();
    void saveUser();
  }

  function requestDelete(user: User) {
    if (user.id === currentUser.id) {
      addToast("warning", "You cannot delete your own account from this screen.");
      return;
    }
    setDeleteTarget(user);
    setDeleteOpen(true);
  }

  async function confirmDelete() {
    if (!deleteTarget) return;

    setDeleting(true);
    try {
      await apiRequest(`/users/${deleteTarget.id}`, { method: "DELETE" });
      addToast("success", "User deleted");
      closeDeleteModal();
      await loadUsers();
    } catch (err) {
      addToast("error", getErrorMessage(err));
    } finally {
      setDeleting(false);
    }
  }

  const canManage = (user: User) => currentUser.role === "admin" || (currentUser.role === "manager" && (user.role === "clerk" || user.role === "cashier"));

  async function submitReset() {
    if (!resetTarget || !resetKind) return;
    if (resetValue !== resetConfirm) { addToast("error", resetKind === "pin" ? "PINs do not match." : "Passwords do not match."); return; }
    setResetting(true);
    try {
      await apiRequest(`/users/${resetTarget.id}/reset-${resetKind === "pin" ? "cashier-pin" : "password"}`, { method: "POST", body: resetKind === "pin" ? { pin: resetValue, pin_confirm: resetConfirm } : { password: resetValue, password_confirm: resetConfirm } });
      addToast("success", resetKind === "pin" ? "Cashier PIN reset." : "Password reset.");
      setResetTarget(null); setResetKind(null); setResetValue(""); setResetConfirm("");
    } catch (err) { addToast("error", getErrorMessage(err)); }
    finally { setResetting(false); }
  }

  const columns: Column<User>[] = [
    {
      key: "username",
      header: "User",
      sortable: true,
      render: (u) => {
        const color = getAvatarColor(u.email);
        const fullName = `${u.first_name} ${u.last_name}`.trim();
        const imageSrc = resolveMediaUrl(u.profile_image);

        return (
          <div className="flex items-center gap-3">
            {imageSrc ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={imageSrc}
                alt={fullName || u.email}
                className="w-10 h-10 rounded-full object-cover border border-[var(--border-default)]"
              />
            ) : (
              <div
                className="flex items-center justify-center w-10 h-10 rounded-full flex-shrink-0 text-sm font-bold shadow-sm"
                style={{ background: color.bg, color: color.text }}
              >
                {getInitials(u.first_name, u.last_name, u.email)}
              </div>
            )}
            <div className="min-w-0">
              <p className="font-semibold text-[var(--text-primary)] truncate">
                {fullName || u.email}
              </p>
              <p className="text-xs text-[var(--text-tertiary)] truncate">
                {u.email}
              </p>
            </div>
          </div>
        );
      },
    },
    {
      key: "role",
      header: "Role",
      sortable: true,
      render: (u) => {
        switch (u.role.toLowerCase()) {
          case "admin":
            return <Badge variant="danger">Admin</Badge>;
          case "manager":
            return <Badge variant="primary">Manager</Badge>;
          case "cashier":
            return <Badge variant="success">Cashier</Badge>;
          default:
            return <Badge variant="default" className="capitalize">{u.role}</Badge>;
        }
      },
    },
    {
      key: "is_active",
      header: "Status",
      sortable: true,
      render: (u) => (
        <div className="flex items-center gap-1.5">
          {u.is_active ? (
            <>
              <ShieldCheck size={16} className="text-[var(--success-500)]" />
              <span className="text-sm text-[var(--text-secondary)]">Active</span>
            </>
          ) : (
            <>
              <ShieldAlert size={16} className="text-[var(--danger-500)]" />
              <span className="text-sm text-[var(--text-secondary)]">Suspended</span>
            </>
          )}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (u) => (
        <div className="flex items-center justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => openEditModal(u)}
            className="h-8 w-8 !p-0 text-slate-500 hover:text-[var(--primary-600)] hover:bg-[var(--primary-50)]"
            title="Edit user"
          >
            <Pencil size={15} />
          </Button>
          {canManage(u) && <Button variant="ghost" size="sm" onClick={() => { setResetTarget(u); setResetKind("password"); }} title="Reset password">Reset password</Button>}
          {canManage(u) && u.role === "cashier" && <Button variant="ghost" size="sm" onClick={() => { setResetTarget(u); setResetKind("pin"); }} title="Reset Cashier PIN">Reset PIN</Button>}
          <Button
            variant="ghost"
            size="sm"
            onClick={() => requestDelete(u)}
            className="h-8 w-8 !p-0 text-slate-500 hover:text-[var(--danger-600)] hover:bg-[var(--danger-50)]"
            title={u.id === currentUser.id ? "You cannot delete yourself" : "Delete user"}
            disabled={u.id === currentUser.id}
          >
            <Trash2 size={15} />
          </Button>
        </div>
      ),
    },
  ];

  const modalTitle = editingUser ? "Edit User" : "Create Team Member";
  const modalSubtitle = editingUser
    ? "Update account details, role, access status, and avatar."
    : "Provision a new account with role-based access.";

  return (
    <div className="space-y-6 pb-10">
      <Card className="!p-1">
        <div className="flex flex-col gap-4 p-5 border-b border-[var(--border-subtle)] sm:flex-row sm:items-center sm:justify-between">
          <div className="max-w-xl">
            <h2 className="text-xl font-bold tracking-tight text-[var(--text-primary)]">
              Team Directory
            </h2>
            <p className="text-sm text-[var(--text-secondary)] mt-1">
              Create, update, suspend, or remove user accounts from one place.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={openCreateModal} icon={<UserPlus size={16} />}>
              Invite User
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-3 p-5 border-b border-[var(--border-subtle)] sm:flex-row sm:items-center sm:justify-between">
          <div className="w-full max-w-md">
            <Input
              placeholder="Search users..."
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setPage(1);
              }}
              leadingIcon={<Search size={16} />}
              className="h-10"
            />
          </div>
          <Button
            type="button"
            variant={showArchived ? "secondary" : "ghost"}
            size="sm"
            icon={<Archive size={14} />}
            onClick={() => setShowArchived((prev) => !prev)}
          >
            {showArchived ? "Hide archived" : "Show archived"}
          </Button>
        </div>

        <div className="p-1">
          {loading ? (
            <div className="p-4">
              <SkeletonTable rows={5} />
            </div>
          ) : (
            <DataTable
              columns={columns}
              data={filteredUsers}
              rowKey={(u) => u.id}
              emptyIcon={<Users size={32} />}
              emptyTitle="No team members found"
              emptyMessage={
                searchQuery
                  ? "No users match your search."
                  : "Invite your first team member to grant them access."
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

      <Modal
        open={modalOpen}
        onClose={closeModal}
        title={modalTitle}
        subtitle={modalSubtitle}
        size="lg"
        footer={
          <>
            <Button variant="ghost" onClick={closeModal} disabled={saving}>
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={saveUser}
              loading={saving}
              disabled={!form.email.trim() || (!editingUser && !form.password)}
            >
              {editingUser ? "Save Changes" : "Create User"}
            </Button>
          </>
        }
      >
        <form id="user-form" className="space-y-5" onSubmit={submitUser}>
          <div className="grid gap-5 lg:grid-cols-[1fr_180px]">
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <Input
                  label="First Name"
                  placeholder="e.g. Jane"
                  value={form.first_name}
                  onChange={(e) => setForm({ ...form, first_name: stripDigits(e.target.value) })}
                />
                <Input
                  label="Last Name"
                  placeholder="e.g. Doe"
                  value={form.last_name}
                  onChange={(e) => setForm({ ...form, last_name: stripDigits(e.target.value) })}
                />
              </div>

              <div className="grid grid-cols-2 gap-4">
                <Input
                  label="Email Address"
                  type="email"
                  placeholder="jane@company.com"
                  value={form.email}
                  onChange={(e) => { setForm({ ...form, email: e.target.value }); setFormErrors((prev) => ({ ...prev, email: "" })); }}
                  required
                  error={formErrors.email}
                />
              </div>

              <Select
                label="System Role"
                options={currentUser.role === "admin" ? [
                  { value: "admin", label: "Administrator (Full Access)" },
                  { value: "manager", label: "Manager (Inventory & Reviews)" },
                  { value: "clerk", label: "Clerk (Stock In/Out)" },
                  { value: "cashier", label: "Cashier (POS Only)" },
                ] : [
                  { value: "clerk", label: "Clerk" },
                  { value: "cashier", label: "Cashier" },
                ]}
                value={form.role}
                onChange={(e) => handleRoleChange(e.target.value as User["role"])}
              />
            </div>

            <div className="space-y-3">
              <p className="text-sm font-semibold text-[var(--text-primary)]">Avatar</p>
              <div className="flex flex-col items-center gap-3 rounded-[var(--radius-xl)] border border-[var(--border-subtle)] bg-[var(--gray-50)] p-4">
                <div className="h-24 w-24 overflow-hidden rounded-full border border-[var(--border-default)] bg-white">
                  {imagePreview ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={imagePreview}
                      alt="User avatar preview"
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-[var(--primary-50)] text-[var(--primary-700)]">
                      <ImagePlus size={28} />
                    </div>
                  )}
                </div>
                <label className="inline-flex cursor-pointer items-center gap-2 rounded-[var(--radius-lg)] border border-[var(--border-default)] px-3 py-2 text-sm font-semibold text-[var(--text-primary)] hover:bg-white">
                  <ImagePlus size={16} />
                  <span>{imagePreview ? "Change photo" : "Upload photo"}</span>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={handleImageChange}
                  />
                </label>
                <p className="text-center text-xs text-[var(--text-tertiary)]">
                  PNG or JPG works best.
                </p>
              </div>
            </div>
          </div>

          <div className="grid gap-4">
            {!editingUser && <><Input
              label="Password"
              type="password"
              placeholder="Minimum 8 characters"
              value={form.password}
              onChange={(e) => { setForm({ ...form, password: e.target.value }); setFormErrors((prev) => ({ ...prev, password: "" })); }}
              required
              error={formErrors.password}
            />
            <Input label="Confirm password" type="password" value={form.password_confirm} onChange={(e) => setForm({ ...form, password_confirm: e.target.value })} required error={formErrors.password_confirm} /></>}

            {form.role === "cashier" && (<>
              <Input
                label="Cashier Terminal PIN"
                type="password"
                placeholder="e.g. 1234"
                maxLength={6}
                value={form.cashier_pin}
                inputMode="numeric"
                onChange={(e) => {
                  setForm({
                    ...form,
                    cashier_pin: sanitizeNumericInput(e.target.value, { allowDecimal: false }),
                  });
                  setFormErrors((prev) => ({ ...prev, cashier_pin: "" }));
                }}
                required={!editingUser}
                helperText={editingUser ? "Leave blank to keep the current PIN." : "Required for dual-factor authentication on the POS."}
                error={formErrors.cashier_pin}
              />
              {!editingUser && <Input label="Confirm PIN" type="password" maxLength={6} inputMode="numeric" value={form.cashier_pin_confirm} onChange={(e) => setForm({ ...form, cashier_pin_confirm: sanitizeNumericInput(e.target.value, { allowDecimal: false }) })} required error={formErrors.cashier_pin_confirm} />}
            </>)}

          </div>

          <Switch
            label="Allow sign in"
            description="Turn off to block access."
            checked={form.is_active}
            onChange={(checked) => setForm({ ...form, is_active: checked })}
          />
        </form>
      </Modal>

      <Modal open={Boolean(resetTarget && resetKind)} onClose={() => !resetting && setResetTarget(null)} title={resetKind === "pin" ? "Reset Cashier PIN" : "Reset password"} size="sm" footer={<><Button variant="ghost" onClick={() => setResetTarget(null)} disabled={resetting}>Cancel</Button><Button onClick={() => void submitReset()} loading={resetting}>{resetKind === "pin" ? "Reset PIN" : "Reset password"}</Button></>}>
        <div className="space-y-4"><Input label={resetKind === "pin" ? "New PIN" : "New password"} type="password" value={resetValue} onChange={(event) => setResetValue(event.target.value)} inputMode={resetKind === "pin" ? "numeric" : undefined} maxLength={resetKind === "pin" ? 6 : undefined} /><Input label={resetKind === "pin" ? "Confirm PIN" : "Confirm password"} type="password" value={resetConfirm} onChange={(event) => setResetConfirm(event.target.value)} inputMode={resetKind === "pin" ? "numeric" : undefined} maxLength={resetKind === "pin" ? 6 : undefined} /></div>
      </Modal>

      <Modal
        open={selfSecurityOpen}
        onClose={closeSelfSecurityModal}
        title="My manager credentials"
        subtitle="Use your current password to set or rotate your limited-scope approval PIN."
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={closeSelfSecurityModal} disabled={selfSecuritySaving}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => void saveSelfSecurity()} loading={selfSecuritySaving}>
              Save credentials
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Input
            label="Current password"
            type="password"
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            autoComplete="current-password"
            required
          />
          <Input
            label="New manager approval PIN"
            type="password"
            placeholder="4 to 6 digits"
            value={newApprovalPin}
            maxLength={6}
            inputMode="numeric"
            onChange={(event) => setNewApprovalPin(sanitizeNumericInput(event.target.value, { allowDecimal: false }))}
            autoComplete="off"
            helperText="This PIN can approve discounts only; it is not your workspace password."
          />
          <Input
            label="New workspace password (optional)"
            type="password"
            placeholder="At least 8 characters"
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            autoComplete="new-password"
            helperText="Leave blank if you only need to change the approval PIN."
          />
        </div>
      </Modal>

      <Modal
        open={deleteOpen}
        onClose={closeDeleteModal}
        title="Confirm Deletion"
        subtitle="This action cannot be undone."
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={closeDeleteModal} disabled={deleting}>
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={confirmDelete}
              loading={deleting}
              disabled={deleteTarget?.id === currentUser.id}
            >
              Delete User
            </Button>
          </>
        }
      >
        <div className="space-y-3 py-1">
          <p style={{ color: "var(--text-secondary)" }}>
            Are you sure you want to permanently delete{" "}
            <strong style={{ color: "var(--text-primary)" }}>
              {deleteTarget?.first_name || deleteTarget?.username}
            </strong>
            ?
          </p>
          {deleteTarget?.id === currentUser.id && (
            <p className="text-sm text-[var(--warning-700)]">
              You cannot delete your own account from this screen.
            </p>
          )}
        </div>
      </Modal>
    </div>
  );
}
