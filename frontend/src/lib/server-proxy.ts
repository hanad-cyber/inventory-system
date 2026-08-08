import { NextRequest, NextResponse } from "next/server";

const proxyTarget = (process.env.INTERNAL_API_PROXY_TARGET ?? "http://127.0.0.1:8000").replace(/\/$/, "");

const allowedRequestHeaders = new Set([
  "accept",
  "accept-language",
  "content-type",
  "content-length",
  "cookie",
  "origin",
  "referer",
  "user-agent",
  "x-csrftoken",
  "x-idempotency-key",
]);

const allowedResponseHeaders = new Set([
  "cache-control",
  "content-disposition",
  "content-length",
  "content-type",
  "etag",
  "expires",
  "last-modified",
  "location",
  "pragma",
  "x-content-type-options",
  "vary",
]);

function buildUpstreamUrl(request: NextRequest, prefix: string, path: string[] = []): string {
  const requestUrl = new URL(request.url);
  const normalizedPath = path.map((segment) => encodeURIComponent(segment)).join("/");
  const preserveTrailingSlash =
    path.length > 0 && request.nextUrl.pathname.endsWith("/");
  const upstreamUrl = new URL(
    `${proxyTarget}/${prefix}${normalizedPath ? `/${normalizedPath}` : ""}${preserveTrailingSlash ? "/" : ""}`,
  );
  upstreamUrl.search = requestUrl.search;
  return upstreamUrl.toString();
}

function buildUpstreamHeaders(request: NextRequest): Headers {
  const headers = new Headers();

  request.headers.forEach((value, key) => {
    if (!allowedRequestHeaders.has(key.toLowerCase())) {
      return;
    }

    headers.set(key, value);
  });

  return headers;
}

async function buildRequestBody(request: NextRequest): Promise<ArrayBuffer | undefined> {
  if (request.method === "GET" || request.method === "HEAD") {
    return undefined;
  }
  // Multipart uploads can be sent with chunked transfer encoding, where a
  // Content-Length is not available on the incoming Next.js request. Reading
  // the raw body for every non-GET request preserves those bytes unchanged.
  return request.arrayBuffer();
}

export async function proxyToBackend(
  request: NextRequest,
  prefix: string,
  path: string[] = [],
): Promise<NextResponse> {
  try {
    const upstreamResponse = await fetch(buildUpstreamUrl(request, prefix, path), {
      method: request.method,
      headers: buildUpstreamHeaders(request),
      body: await buildRequestBody(request),
      cache: "no-store",
      redirect: "manual",
    });

    const responseHeaders = new Headers();
    upstreamResponse.headers.forEach((value, key) => {
      if (allowedResponseHeaders.has(key.toLowerCase())) {
        responseHeaders.set(key, value);
      }
    });

    const response = new NextResponse(request.method === "HEAD" ? null : upstreamResponse.body, {
      status: upstreamResponse.status,
      statusText: upstreamResponse.statusText,
      headers: responseHeaders,
    });

    const setCookieHeaders =
      typeof (upstreamResponse.headers as Headers & { getSetCookie?: () => string[] }).getSetCookie === "function"
        ? (upstreamResponse.headers as Headers & { getSetCookie: () => string[] }).getSetCookie()
        : [];

    for (const cookie of setCookieHeaders) {
      response.headers.append("set-cookie", cookie);
    }

    return response;
  } catch {
    return NextResponse.json(
      {
        detail: `Cannot reach API at ${proxyTarget}/${prefix}. Ensure backend is running and reachable from the frontend server.`,
      },
      { status: 502 },
    );
  }
}
