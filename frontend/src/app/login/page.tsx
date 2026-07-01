"use client";

import { Button, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { getErrorMessage } from "@/lib/types";
import { Package, Shield } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");

    try {
      const result = await api.login({ email, password });
      const role = result.user?.role ?? "admin";
      const landingRoutes: Record<string, string> = {
        admin: "/dashboard",
        manager: "/dashboard",
        clerk: "/products",
        cashier: "/cashier",
      };
      router.push(landingRoutes[role] || "/dashboard");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      className="flex min-h-screen"
      style={{ background: "var(--surface-ground)" }}
    >
      {/* ── Left Panel: Brand ── */}
      <div
        className="hidden lg:flex lg:flex-col lg:justify-between lg:w-[48%] xl:w-[44%] p-10 xl:p-14"
        style={{
          background:
            "radial-gradient(circle at top left, rgba(255,255,255,0.12), transparent 24%), radial-gradient(circle at 80% 18%, rgba(246,229,187,0.18), transparent 26%), linear-gradient(145deg, var(--primary-700) 0%, var(--primary-900) 100%)",
        }}
      >
        <div>
          {/* Logo */}
          <div className="flex items-center gap-3">
            <div
              className="flex items-center justify-center w-10 h-10 rounded-[var(--radius-lg)]"
              style={{ background: "rgba(255,255,255,0.15)" }}
            >
              <Package size={20} strokeWidth={2} color="white" />
            </div>
            <span
              className="text-xl font-bold tracking-tight text-white"
              style={{ fontFamily: "var(--font-display)" }}
            >
              Al-raxma
            </span>
          </div>

          {/* Hero text */}
          <div className="mt-16 max-w-md">
            <h1
              className="text-4xl xl:text-5xl font-bold leading-[1.15] text-white"
              style={{ fontFamily: "var(--font-display)" }}
            >
              Inventory control,{" "}
              <span style={{ color: "var(--primary-200)" }}>simplified.</span>
            </h1>
            <p
              className="mt-5 text-base leading-relaxed"
              style={{ color: "rgba(255,255,255,0.7)" }}
            >
              Manage your entire warehouse, sales, and team from one unified
              workspace. Real-time stock tracking, smart insights, and
              professional reports.
            </p>
          </div>

          {/* Feature pills */}
          <div className="mt-10 flex flex-wrap gap-2.5">
            {[
              "Real-time Stock",
              "Live Signals",
              "POS Register",
              "Reports",
              "Role-based Access",
            ].map((feature) => (
              <span
                key={feature}
                className="rounded-full px-3.5 py-1.5 text-xs font-medium"
                style={{
                  background: "rgba(255,255,255,0.1)",
                  color: "rgba(255,255,255,0.85)",
                  border: "1px solid rgba(255,255,255,0.12)",
                }}
              >
                {feature}
              </span>
            ))}
          </div>
        </div>

        {/* Bottom info */}
        <div className="flex items-center gap-2 mt-10">
          <Shield size={14} style={{ color: "rgba(255,255,255,0.5)" }} />
          <span
            className="text-xs"
            style={{ color: "rgba(255,255,255,0.5)" }}
          >
            Encrypted end-to-end · Session-based auth · Role-based permissions
          </span>
        </div>
      </div>

      {/* ── Right Panel: Form ── */}
      <div className="flex-1 flex items-center justify-center p-6 lg:p-12">
        <div className="w-full max-w-[400px]">
          {/* Mobile logo */}
          <div className="flex items-center gap-2.5 mb-10 lg:hidden">
            <div
              className="flex items-center justify-center w-9 h-9 rounded-[var(--radius-lg)]"
              style={{ background: "var(--primary-600)" }}
            >
              <Package size={18} strokeWidth={2} color="white" />
            </div>
            <span
              className="text-lg font-bold tracking-tight"
              style={{
                color: "var(--text-primary)",
                fontFamily: "var(--font-display)",
              }}
            >
              Al-raxma
            </span>
          </div>

          <h2
            className="text-2xl font-bold tracking-tight"
            style={{
              color: "var(--text-primary)",
              fontFamily: "var(--font-display)",
            }}
          >
            Welcome back
          </h2>
          <p
            className="mt-1.5 text-sm"
            style={{ color: "var(--text-secondary)" }}
          >
            Sign in to your workspace to continue
          </p>

          <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
            <Input
              label="Email"
              id="login-email"
              type="email"
              placeholder="you@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoComplete="email"
              autoFocus
            />

            <Input
              label="Password"
              id="login-password"
              type="password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              autoComplete="current-password"
            />

            {error && (
              <div
                className="rounded-[var(--radius-lg)] px-4 py-3 text-sm font-medium"
                style={{
                  background: "var(--danger-50)",
                  border: "1px solid var(--danger-100)",
                  color: "var(--danger-700)",
                }}
              >
                {error}
              </div>
            )}

            <Button
              type="submit"
              loading={loading}
              className="!w-full !py-3"
              size="lg"
            >
              Sign in
            </Button>
          </form>

          <div
            className="mt-6 flex items-center gap-3"
            style={{ color: "var(--text-tertiary)" }}
          >
            <div
              className="flex-1 h-px"
              style={{ background: "var(--border-default)" }}
            />
            <span className="text-xs">OR</span>
            <div
              className="flex-1 h-px"
              style={{ background: "var(--border-default)" }}
            />
          </div>

          <p
            className="mt-6 text-center text-sm"
            style={{ color: "var(--text-secondary)" }}
          >
            Cashier terminal login?{" "}
            <Link
              href="/cashier-login"
              className="font-semibold transition-colors"
              style={{ color: "var(--primary-600)" }}
              onMouseEnter={(e) => {
                e.currentTarget.style.color = "var(--primary-700)";
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.color = "var(--primary-600)";
              }}
            >
              Go to cashier portal
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
