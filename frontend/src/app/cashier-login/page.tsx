"use client";

import { Button, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { getErrorMessage } from "@/lib/types";
import { Package, ShieldCheck, ShoppingCart } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

export default function CashierLoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");

    try {
      await api.cashierLogin({ email, password, pin });
      router.push("/cashier");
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
            "linear-gradient(145deg, var(--success-700) 0%, #053B30 100%)",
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

          {/* Hero */}
          <div className="mt-16 max-w-md">
            <div className="flex items-center gap-2 mb-4">
              <ShoppingCart size={16} style={{ color: "rgba(255,255,255,0.6)" }} />
              <span
                className="text-xs font-semibold uppercase tracking-widest"
                style={{ color: "rgba(255,255,255,0.6)" }}
              >
                Cashier Terminal
              </span>
            </div>
            <h1
              className="text-4xl xl:text-5xl font-bold leading-[1.15] text-white"
              style={{ fontFamily: "var(--font-display)" }}
            >
              Fast checkout,{" "}
              <span style={{ color: "#6EE7B7" }}>secure access.</span>
            </h1>
            <p
              className="mt-5 text-base leading-relaxed"
              style={{ color: "rgba(255,255,255,0.7)" }}
            >
              Dual verification with password and PIN ensures only authorized
              cashiers can process sales, returns, and shift operations.
            </p>
          </div>

          {/* Capabilities */}
          <div
            className="mt-10 rounded-[var(--radius-xl)] p-5"
            style={{
              background: "rgba(255,255,255,0.08)",
              border: "1px solid rgba(255,255,255,0.1)",
            }}
          >
            <p
              className="text-xs font-semibold uppercase tracking-widest mb-3"
              style={{ color: "rgba(255,255,255,0.5)" }}
            >
              Terminal Capabilities
            </p>
            <ul className="space-y-2">
              {[
                "Process sales & mixed payments",
                "Handle customer returns",
                "Open & close cash shifts",
                "Automatic cash reconciliation",
              ].map((item) => (
                <li
                  key={item}
                  className="flex items-center gap-2.5 text-sm"
                  style={{ color: "rgba(255,255,255,0.85)" }}
                >
                  <span
                    className="w-1.5 h-1.5 rounded-full flex-shrink-0"
                    style={{ background: "#6EE7B7" }}
                  />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="flex items-center gap-2 mt-10">
          <ShieldCheck size={14} style={{ color: "rgba(255,255,255,0.5)" }} />
          <span
            className="text-xs"
            style={{ color: "rgba(255,255,255,0.5)" }}
          >
            Dual-factor · PIN + Password · Shift accountability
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
              style={{ background: "var(--success-600)" }}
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
            Cashier Sign In
          </h2>
          <p
            className="mt-1.5 text-sm"
            style={{ color: "var(--text-secondary)" }}
          >
            Enter your credentials and cashier PIN
          </p>

          <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
            <Input
              label="Email"
              id="cashier-email"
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
              id="cashier-password"
              type="password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              autoComplete="current-password"
            />

            <Input
              label="Cashier PIN"
              id="cashier-pin"
              type="password"
              placeholder="4-digit PIN"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              required
              maxLength={6}
              helperText="Your assigned cashier PIN for terminal access"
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
              variant="success"
              className="!w-full !py-3"
              size="lg"
            >
              Enter Cashier Portal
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
            Need admin access?{" "}
            <Link
              href="/login"
              className="font-semibold transition-colors"
              style={{ color: "var(--primary-600)" }}
              onMouseEnter={(e) => {
                e.currentTarget.style.color = "var(--primary-700)";
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.color = "var(--primary-600)";
              }}
            >
              Back to workspace login
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
