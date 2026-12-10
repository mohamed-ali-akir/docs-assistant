// Proxy serveur Next.js (BFF) vers l'API FastAPI.
// - Garde les clés Bearer (DA_API_KEY, DA_ADMIN_API_KEY) strictement côté serveur.
// - Permet de changer DA_API_URL à l'exécution (sans rebuild Docker).
// - Transmet les flux SSE (/chat) et les fichiers (/documents/{id}/file) sans tamponner.

import type { NextRequest } from "next/server";

const ALLOWED_ROOTS = new Set(["health", "ready", "chat", "documents", "chunks"]);
const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "content-security-policy",
  "x-content-type-options",
  "x-request-id",
  "retry-after",
  "cache-control",
];

function backendBaseUrl(): string {
  return (process.env.DA_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
}

function bearerTokenFor(method: string, root: string): string {
  const isAdminWrite = root === "documents" && (method === "POST" || method === "DELETE");
  const adminKey = (process.env.DA_ADMIN_API_KEY ?? "").trim();
  const apiKey = (process.env.DA_API_KEY ?? "").trim();
  if (isAdminWrite && adminKey) return adminKey;
  return apiKey;
}

function buildTargetUrl(segments: string[], search: string): string | null {
  if (segments.length === 0 || !ALLOWED_ROOTS.has(segments[0])) return null;
  if (segments.some((s) => !s || s === "." || s === ".." || s.includes("/") || s.includes("\\"))) {
    return null;
  }
  const encodedPath = segments.map((s) => encodeURIComponent(s)).join("/");
  return `${backendBaseUrl()}/${encodedPath}${search}`;
}

async function forward(
  request: NextRequest,
  context: RouteContext<"/api/proxy/[...path]">,
): Promise<Response> {
  const { path } = await context.params;
  const target = buildTargetUrl(path, request.nextUrl.search);
  if (!target) {
    return Response.json({ detail: "route non autorisée" }, { status: 404 });
  }

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const reqId = request.headers.get("x-request-id");
  if (reqId) headers.set("x-request-id", reqId);

  const token = bearerTokenFor(request.method, path[0]);
  if (token) headers.set("authorization", `Bearer ${token}`);

  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
    redirect: "manual",
  };
  if (request.method !== "GET" && request.method !== "HEAD" && request.body) {
    init.body = request.body;
    init.duplex = "half";
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    return Response.json({ detail: "API backend injoignable." }, { status: 502 });
  }

  const outHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const val = upstream.headers.get(name);
    if (val) outHeaders.set(name, val);
  }
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: outHeaders,
  });
}

export async function GET(request: NextRequest, context: RouteContext<"/api/proxy/[...path]">) {
  return forward(request, context);
}

export async function POST(request: NextRequest, context: RouteContext<"/api/proxy/[...path]">) {
  return forward(request, context);
}

export async function DELETE(request: NextRequest, context: RouteContext<"/api/proxy/[...path]">) {
  return forward(request, context);
}
