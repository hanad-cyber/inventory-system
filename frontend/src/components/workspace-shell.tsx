"use client";

import { api } from "@/lib/api";
import { DiscountApprovalReviewModal } from "@/components/discount-approvals/DiscountApprovalReviewModal";
import { ReturnExchangeApprovalReviewModal } from "@/components/cashier/return-exchange/ReturnExchangeApprovalReviewModal";
import { approveReturnExchangeRequest, getPendingReturnExchangeApprovals, rejectReturnExchangeRequest } from "@/lib/return-exchange-approval-api";
import type { ReturnExchangeApprovalRequest } from "@/components/cashier/return-exchange/types";
import {
  approveDiscountRequest,
  getPendingDiscountApprovals,
  rejectDiscountRequest,
  type DiscountApprovalRequest,
} from "@/lib/discount-approval-api";
import { approvalBadgeCount, purchaseOrderReviewPath } from "@/lib/purchase-order-workflow";
import clsx from "clsx";
import {
  BarChart3,
  Bell,
  Boxes,
  ClipboardCheck,
  ChevronRight,
  ClipboardList,
  ArchiveRestore,
  FileCheck2,
  FileSearch,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Package,
  ReceiptText,
  SlidersHorizontal,
  ShoppingCart,
  Sun,
  Truck,
  Users,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Card, useToast } from "@/components/ui";
import { useTheme } from "@/contexts/theme-context";

type NavLink = {
  href: string;
  label: string;
  icon: ReactNode;
  permission?: string;
};

type NavGroup = {
  label: string;
  items: NavLink[];
};

type WorkspaceAccessValue = {
  id: string;
  email: string;
  role: string;
  permissions: string[];
  hasPermission: (permission?: string) => boolean;
};

const navGroups: NavGroup[] = [
  {
    label: "Overview",
    items: [
      {
        href: "/dashboard",
        label: "Dashboard",
        icon: <LayoutDashboard size={20} strokeWidth={1.6} />,
        permission: "view_dashboard",
      },
      {
        href: "/analytics",
        label: "Analytics",
        icon: <BarChart3 size={20} strokeWidth={1.6} />,
        permission: "view_analytics",
      },
      {
        href: "/reports",
        label: "Reports",
        icon: <ReceiptText size={20} strokeWidth={1.6} />,
        permission: "view_reports",
      },
    ],
  },
  {
    label: "Catalog",
    items: [
      {
        href: "/products",
        label: "Products",
        icon: <Boxes size={20} strokeWidth={1.6} />,
        permission: "view_inventory",
      },
      {
        href: "/suppliers",
        label: "Suppliers",
        icon: <Truck size={20} strokeWidth={1.6} />,
        permission: "manage_suppliers",
      },
    ],
  },
  {
    label: "Inventory",
    items: [
      {
        href: "/inventory/movements",
        label: "Stock Movements",
        icon: <ClipboardList size={20} strokeWidth={1.6} />,
        permission: "view_inventory",
      },
      {
        href: "/inventory/purchase-orders",
        label: "Purchase Orders",
        icon: <FileCheck2 size={20} strokeWidth={1.6} />,
        permission: "view_purchase_orders",
      },
      {
        href: "/inventory/stock-take",
        label: "Stock Take",
        icon: <ClipboardCheck size={20} strokeWidth={1.6} />,
        permission: "manage_stock_take",
      },
      {
        href: "/inventory/adjustments",
        label: "Manual Adjustments",
        icon: <SlidersHorizontal size={20} strokeWidth={1.6} />,
        permission: "create_adjustment",
      },
    ],
  },
  {
    label: "Sales",
    items: [
      {
        href: "/cashier",
        label: "Cashier POS",
        icon: <ShoppingCart size={20} strokeWidth={1.6} />,
        permission: "process_sale",
      },
    ],
  },
  {
    label: "Settings",
    items: [
      {
        href: "/settings/users",
        label: "Users",
        icon: <Users size={20} strokeWidth={1.6} />,
        permission: "manage_users",
      },
      {
        href: "/settings/audit-trail",
        label: "Audit Trail",
        icon: <FileSearch size={20} strokeWidth={1.6} />,
        permission: "manage_system",
      },
      {
        href: "/settings/backup-restore",
        label: "Backup & Restore",
        icon: <ArchiveRestore size={20} strokeWidth={1.6} />,
        permission: "manage_system",
      },
    ],
  },
];

