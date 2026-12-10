"use client";

import { documentFileUrl, type Citation } from "@/lib/api";

type Props = { citation: Citation | null; onClose: () => void };

/** Panneau latéral : le passage cité, pour que l'utilisateur vérifie la réponse. */
export function SourcePanel({ citation, onClose }: Props) {
  if (!citation) {
    return (
      <aside className="rounded-xl border border-dashed border-slate-300 p-6 text-sm text-slate-500">
        Cliquez sur un numéro de citation dans une réponse pour voir le passage exact du
        document d&apos;où vient l&apos;information.
      </aside>
    );
  }
  return (
    <aside
      data-testid="source-panel"
      className="flex flex-col gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold tracking-wide text-indigo-600 uppercase">
            Source [{citation.n}]
          </p>
          <h2 className="mt-1 text-lg font-semibold">{citation.document_title}</h2>
          <p className="text-sm text-slate-500">
            {citation.filename} · {citation.location}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="text-slate-400 hover:text-slate-700"
          aria-label="Fermer la source"
        >
          ✕
        </button>
      </div>
      <blockquote className="border-l-4 border-indigo-300 bg-indigo-50/50 px-4 py-3 text-sm leading-6 whitespace-pre-wrap">
        {citation.excerpt}
      </blockquote>
      <a
        href={documentFileUrl(citation.document_id)}
        target="_blank"
        rel="noreferrer"
        className="self-start text-sm font-medium text-indigo-600 hover:underline"
      >
        Ouvrir le document d&apos;origine ↗
      </a>
    </aside>
  );
}
