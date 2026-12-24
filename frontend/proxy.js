import { NextResponse } from "next/server";

const PROTECTED_PREFIXES = [
  "/dashboard",
  "/contracts",
  "/reviews",
  "/negotiation",
  "/comparison",
  "/obligations",
  "/playbooks",
  "/agent-activity",
  "/approvals",
  "/audit",
  "/settings",
];

export function proxy(request) {
  const session = request.cookies.get("session");
  const { pathname } = request.nextUrl;
  const isProtected = PROTECTED_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)
  );

  if (isProtected && !session) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    "/dashboard/:path*",
    "/contracts/:path*",
    "/reviews/:path*",
    "/negotiation/:path*",
    "/comparison/:path*",
    "/obligations/:path*",
    "/playbooks/:path*",
    "/agent-activity/:path*",
    "/approvals/:path*",
    "/audit/:path*",
    "/settings/:path*",
  ],
};
