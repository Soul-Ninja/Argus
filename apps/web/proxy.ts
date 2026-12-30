import { NextResponse, type NextRequest } from "next/server";

// The browser talks to one origin, so the session cookie stays HttpOnly and SameSite=Strict.
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  return NextResponse.rewrite(new URL(pathname + search, process.env.ARGUS_API_URL ?? "http://127.0.0.1:8000"));
}

export const config = { matcher: "/v1/:path*" };
