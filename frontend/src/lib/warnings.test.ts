import { describe, expect, it } from "vitest";

import { warningLines } from "./warnings";

describe("warningLines", () => {
  it("regroupe les nombres et met les contacts retirés en premier", () => {
    expect(
      warningLines([
        { kind: "number", detail: "1,080" },
        { kind: "uncited", detail: "You can call us anytime." },
        { kind: "number", detail: "360" },
        { kind: "contact", detail: "2" },
      ]),
    ).toEqual([
      "2 liens ou adresses ont été retirés : absents des sources, ou d'un domaine non admis.",
      "Absent des passages cités : 1,080, 360. Calcul du modèle ou erreur : vérifiez la source.",
      "Sans source : « You can call us anytime. »",
    ]);
  });

  it("ne dit rien quand tout est soutenu", () => {
    expect(warningLines([])).toEqual([]);
  });
});
