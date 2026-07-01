import type { Metadata, Viewport } from "next";
import { Inter, Manrope, Sora } from "next/font/google";
import { Suspense } from "react";
import { Providers } from "@/components/Providers";
import { ErrorBoundary } from "@/components/error-boundary";
import { NavigationLoader } from "@/components/navigation-loader";
import "./globals.css";

const sora = Sora({
  variable: "--font-sora",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "Al-raxma Inventory",
  description: "Modern inventory, cashier, and operations workspace.",
  icons: {
    icon: "/assets/brand/icon.svg",
  },
  manifest: "/manifest.json",
};

export const viewport: Viewport = {
  themeColor: "#1d4ed8",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body
        className={`${sora.variable} ${inter.variable} ${manrope.variable} min-h-screen antialiased`}
      >
        <ErrorBoundary>
          <Suspense fallback={null}>
            <NavigationLoader />
          </Suspense>
          <Providers>{children}</Providers>
        </ErrorBoundary>
      </body>
    </html>
  );
}
