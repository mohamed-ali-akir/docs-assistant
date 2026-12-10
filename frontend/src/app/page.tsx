"use client";

import { useEffect, useRef, useState } from "react";

import { Answer } from "@/components/Answer";
import { Warnings } from "@/components/Warnings";
import { SourcePanel } from "@/components/SourcePanel";
import { askQuestion, type ChatResult } from "@/lib/api";

type Turn = {
  id: number;
  question: string;
  streamed: string;
  result: ChatResult | null;
  error: string | null;
};

const EXAMPLES = [
  "What's our refund policy?",
  "Combien de jours de télétravail par semaine ?",
  "What is the hotel limit per night in Paris?",
  "How fast must a security incident be reported?",
];

export default function ChatPage() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<{ turn: number; n: number } | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const nextId = useRef(0);
  const inFlight = useRef<AbortController | null>(null);

  // Quitter la page arrête la génération en cours (le modèle n'écrit plus pour rien).
  useEffect(() => () => inFlight.current?.abort(), []);

  useEffect(() => {
    // Corps entre accolades : scrollIntoView renvoie une Promise dans les navigateurs
    // récents, et un effet React ne doit renvoyer qu'une fonction de nettoyage.
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns]);

  function update(id: number, change: Partial<Turn>) {
    setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...change } : t)));
  }

  async function ask(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    const id = ++nextId.current;
    setTurns((all) => [...all, { id, question: q, streamed: "", result: null, error: null }]);
    setQuestion("");
    setBusy(true);
    let streamed = "";
    const controller = new AbortController();
    inFlight.current = controller;
    try {
      const result = await askQuestion(
        q,
        (token) => {
          streamed += token;
          update(id, { streamed });
        },
        controller.signal,
      );
      // Le texte final fait foi : citations vérifiées, ou refus.
      update(id, { result });
      if (result.citations.length) setSelected({ turn: id, n: result.citations[0].n });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        update(id, { error: "Génération interrompue." });
      } else {
        update(id, { error: err instanceof Error ? err.message : String(err) });
      }
    } finally {
      inFlight.current = null;
      setBusy(false);
    }
  }

  function stop() {
    inFlight.current?.abort();
  }

  const selectedTurn = turns.find((t) => t.id === selected?.turn);
  const selectedCitation =
    selectedTurn?.result?.citations.find((c) => c.n === selected?.n) ?? null;

  return (
    <div className="grid flex-1 gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
      <section className="flex min-h-[70vh] flex-col">
        <div className="flex-1 space-y-6">
          {turns.length === 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <h1 className="text-xl font-semibold">Posez une question sur les documents</h1>
              <p className="mt-1 text-sm text-slate-500">
                Les réponses sont générées à partir des documents indexés et citent leurs
                sources : vérifiez le passage cité avant de vous y fier. Chaque question est
                traitée seule, sans tenir compte des précédentes.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {EXAMPLES.map((example) => (
                  <button
                    key={example}
                    type="button"
                    onClick={() => ask(example)}
                    className="rounded-full border border-slate-300 px-3 py-1.5 text-sm hover:border-indigo-400 hover:text-indigo-700"
                  >
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}

          {turns.map((turn) => (
            <article key={turn.id} className="space-y-3" data-testid="turn">
              <p className="ml-auto w-fit max-w-[85%] rounded-2xl bg-indigo-600 px-4 py-2 text-white">
                {turn.question}
              </p>
              <div
                className="rounded-2xl border border-slate-200 bg-white px-5 py-4"
                aria-live="polite"
              >
                {turn.error ? (
                  <p className="text-sm text-red-600">Erreur : {turn.error}</p>
                ) : turn.result ? (
                  <>
                    <div data-testid="answer">
                      <Answer
                        text={turn.result.answer}
                        citations={turn.result.citations}
                        selected={selected?.turn === turn.id ? selected.n : null}
                        onSelect={(n) => setSelected({ turn: turn.id, n })}
                      />
                    </div>
                    <Warnings warnings={turn.result.warnings ?? []} />
                    {turn.result.refused ? (
                      <p className="mt-2 text-xs text-slate-500">
                        Aucun passage trouvé ne répond à la question. Essayez de la reformuler
                        avec d&apos;autres mots, ou en anglais si les documents le sont.
                      </p>
                    ) : (
                      turn.result.citations.length > 0 && (
                      <ul className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                        {turn.result.citations.map((c) => (
                          <li key={c.n}>
                            <button
                              type="button"
                              onClick={() => setSelected({ turn: turn.id, n: c.n })}
                              className="rounded-lg bg-slate-100 px-2.5 py-1 text-left text-xs text-slate-700 hover:bg-slate-200"
                            >
                              <span className="font-semibold text-indigo-700">[{c.n}]</span>{" "}
                              {c.document_title} · {c.location}
                            </button>
                          </li>
                        ))}
                      </ul>
                      )
                    )}
                  </>
                ) : (
                  <p className="leading-7 whitespace-pre-wrap text-slate-700">
                    {turn.streamed || <span className="text-slate-400">Recherche dans les documents…</span>}
                    <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-slate-400 align-middle" />
                  </p>
                )}
              </div>
            </article>
          ))}
          <div ref={bottom} />
        </div>

        <form
          className="sticky bottom-0 mt-6 flex gap-2 bg-slate-50 pb-2"
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ex. : What's our refund policy?"
            maxLength={1000}
            aria-label="Question"
            className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-3 outline-none focus:border-indigo-500"
          />
          {busy ? (
            <button
              type="button"
              onClick={stop}
              className="rounded-xl border border-slate-300 bg-white px-5 font-medium text-slate-700 hover:bg-slate-100"
            >
              Arrêter
            </button>
          ) : (
            <button
              type="submit"
              disabled={!question.trim()}
              className="rounded-xl bg-indigo-600 px-5 font-medium text-white disabled:opacity-40"
            >
              Envoyer
            </button>
          )}
        </form>
      </section>

      <div
        className={
          selectedCitation
            ? "fixed inset-x-0 bottom-0 z-30 max-h-[65vh] overflow-y-auto bg-slate-50/95 p-4 shadow-2xl backdrop-blur lg:static lg:max-h-none lg:overflow-visible lg:bg-transparent lg:p-0 lg:shadow-none lg:sticky lg:top-6 lg:self-start"
            : "hidden lg:block lg:sticky lg:top-6 lg:self-start"
        }
      >
        <SourcePanel citation={selectedCitation} onClose={() => setSelected(null)} />
      </div>
    </div>
  );
}