const routePermissionMap = navGroups.flatMap((group) => group.items);

export const WorkspaceAccessContext = createContext<WorkspaceAccessValue | null>(null);

export function useWorkspaceAccess() {
  const context = useContext(WorkspaceAccessContext);
  if (!context) {
    throw new Error("useWorkspaceAccess must be used inside WorkspaceShell");
  }
  return context;
}

function getPageTitle(pathname: string): string {
  const map: Record<string, string> = {
    "/dashboard": "Dashboard",
    "/analytics": "Analytics",
    "/reports": "Reports",
    "/products": "Products",
    "/suppliers": "Suppliers",
    "/inventory/movements": "Stock Movements",
    "/inventory/purchase-orders": "Purchase Orders",
    "/inventory/stock-take": "Stock Take",
    "/inventory/adjustments": "Manual Adjustments",
    "/cashier": "Cashier POS",
    "/settings/users": "User Management",
    "/settings/audit-trail": "Audit Trail",
    "/settings/backup-restore": "Backup & Restore",
  };

  for (const [path, title] of Object.entries(map)) {
    if (pathname.startsWith(path)) {
      return title;
    }
  }

  return "Workspace";
}

function getBreadcrumbs(pathname: string): Array<{ label: string; href?: string }> {
  const title = getPageTitle(pathname);
  const segments = pathname.split("/").filter(Boolean);

  if (segments.length <= 1) {
    return [{ label: title }];
  }

  const parentLabel = segments[0].charAt(0).toUpperCase() + segments[0].slice(1);
  return [{ label: parentLabel, href: `/${segments[0]}` }, { label: title }];
}

function getInitials(email: string): string {
  if (!email) {
    return "?";
  }
  const parts = email.split("@")[0].split(/[._-]/);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return email.slice(0, 2).toUpperCase();
}

function getRoutePermission(pathname: string): string | undefined {
  const match = routePermissionMap
    .filter((item) => pathname === item.href || pathname.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0];
  return match?.permission;
}

function isConfirmedAuthenticationFailure(error: unknown): boolean {
  const message = error instanceof Error ? error.message.trim().toLowerCase() : "";

  // apiRequest currently surfaces a response body rather than its HTTP status.
  // Keep this deliberately narrow: an unknown server or network failure must
  // never be treated as proof that the HttpOnly terminal session is gone.
  return (
    message === "request failed (401)" ||
    message.includes("authentication credentials were not provided") ||
    message.includes("given token not valid") ||
    message.includes("token is invalid or expired") ||
    message.includes("user is inactive")
  );
}

function LoadingState() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[radial-gradient(circle_at_top,_rgba(29,78,216,0.08),_transparent_45%),linear-gradient(180deg,_var(--surface-ground),_var(--gray-50))] px-4">
      <Card className="w-full max-w-md !p-8 text-center shadow-[var(--shadow-xl)]">
        <div className="mx-auto mb-4 h-12 w-12 animate-pulse rounded-2xl bg-[var(--primary-100)]" />
        <h2 className="text-xl font-bold text-[var(--text-primary)]">Loading workspace</h2>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">
          Checking your session and loading your access permissions.
        </p>
      </Card>
    </div>
  );
}

function SessionVerificationUnavailableState({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[radial-gradient(circle_at_top,_rgba(29,78,216,0.08),_transparent_45%),linear-gradient(180deg,_var(--surface-ground),_var(--gray-50))] px-4">
      <Card className="w-full max-w-md !p-8 text-center shadow-[var(--shadow-xl)]">
        <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--warning-50)] text-xl font-bold text-[var(--warning-700)]">
          !
        </div>
        <h2 className="text-xl font-bold text-[var(--text-primary)]">Session check unavailable</h2>
        <p className="mt-2 text-sm leading-6 text-[var(--text-secondary)]">
          The server did not confirm this session. This browser has not been signed out and has not been sent to the login screen.
          Reconnect and retry before another person uses this terminal.
        </p>
        <button
          type="button"
          onClick={onRetry}
          className="mt-6 inline-flex items-center justify-center rounded-[var(--radius-lg)] bg-[var(--primary-600)] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[var(--primary-700)]"
        >
          Retry session check
        </button>
      </Card>
    </div>
  );
}

