// Avertissements renvoyés avec la réponse (backend/src/docs_assistant/core/answer_checks.py).

export type AnswerWarning = { kind: "number" | "uncited" | "contact"; detail: string };

/** Une ligne lisible par sorte d'avertissement, dans un ordre fixe : contacts, nombres, phrases. */
export function warningLines(warnings: AnswerWarning[]): string[] {
  const of = (kind: AnswerWarning["kind"]) =>
    warnings.filter((w) => w.kind === kind).map((w) => w.detail);
  const lines: string[] = [];
  const removed = of("contact").reduce((sum, n) => sum + Number(n), 0);
  if (removed > 0) {
    lines.push(
      removed === 1
        ? "Un lien ou une adresse a été retiré : absent des sources, ou d'un domaine non admis."
        : `${removed} liens ou adresses ont été retirés : absents des sources, ou d'un domaine non admis.`,
    );
  }
  const numbers = of("number");
  if (numbers.length > 0) {
    lines.push(
      `Absent des passages cités : ${numbers.join(", ")}. Calcul du modèle ou erreur : vérifiez la source.`,
    );
  }
  for (const sentence of of("uncited")) {
    lines.push(`Sans source : « ${sentence} »`);
  }
  return lines;
}
