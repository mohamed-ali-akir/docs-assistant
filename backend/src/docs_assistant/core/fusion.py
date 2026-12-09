"""Fusion de classements par Reciprocal Rank Fusion (RRF).

Chaque liste classe des identifiants du meilleur au moins bon. Le score d'un identifiant est
la somme de 1 / (k + rang) sur les listes où il apparaît. On n'a pas à comparer des scores
de natures différentes (distance cosinus, score plein texte) : seuls les rangs comptent.
k = 60 est la valeur de l'article d'origine (Cormack et al., 2009) : elle atténue l'écart
entre le 1er et le 5e rang.
"""

from collections.abc import Hashable, Sequence
from typing import TypeVar

T = TypeVar("T", bound=Hashable)


def reciprocal_rank_fusion[T: Hashable](
    rankings: Sequence[Sequence[T]], k: int = 60
) -> list[tuple[T, float]]:
    scores: dict[T, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    # Tri stable : à score égal, l'ordre d'apparition (première liste d'abord) est gardé.
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
