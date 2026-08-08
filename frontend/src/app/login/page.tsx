"use client";

import { AuthSplitLayout } from "@/components/auth/AuthSplitLayout";
import { Button, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { AUTH_LOGIN_CONTENT } from "@/lib/auth-login-content";
import { getErrorMessage } from "@/lib/types";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const content = AUTH_LOGIN_CONTENT.workspace;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const result = await api.login({ email, password });
      const landingRoutes: Record<string, string> = { admin: "/dashboard", manager: "/dashboard", clerk: "/products", cashier: "/cashier" };
      router.push(landingRoutes[result.user?.role ?? "admin"] || "/dashboard");
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return <AuthSplitLayout accent="workspace" heading={content.heading} description={content.description} formHeading={content.formHeading} formSubtitle={content.formSubtitle} alternate={<>{content.alternatePrompt} <Link href="/cashier-login">{content.alternateAction}</Link></>}>
    <form className="space-y-5" onSubmit={handleSubmit}>
      <Input label="Email" id="login-email" type="email" placeholder="you@company.com" value={email} onChange={(event) => setEmail(event.target.value)} required autoComplete="email" autoFocus />
      <Input label="Password" id="login-password" type="password" placeholder="Enter your password" value={password} onChange={(event) => setPassword(event.target.value)} required autoComplete="current-password" />
      {error && <div className="rounded-[var(--radius-lg)] border border-[var(--danger-100)] bg-[var(--danger-50)] px-4 py-3 text-sm font-medium text-[var(--danger-700)]" role="alert">{error}</div>}
      <Button type="submit" loading={loading} className="!w-full !py-3" size="lg">Sign in</Button>
    </form>
  </AuthSplitLayout>;
}
