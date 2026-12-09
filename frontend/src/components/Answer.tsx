"use client";

import type { Citation } from "@/lib/api";
import { splitCitations } from "@/lib/sse";

type Props = {
  text: string;
  citations: Citation[];
  selected: number | null;
  onSelect: (n: number) => void;
};

/** Texte de la réponse, où chaque [n] devient un bouton qui ouvre la source. */
export function Answer({ text, citations, selected, onSelect }: Props) {
  const known = new Set(citations.map((c) => c.n));
  return (
    <p className="leading-7 whitespace-pre-wrap">
      {splitCitations(text).map((part, i) =>
        part.kind === "text" ? (
          <span key={i}>{part.text}</span>
        ) : known.has(part.n) ? (
          <button
            key={i}
            type="button"
            data-testid={`citation-${part.n}`}
            onClick={() => onSelect(part.n)}
            className={`mx-0.5 rounded px-1.5 py-0.5 align-baseline text-xs font-semibold transition ${
              selected === part.n
                ? "bg-indigo-600 text-white"
                : "bg-indigo-100 text-indigo-700 hover:bg-indigo-200"
            }`}
            aria-label={`Voir la source ${part.n}`}
          >
            {part.n}
          </button>
        ) : (
          <span key={i}>[{part.n}]</span>
        ),
      )}
    </p>
  );
}
