"use client";

import { AuthSplitLayout } from "@/components/auth/AuthSplitLayout";
import { Button, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { AUTH_LOGIN_CONTENT } from "@/lib/auth-login-content";
import { getErrorMessage } from "@/lib/types";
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
  const content = AUTH_LOGIN_CONTENT.cashier;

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

  return <AuthSplitLayout accent="cashier" label={content.label} heading={content.heading} description={content.description} formHeading={content.formHeading} formSubtitle={content.formSubtitle} alternate={<>{content.alternatePrompt} <Link href="/login">{content.alternateAction}</Link></>}>
    <form className="space-y-5" onSubmit={handleSubmit}>
      <Input label="Email" id="cashier-email" type="email" placeholder="you@company.com" value={email} onChange={(event) => setEmail(event.target.value)} required autoComplete="email" autoFocus />
      <Input label="Password" id="cashier-password" type="password" placeholder="Enter your password" value={password} onChange={(event) => setPassword(event.target.value)} required autoComplete="current-password" />
      <Input label="Cashier PIN" id="cashier-pin" type="password" placeholder="4 to 6-digit PIN" value={pin} onChange={(event) => setPin(event.target.value)} required maxLength={6} inputMode="numeric" autoComplete="off" />
      {error && <div className="rounded-[var(--radius-lg)] border border-[var(--danger-100)] bg-[var(--danger-50)] px-4 py-3 text-sm font-medium text-[var(--danger-700)]" role="alert">{error}</div>}
      <Button type="submit" loading={loading} variant="success" className="!w-full !py-3" size="lg">Enter Cashier Portal</Button>
    </form>
  </AuthSplitLayout>;
}
