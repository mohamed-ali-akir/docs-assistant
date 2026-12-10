// Client de l'API FastAPI (backend/src/docs_assistant/api/app.py).

import { SseParser } from "./sse";
import type { AnswerWarning } from "./warnings";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "/api/proxy";

export type Citation = {
  n: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  filename: string;
  page: number | null;
  section: string | null;
  location: string;
  excerpt: string;
};

export type ChatResult = {
  answer: string;
  citations: Citation[];
  refused: boolean;
  warnings: AnswerWarning[];
};

export type DocumentItem = {
  id: string;
  title: string;
  filename: string;
  fmt: string;
  chunk_count: number;
  size_bytes: number;
  updated_at: string;
};

export type DocumentPage = { total: number; items: DocumentItem[] };

export type UploadResult = {
  filename: string;
  outcome: "added" | "updated" | "unchanged" | "duplicate" | "failed";
  chunks: number;
};

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = await response.json();
    return typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  } catch {
    return `${response.status} ${response.statusText}`;
  }
}

/** Pose une question ; `onToken` reçoit le texte au fil de l'eau, la promesse le résultat vérifié. */
export async function askQuestion(
  question: string,
  onToken: (text: string) => void,
  signal?: AbortSignal,
): Promise<ChatResult> {
  const response = await fetch(`${API_URL}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
    signal,
  });
  if (!response.ok || !response.body) throw new Error(await errorMessage(response));

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const event of parser.push(value)) {
      const data = JSON.parse(event.data);
      if (event.event === "token") onToken(data.text);
      else if (event.event === "done") {
        await reader.cancel();
        return data as ChatResult;
      }
      else if (event.event === "error") throw new Error(data.message);
    }
  }
  throw new Error("La réponse s'est interrompue avant la fin.");
}

export async function listDocuments(
  q: string,
  offset: number,
  limit = 20,
  signal?: AbortSignal,
): Promise<DocumentPage> {
  const params = new URLSearchParams({ q, offset: String(offset), limit: String(limit) });
  const response = await fetch(`${API_URL}/documents?${params}`, { signal });
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

export async function uploadDocument(file: File): Promise<UploadResult> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch(`${API_URL}/documents`, { method: "POST", body });
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

export async function deleteDocument(documentId: string): Promise<{ id: string; title: string; deleted: boolean }> {
  const response = await fetch(`${API_URL}/documents/${documentId}`, { method: "DELETE" });
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

export function documentFileUrl(documentId: string): string {
  return `${API_URL}/documents/${documentId}/file`;
}
