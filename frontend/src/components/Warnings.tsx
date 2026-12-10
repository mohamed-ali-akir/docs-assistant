import { type AnswerWarning, warningLines } from "@/lib/warnings";

/** Ce que les sources citées ne soutiennent pas dans la réponse ; rien si tout est soutenu. */
export function Warnings({ warnings }: { warnings: AnswerWarning[] }) {
  const lines = warningLines(warnings);
  if (lines.length === 0) return null;
  return (
    <ul
      data-testid="warnings"
      className="mt-3 space-y-1 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900"
    >
      {lines.map((line) => (
        <li key={line}>⚠ {line}</li>
      ))}
    </ul>
  );
}