function AccessDeniedState({
  pageTitle,
  requiredPermission,
  allowedHref,
}: {
  pageTitle: string;
  requiredPermission?: string;
  allowedHref: string;
}) {
  return (
    <Card className="mx-auto max-w-2xl !p-8 text-center shadow-[var(--shadow-lg)]">
      <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--danger-50)] text-[var(--danger-600)]">
        <X size={28} />
      </div>
      <h2 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">
        Access restricted
      </h2>
      <p className="mt-3 text-sm leading-6 text-[var(--text-secondary)]">
        You do not have permission to open <span className="font-semibold text-[var(--text-primary)]">{pageTitle}</span>
        {requiredPermission ? (
          <>
            {" "}
            because your account is missing <span className="font-mono text-xs">{requiredPermission}</span>.
          </>
        ) : null}
      </p>
      <div className="mt-6 flex flex-col items-center justify-center gap-3 sm:flex-row">
        <Link
          href={allowedHref}
          className="inline-flex items-center justify-center rounded-[var(--radius-lg)] bg-[var(--primary-600)] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[var(--primary-700)]"
        >
          Go to an allowed page
        </Link>
        <Link
          href="/login"
          className="inline-flex items-center justify-center rounded-[var(--radius-lg)] border border-[var(--border-default)] bg-[var(--surface-card)] px-4 py-2 text-sm font-semibold text-[var(--text-primary)] transition-colors hover:bg-[var(--gray-50)]"
        >
          Sign in again
        </Link>
      </div>
    </Card>
  );
}

