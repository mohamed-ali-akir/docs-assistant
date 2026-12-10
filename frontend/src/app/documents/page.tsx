"use client";

import { useEffect, useState } from "react";

import {
  deleteDocument,
  documentFileUrl,
  listDocuments,
  uploadDocument,
  type DocumentPage,
  type UploadResult,
} from "@/lib/api";
import { formatSize } from "@/lib/format";

const PAGE_SIZE = 20;

const OUTCOME_LABEL: Record<UploadResult["outcome"], string> = {
  added: "ajouté et indexé",
  updated: "mis à jour",
  unchanged: "déjà indexé, inchangé",
  duplicate: "doublon d'un document existant, ignoré",
  failed: "échec",
};

export default function DocumentsPage() {
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<DocumentPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [upload, setUpload] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  // Une requête par (filtre, page, rechargement) ; la précédente est annulée, donc une
  // réponse lente ne peut jamais écraser une réponse plus récente.
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await listDocuments(query, offset, PAGE_SIZE, controller.signal);
        if (offset > 0 && offset >= result.total) {
          // La liste a raccourci : on revient à la dernière page qui existe.
          setOffset(Math.max(0, Math.floor((result.total - 1) / PAGE_SIZE) * PAGE_SIZE));
          return;
        }
        setPage(result);
        setError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : String(err));
      }
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, offset, reloadKey]);

  async function onDelete(id: string, title: string) {
    if (!window.confirm(`Supprimer définitivement « ${title} » et ses passages ?`)) return;
    setUpload(`Suppression de ${title}…`);
    try {
      await deleteDocument(id);
      setUpload(`Document supprimé : ${title}`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setUpload(`Échec de suppression : ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function onFile(file: File | undefined) {
    if (!file) return;
    setUpload(`Indexation de ${file.name}…`);
    try {
      const result = await uploadDocument(file);
      setUpload(`${result.filename} : ${OUTCOME_LABEL[result.outcome]} (${result.chunks} passages)`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setUpload(`Échec : ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold">Documents indexés</h1>
          <p className="text-sm text-slate-500">
            {page ? `${page.total} document(s)` : "Chargement…"} · PDF, DOCX, Markdown, HTML, TXT
          </p>
        </div>
        <label className="cursor-pointer rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white focus-within:ring-2 focus-within:ring-indigo-300 hover:bg-indigo-700">
          Ajouter un document
          <input
            type="file"
            className="sr-only"
            accept=".pdf,.docx,.md,.markdown,.html,.htm,.txt"
            onChange={(e) => {
              onFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
      </div>

      {upload && (
        <p className="rounded-lg bg-indigo-50 px-4 py-2 text-sm text-indigo-800" role="status">
          {upload}
        </p>
      )}

      <input
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setOffset(0);
        }}
        placeholder="Filtrer par titre…"
        aria-label="Filtrer par titre"
        className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 outline-none focus:border-indigo-500"
      />

      {error && <p className="text-sm text-red-600">API injoignable : {error}</p>}

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-slate-500">
            <tr>
              <th className="px-4 py-2 font-medium">Titre</th>
              <th className="px-4 py-2 font-medium">Fichier</th>
              <th className="px-4 py-2 text-right font-medium">Passages</th>
              <th className="px-4 py-2 text-right font-medium">Taille</th>
              <th className="px-4 py-2 text-right font-medium">Action</th>
            </tr>
          </thead>
          <tbody>
            {page?.items.map((doc) => (
              <tr key={doc.id} className="border-t border-slate-100">
                <td className="px-4 py-2">
                  <a
                    href={documentFileUrl(doc.id)}
                    target="_blank"
                    rel="noreferrer"
                    className="hover:text-indigo-700 hover:underline"
                  >
                    {doc.title}
                  </a>
                </td>
                <td className="px-4 py-2 text-slate-500">
                  <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs uppercase">
                    {doc.fmt}
                  </span>
                  {doc.filename}
                </td>
                <td className="px-4 py-2 text-right tabular-nums">{doc.chunk_count}</td>
                <td className="px-4 py-2 text-right text-slate-500 tabular-nums">
                  {formatSize(doc.size_bytes)}
                </td>
                <td className="px-4 py-2 text-right">
                  <button
                    type="button"
                    onClick={() => onDelete(doc.id, doc.title)}
                    className="rounded-md px-2 py-1 text-xs text-slate-500 hover:bg-red-50 hover:text-red-700"
                    aria-label={`Supprimer ${doc.title}`}
                  >
                    Supprimer
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {page && page.total > PAGE_SIZE && (
        <div className="flex items-center justify-center gap-4 text-sm">
          <button
            type="button"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            className="rounded-lg border px-3 py-1 disabled:opacity-40"
          >
            Précédent
          </button>
          <span className="text-slate-500">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, page.total)} sur {page.total}
          </span>
          <button
            type="button"
            disabled={offset + PAGE_SIZE >= page.total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
            className="rounded-lg border px-3 py-1 disabled:opacity-40"
          >
            Suivant
          </button>
        </div>
      )}
    </div>
  );
}
