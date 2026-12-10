import { afterEach, describe, expect, it, vi } from "vitest";

import { askQuestion, deleteDocument, documentFileUrl, listDocuments } from "./api";

afterEach(() => {
  vi.restoreAllMocks();
});

function sseResponse(payload: string, status = 200): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode(payload));
      controller.close();
    },
  });
  return new Response(stream, {
    status,
    headers: { "Content-Type": "text/event-stream" },
  });
}

describe("api client", () => {
  it("streams tokens and resolves with final verified done payload", async () => {
    const done = {
      answer: "Refunds within 30 days [1].",
      citations: [],
      refused: false,
      warnings: [],
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse(
        `event: token\ndata: {"text":"Refunds "}\n\nevent: done\ndata: ${JSON.stringify(done)}\n\n`,
      ),
    );
    const tokens: string[] = [];
    const result = await askQuestion("refund?", (t) => tokens.push(t));
    expect(tokens).toEqual(["Refunds "]);
    expect(result).toEqual(done);
  });

  it("throws server error message on SSE error event", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse(`event: error\ndata: {"message":"Service saturé"}\n\n`),
    );
    await expect(askQuestion("refund?", () => {})).rejects.toThrow("Service saturé");
  });

  it("calls DELETE /documents/{id} and builds file URL", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "abc", title: "Doc", deleted: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const res = await deleteDocument("abc");
    expect(res.deleted).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith("/api/proxy/documents/abc", {
      method: "DELETE",
    });
    expect(documentFileUrl("abc")).toBe("/api/proxy/documents/abc/file");
  });

  it("passes query and pagination params to listDocuments", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ total: 0, items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const page = await listDocuments("refund", 20, 10);
    expect(page.total).toBe(0);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/proxy/documents?q=refund&offset=20&limit=10",
      { signal: undefined },
    );
  });
});