export function WorkspaceShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();
  const { addToast } = useToast();
  const [userId, setUserId] = useState("");
  const [userEmail, setUserEmail] = useState("");
  const [userRole, setUserRole] = useState("");
  const [userPermissions, setUserPermissions] = useState<string[]>([]);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [authReady, setAuthReady] = useState(false);
  const [sessionVerificationUnavailable, setSessionVerificationUnavailable] = useState(false);
  const [sessionCheckAttempt, setSessionCheckAttempt] = useState(0);
  const [loggingOut, setLoggingOut] = useState(false);
  const [approvalOrders, setApprovalOrders] = useState<import("@/lib/types").PurchaseOrder[]>([]);
  const [discountApprovalRequests, setDiscountApprovalRequests] = useState<DiscountApprovalRequest[]>([]);
  const [returnExchangeApprovalRequests, setReturnExchangeApprovalRequests] = useState<ReturnExchangeApprovalRequest[]>([]);
  const [approvalDropdownOpen, setApprovalDropdownOpen] = useState(false);
  const [selectedDiscountRequest, setSelectedDiscountRequest] = useState<DiscountApprovalRequest | null>(null);
  const [reviewingDiscountRequest, setReviewingDiscountRequest] = useState(false);
  const [selectedReturnExchangeRequest, setSelectedReturnExchangeRequest] = useState<ReturnExchangeApprovalRequest | null>(null);
  const [reviewingReturnExchangeRequest, setReviewingReturnExchangeRequest] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function loadMe() {
      setAuthReady(false);
      setSessionVerificationUnavailable(false);
      try {
        const me = await api.me();
        if (cancelled) {
          return;
        }
        setUserId(me.id);
        setUserEmail(me.email);
        setUserRole(me.role);
        setUserPermissions(me.permissions ?? []);
        setAuthReady(true);
      } catch (error) {
        if (cancelled) {
          return;
        }
        if (isConfirmedAuthenticationFailure(error)) {
          router.replace("/login");
          return;
        }
        setSessionVerificationUnavailable(true);
      }
    }

    void loadMe();
    return () => {
      cancelled = true;
    };
  }, [router, sessionCheckAttempt]);

  useEffect(() => {
    setSidebarOpen(false);
  }, [pathname]);

  const canSeeApprovalNotifications =
    (userRole === "manager" || userRole === "admin") &&
    (userPermissions.includes("*") || userPermissions.includes("approve_discount"));
  const pendingApprovalCount = approvalOrders.length + discountApprovalRequests.length + returnExchangeApprovalRequests.length;

  const loadApprovalNotifications = useCallback(async () => {
    if (!canSeeApprovalNotifications) {
      setApprovalOrders([]);
      setDiscountApprovalRequests([]);
      setReturnExchangeApprovalRequests([]);
      return;
    }
    try {
      const [purchaseOrderResult, discountRequestResult, returnExchangeResult] = await Promise.all([
        api.pendingPurchaseOrderApprovals(),
        getPendingDiscountApprovals(),
        getPendingReturnExchangeApprovals(),
      ]);
      setApprovalOrders(Array.isArray(purchaseOrderResult) ? purchaseOrderResult : purchaseOrderResult.results ?? []);
      setDiscountApprovalRequests(discountRequestResult.results ?? []);
      setReturnExchangeApprovalRequests(returnExchangeResult.results ?? []);
    } catch {
      // The badge is non-critical; leave the current list visible on transient failures.
    }
  }, [canSeeApprovalNotifications]);

  useEffect(() => {
    if (!canSeeApprovalNotifications) return;
    void loadApprovalNotifications();
    const interval = window.setInterval(() => void loadApprovalNotifications(), 60_000);
    const handleApprovalUpdate = () => void loadApprovalNotifications();
    window.addEventListener("purchase-order-approval-updated", handleApprovalUpdate);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("purchase-order-approval-updated", handleApprovalUpdate);
    };
  }, [canSeeApprovalNotifications, loadApprovalNotifications]);

  function openApprovalDropdown() {
    setApprovalDropdownOpen((open) => !open);
    if (!approvalDropdownOpen) void loadApprovalNotifications();
  }

  function reviewApproval(orderId: string) {
    setApprovalDropdownOpen(false);
    router.push(purchaseOrderReviewPath(orderId));
  }

  function openDiscountRequestReview(discountRequest: DiscountApprovalRequest) {
    setApprovalDropdownOpen(false);
    setSelectedDiscountRequest(discountRequest);
  }

  async function reviewDiscountRequest(approve: boolean, rejectionReason = "") {
    if (!selectedDiscountRequest || reviewingDiscountRequest) return;
    setReviewingDiscountRequest(true);
    try {
      const reviewed = approve
        ? await approveDiscountRequest(selectedDiscountRequest.id)
        : await rejectDiscountRequest(selectedDiscountRequest.id, rejectionReason.trim());
      setDiscountApprovalRequests((requests) => requests.filter((request) => request.id !== reviewed.id));
      setSelectedDiscountRequest(null);
      addToast("success", approve ? "Discount request approved." : "Discount request rejected.");
    } catch (error) {
      addToast("error", error instanceof Error ? error.message : "Unable to review this discount request.");
      void loadApprovalNotifications();
    } finally {
      setReviewingDiscountRequest(false);
    }
  }

  async function reviewReturnExchangeRequest(approve: boolean, rejectionReason = "") {
    if (!selectedReturnExchangeRequest || reviewingReturnExchangeRequest) return;
    setReviewingReturnExchangeRequest(true);
    try {
      const reviewed = approve ? await approveReturnExchangeRequest(selectedReturnExchangeRequest.id) : await rejectReturnExchangeRequest(selectedReturnExchangeRequest.id, rejectionReason.trim());
      setReturnExchangeApprovalRequests((requests) => requests.filter((request) => request.id !== reviewed.id));
      setSelectedReturnExchangeRequest(null);
      addToast("success", approve ? "Return or exchange request approved." : "Return or exchange request rejected.");
    } catch (error) {
      addToast("error", error instanceof Error ? error.message : "Unable to review this return or exchange request.");
      void loadApprovalNotifications();
    } finally { setReviewingReturnExchangeRequest(false); }
  }

  async function handleLogout() {
    if (loggingOut) {
      return;
    }

    setLoggingOut(true);
    try {
      await api.logout();
      router.replace("/login");
    } catch (error) {
      const detail = error instanceof Error && error.message ? ` ${error.message}` : "";
      addToast(
        "error",
        `Logout failed. Your session is still active, so this terminal remains signed in. Check the connection and try again.${detail}`,
        8_000,
      );
    } finally {
      setLoggingOut(false);
    }
  }

  const hasPermission = useCallback((permission?: string) => {
    if (!permission) {
      return true;
    }
    return userPermissions.includes("*") || userPermissions.includes(permission);
  }, [userPermissions]);

  const accessValue = useMemo<WorkspaceAccessValue>(
    () => ({
      id: userId,
      email: userEmail,
      role: userRole,
      permissions: userPermissions,
      hasPermission,
    }),
    [userId, userEmail, userRole, userPermissions, hasPermission],
  );

  const accessibleNavGroups = useMemo(
    () =>
      navGroups
        .map((group) => ({
          ...group,
          items: group.items.filter((item) => hasPermission(item.permission)),
        }))
        .filter((group) => group.items.length > 0),
    [hasPermission],
  );

  const firstAllowedHref = accessibleNavGroups[0]?.items[0]?.href ?? "/login";
  const routePermission = getRoutePermission(pathname);
  const canAccessPage = hasPermission(routePermission);
  const pageTitle = canAccessPage ? getPageTitle(pathname) : "Access restricted";
  const breadcrumbs = canAccessPage
    ? getBreadcrumbs(pathname)
    : [{ label: "Access restricted" }];

  const initials = useMemo(() => getInitials(userEmail), [userEmail]);

  if (sessionVerificationUnavailable) {
    return <SessionVerificationUnavailableState onRetry={() => setSessionCheckAttempt((attempt) => attempt + 1)} />;
  }

  if (!authReady) {
    return <LoadingState />;
  }

  return (
    <WorkspaceAccessContext.Provider value={accessValue}>
      <div className="flex min-h-screen" style={{ background: "var(--surface-ground)" }}>
        {sidebarOpen && (
          <div
            className="fixed inset-0 z-40 lg:hidden"
            style={{
              background: "var(--surface-overlay)",
              animation: "fadeIn var(--duration-fast) ease-out both",
            }}
            onClick={() => setSidebarOpen(false)}
            aria-hidden="true"
          />
        )}

        <aside
          className={clsx(
            "fixed inset-y-0 left-0 z-50 flex h-screen flex-col",
            "lg:sticky lg:top-0 lg:z-40",
            "transition-all duration-300 ease-in-out",
            sidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0",
            isCollapsed ? "w-[80px]" : "w-[260px]",
          )}
          style={{
            background: "var(--surface-sidebar)",
            borderRight: "1px solid var(--border-subtle)",
          }}
        >
          <div
            className={clsx(
              "flex items-center gap-3 h-16 flex-shrink-0 transition-all px-5",
              isCollapsed && "justify-center px-0",
            )}
            style={{ borderBottom: "1px solid var(--border-subtle)" }}
          >
            <div
              className="flex items-center justify-center w-8 h-8 rounded-[var(--radius-lg)] flex-shrink-0"
              style={{ background: "var(--primary-600)" }}
            >
              <Package size={16} strokeWidth={2} color="white" />
            </div>
            {!isCollapsed && (
              <span
                className="text-lg font-bold tracking-tight animate-in fade-in slide-in-from-left-2 duration-300"
                style={{
                  color: "var(--text-primary)",
                  fontFamily: "var(--font-display)",
                }}
              >
                Al-raxma
              </span>
            )}

            {!sidebarOpen && (
              <button
                type="button"
                onClick={() => setIsCollapsed(!isCollapsed)}
                className={clsx(
                  "hidden lg:flex ml-auto rounded-[var(--radius-md)] p-1 hover:bg-[var(--gray-100)] text-[var(--text-tertiary)]",
                  isCollapsed && "ml-0",
                )}
              >
                <Menu size={16} />
              </button>
            )}

            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              className="ml-auto rounded-[var(--radius-md)] p-1 lg:hidden"
              style={{ color: "var(--text-tertiary)" }}
              aria-label="Close sidebar"
            >
              <X size={18} />
            </button>
          </div>

          <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
            {accessibleNavGroups.map((group) => (
              <div key={group.label}>
                <p
                  className={clsx(
                    "px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-widest transition-all",
                    isCollapsed ? "opacity-0 h-0 overflow-hidden" : "opacity-100",
                  )}
                  style={{ color: "var(--text-tertiary)" }}
                >
                  {group.label}
                </p>
                <div className="space-y-0.5">
                  {group.items.map((item) => {
                    const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        className={clsx(
                          "nx-nav-item flex items-center gap-3 rounded-[var(--radius-md)] px-3 py-2 text-[13px] font-medium transition-colors group relative focus-visible:outline-none",
                          active && "nx-nav-item--active",
                          isCollapsed && "justify-center",
                        )}
                        title={isCollapsed ? item.label : ""}
                        style={{ transitionDuration: "var(--duration-normal)" }}
                      >
                        <span className="flex-shrink-0 transition-transform group-hover:translate-x-px">
                          {item.icon}
                        </span>
                        {!isCollapsed && (
                          <span className="animate-in fade-in slide-in-from-left-1 duration-300">
                            {item.label}
                          </span>
                        )}
                      </Link>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>

          <div
            className="flex-shrink-0 px-3 py-3"
            style={{ borderTop: "1px solid var(--border-subtle)" }}
          >
            <div
              className={clsx(
                "flex items-center gap-3 rounded-[var(--radius-lg)] px-3 py-2.5",
                isCollapsed && "justify-center",
              )}
            >
              <div
                className="flex items-center justify-center w-9 h-9 rounded-full flex-shrink-0 text-xs font-bold transition-all"
                style={{
                  background: "var(--primary-100)",
                  color: "var(--primary-700)",
                }}
              >
                {initials}
              </div>
              {!isCollapsed && (
                <div className="flex-1 min-w-0 animate-in fade-in slide-in-from-left-2">
                  <p
                    className="text-sm font-medium truncate"
                    style={{ color: "var(--text-primary)" }}
                  >
                    {userEmail || "Loading..."}
                  </p>
                  <p
                    className="text-xs capitalize truncate"
                    style={{ color: "var(--text-tertiary)" }}
                  >
                    {userRole || "-"}
                  </p>
                </div>
              )}
              {!isCollapsed && (
                <button
                  type="button"
                  onClick={handleLogout}
                  disabled={loggingOut}
                  className="flex-shrink-0 rounded-[var(--radius-md)] p-1.5 transition-colors disabled:cursor-wait disabled:opacity-60"
                  style={{ color: "var(--text-tertiary)" }}
                  onMouseEnter={(event) => {
                    event.currentTarget.style.background = "var(--danger-50)";
                    event.currentTarget.style.color = "var(--danger-500)";
                  }}
                  onMouseLeave={(event) => {
                    event.currentTarget.style.background = "transparent";
                    event.currentTarget.style.color = "var(--text-tertiary)";
                  }}
                  aria-label={loggingOut ? "Logging out" : "Log out"}
                  title={loggingOut ? "Logging out" : "Log out"}
                >
                  <LogOut size={16} />
                </button>
              )}
            </div>
          </div>
        </aside>

        <div className="flex-1 flex flex-col min-w-0">
          <header
            className="sticky top-0 z-30 flex items-center justify-between gap-4 px-5 h-16 flex-shrink-0 lg:px-8"
            style={{
              background: "var(--surface-header)",
              borderBottom: "1px solid var(--border-subtle)",
              backdropFilter: "var(--backdrop-blur)",
            }}
          >
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                className="flex-shrink-0 rounded-[var(--radius-md)] p-1.5 lg:hidden"
                style={{ color: "var(--text-secondary)" }}
                aria-label="Open sidebar"
              >
                <Menu size={20} />
              </button>

              <div className="flex items-center gap-1.5 min-w-0">
                {breadcrumbs.map((crumb, index) => (
                  <span key={crumb.label} className="flex items-center gap-1.5 min-w-0">
                    {index > 0 && (
                      <ChevronRight
                        size={14}
                        style={{ color: "var(--text-tertiary)" }}
                        className="flex-shrink-0"
                      />
                    )}
                    {crumb.href && index < breadcrumbs.length - 1 ? (
                      <Link
                        href={crumb.href}
                        className="text-sm font-medium truncate transition-colors"
                        style={{ color: "var(--text-tertiary)" }}
                        onMouseEnter={(event) => {
                          event.currentTarget.style.color = "var(--text-primary)";
                        }}
                        onMouseLeave={(event) => {
                          event.currentTarget.style.color = "var(--text-tertiary)";
                        }}
                      >
                        {crumb.label}
                      </Link>
                    ) : (
                      <span
                        className="text-sm font-semibold truncate"
                        style={{
                          color: "var(--text-primary)",
                          fontFamily: "var(--font-display)",
                        }}
                      >
                        {crumb.label}
                      </span>
                    )}
                  </span>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-2">
              {canSeeApprovalNotifications && (
                <div className="relative">
                  <button
                    type="button"
                    className="relative flex-shrink-0 rounded-[var(--radius-md)] p-2 transition-colors"
                    style={{
                      background: approvalDropdownOpen ? "var(--primary-50)" : "var(--surface-muted)",
                      border: "1px solid var(--border-default)",
                      color: approvalDropdownOpen ? "var(--primary-700)" : "var(--text-secondary)",
                    }}
                    onClick={openApprovalDropdown}
                    aria-label={`Approvals waiting${pendingApprovalCount ? `: ${pendingApprovalCount}` : ""}`}
                    aria-expanded={approvalDropdownOpen}
                  >
                    <Bell size={18} />
                    {approvalBadgeCount(pendingApprovalCount) > 0 && (
                      <span className="absolute -right-1 -top-1 flex min-h-4 min-w-4 items-center justify-center rounded-full bg-[var(--danger-600)] px-1 text-[10px] font-bold leading-4 text-white ring-2 ring-[var(--surface-card)]">
                        {approvalBadgeCount(pendingApprovalCount) > 99 ? "99+" : approvalBadgeCount(pendingApprovalCount)}
                      </span>
                    )}
                  </button>
                  {approvalDropdownOpen && (
                    <div className="absolute right-0 top-12 z-50 w-[min(22rem,calc(100vw-2rem))] overflow-hidden rounded-xl border border-[var(--border-default)] bg-[var(--surface-card)] shadow-[var(--shadow-xl)]">
                      <div className="border-b border-[var(--border-subtle)] px-4 py-3">
                        <p className="text-sm font-bold text-[var(--text-primary)]">Approvals Waiting</p>
                        <p className="mt-0.5 text-xs text-[var(--text-tertiary)]">{pendingApprovalCount} pending review{pendingApprovalCount === 1 ? "" : "s"}</p>
                      </div>
                      <div className="max-h-[min(28rem,70vh)] overflow-y-auto p-2">
                        {pendingApprovalCount === 0 ? (
                          <p className="px-3 py-6 text-center text-sm text-[var(--text-secondary)]">No approvals waiting</p>
                        ) : (
                          <div className="space-y-3">
                            {approvalOrders.length > 0 && (
                              <section>
                                <p className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Purchase Orders</p>
                                {approvalOrders.map((order) => (
                                  <button key={order.id} type="button" className="w-full rounded-lg px-3 py-3 text-left transition-colors hover:bg-[var(--gray-50)]" onClick={() => reviewApproval(order.id)}>
                                    <div className="flex items-start justify-between gap-3"><div className="min-w-0"><p className="truncate text-sm font-bold text-[var(--text-primary)]">{order.order_no}</p><p className="truncate text-xs text-[var(--text-secondary)]">{order.supplier_name ?? "Supplier"}</p></div><span className="flex-shrink-0 text-xs font-bold text-[var(--text-primary)]">${Number(order.order_total ?? 0).toFixed(2)}</span></div>
                                    <p className="mt-1 text-[11px] text-[var(--text-tertiary)]">Created by: {order.created_by_email ?? "Unknown"}</p>
                                    <span className="mt-2 inline-flex text-xs font-semibold text-[var(--primary-700)]">Review <ChevronRight size={13} className="ml-0.5" /></span>
                                  </button>
                                ))}
                              </section>
                            )}
                            {discountApprovalRequests.length > 0 && (
                              <section>
                                <p className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Discount Requests</p>
                                {discountApprovalRequests.map((discountRequest) => (
                                  <button key={discountRequest.id} type="button" className="w-full rounded-lg px-3 py-3 text-left transition-colors hover:bg-[var(--gray-50)]" onClick={() => openDiscountRequestReview(discountRequest)}>
                                    <div className="flex items-start justify-between gap-3"><div className="min-w-0"><p className="truncate text-sm font-bold text-[var(--text-primary)]">{discountRequest.cashier_name}</p><p className="truncate text-xs text-[var(--text-secondary)]">Cart: ${Number(discountRequest.cart_subtotal).toFixed(2)} · Request: ${Number(discountRequest.requested_discount).toFixed(2)}</p></div><span className="flex-shrink-0 text-xs font-semibold text-[var(--primary-700)]">Review</span></div>
                                    <p className="mt-1 line-clamp-2 text-[11px] text-[var(--text-tertiary)]">{discountRequest.reason}</p>
                                    <p className="mt-1 text-[11px] text-[var(--text-tertiary)]">Requested: {new Date(discountRequest.requested_at).toLocaleString()}</p>
                                  </button>
                                ))}
                              </section>
                            )}
                            {returnExchangeApprovalRequests.length > 0 && (
                              <section>
                                <p className="px-2 pb-1 text-[10px] font-bold uppercase tracking-wider text-[var(--text-tertiary)]">Return / Exchange Requests</p>
                                {returnExchangeApprovalRequests.map((request) => (
                                  <button key={request.id} type="button" className="w-full rounded-lg px-3 py-3 text-left transition-colors hover:bg-[var(--gray-50)]" onClick={() => { setApprovalDropdownOpen(false); setSelectedReturnExchangeRequest(request); }}>
                                    <div className="flex items-start justify-between gap-3"><div className="min-w-0"><p className="truncate text-sm font-bold text-[var(--text-primary)]">{request.receipt_no}</p><p className="truncate text-xs text-[var(--text-secondary)]">{request.cashier_name} · {request.condition.replaceAll("_", " ")}</p></div><span className="flex-shrink-0 text-xs font-semibold text-[var(--primary-700)]">Review</span></div>
                                    <p className="mt-1 text-[11px] text-[var(--text-tertiary)]">{request.reason}</p>
                                  </button>
                                ))}
                              </section>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}
              <button
                type="button"
                className="flex-shrink-0 rounded-[var(--radius-md)] p-2 transition-colors"
                style={{
                  background: "var(--surface-muted)",
                  border: "1px solid var(--border-default)",
                  color: "var(--text-secondary)",
                }}
                onMouseEnter={(event) => {
                  event.currentTarget.style.borderColor = "var(--border-strong)";
                  event.currentTarget.style.color = "var(--text-primary)";
                }}
                onMouseLeave={(event) => {
                  event.currentTarget.style.borderColor = "var(--border-default)";
                  event.currentTarget.style.color = "var(--text-secondary)";
                }}
                title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                onClick={toggleTheme}
              >
                {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
              </button>
            </div>
          </header>

          <DiscountApprovalReviewModal
            discountRequest={selectedDiscountRequest}
            isReviewing={reviewingDiscountRequest}
            onClose={() => {
              if (!reviewingDiscountRequest) setSelectedDiscountRequest(null);
            }}
            onApprove={() => reviewDiscountRequest(true)}
            onReject={(reason) => reviewDiscountRequest(false, reason)}
          />
          <ReturnExchangeApprovalReviewModal
            request={selectedReturnExchangeRequest}
            reviewing={reviewingReturnExchangeRequest}
            onClose={() => { if (!reviewingReturnExchangeRequest) setSelectedReturnExchangeRequest(null); }}
            onApprove={() => reviewReturnExchangeRequest(true)}
            onReject={(reason) => reviewReturnExchangeRequest(false, reason)}
          />

          <div className="px-5 pt-6 pb-2 lg:px-8">
            <h1
              className="text-xl font-bold tracking-tight lg:text-2xl"
              style={{
                color: "var(--text-primary)",
                fontFamily: "var(--font-display)",
              }}
            >
              {pageTitle}
            </h1>
          </div>

          <main className="flex-1 px-5 py-4 lg:px-8">
            {canAccessPage ? (
              <div className="nx-page-enter">{children}</div>
            ) : (
              <AccessDeniedState
                pageTitle={getPageTitle(pathname)}
                requiredPermission={routePermission}
                allowedHref={firstAllowedHref}
              />
            )}
          </main>
        </div>

      </div>
    </WorkspaceAccessContext.Provider>
  );
}
