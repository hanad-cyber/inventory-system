import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const publicRoutes = ["/login", "/cashier-login", "/api", "/_next"];

const roleRouteAccess: Record<string, string[]> = {
  admin: ["/"],
  manager: ["/dashboard", "/products", "/suppliers", "/inventory", "/analytics", "/reports", "/settings/users"],
  clerk: ["/products", "/suppliers", "/inventory"],
  cashier: ["/cashier", "/pos"],
};

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  if (publicRoutes.some((route) => pathname.startsWith(route))) {
    return NextResponse.next();
  }

  if (pathname.includes(".") && !pathname.startsWith("/api")) {
    return NextResponse.next();
  }

  const accessToken = request.cookies.get("access_token")?.value;
  const refreshToken = request.cookies.get("refresh_token")?.value;

  if (!accessToken && !refreshToken) {
    const loginUrl = pathname.startsWith("/cashier") ? "/cashier-login" : "/login";
    return NextResponse.redirect(new URL(loginUrl, request.url));
  }

  let userRole: string | null = null;
  if (accessToken) {
    try {
      const payload = JSON.parse(atob(accessToken.split(".")[1]));
      userRole = typeof payload.role === "string" ? payload.role : null;
    } catch {
      // Backend auth will reject malformed tokens.
    }
  }

  if (userRole) {
    const allowedRoutes = roleRouteAccess[userRole] || [];

    if (userRole === "admin") {
      return NextResponse.next();
    }

    const isAllowed = allowedRoutes.some((route) => pathname === route || pathname.startsWith(`${route}/`));

    if (!isAllowed) {
      const defaultRoutes: Record<string, string> = {
        manager: "/dashboard",
        clerk: "/products",
        cashier: "/cashier",
      };
      return NextResponse.redirect(new URL(defaultRoutes[userRole] || "/login", request.url));
    }
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/((?!api|_next/static|_next/image|favicon.ico|.*\\.).*)",
  ],
};
