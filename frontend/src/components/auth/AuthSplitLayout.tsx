import { Package } from "lucide-react";
import type { ReactNode } from "react";

type AuthAccent = "workspace" | "cashier";

type AuthSplitLayoutProps = {
  accent: AuthAccent;
  label?: string;
  heading: string;
  description: string;
  formHeading: string;
  formSubtitle: string;
  children: ReactNode;
  alternate: ReactNode;
};

export function AuthSplitLayout({
  accent,
  label,
  heading,
  description,
  formHeading,
  formSubtitle,
  children,
  alternate,
}: AuthSplitLayoutProps) {
  return (
    <main className={`auth-split auth-split--${accent}`}>
      <aside className="auth-split__brand" aria-label="Al-Raxma">
        <Brand />
        <div className="auth-split__intro">
          {label && <p className="auth-split__label">{label}</p>}
          <h1>{heading}</h1>
          <p>{description}</p>
        </div>
      </aside>

      <section className="auth-split__form-panel">
        <div className="auth-split__form-shell">
          <div className="auth-split__mobile-brand"><Brand /></div>
          <header>
            <h2>{formHeading}</h2>
            <p>{formSubtitle}</p>
          </header>
          {children}
          <div className="auth-split__alternate">{alternate}</div>
        </div>
      </section>
    </main>
  );
}

function Brand() {
  return (
    <div className="auth-split__brand-name">
      <span className="auth-split__logo" aria-hidden="true"><Package size={19} strokeWidth={2.2} /></span>
      <span>Al-Raxma</span>
    </div>
  );
}
