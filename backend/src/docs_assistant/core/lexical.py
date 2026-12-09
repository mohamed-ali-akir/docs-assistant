"""Poids des mots de la recherche plein texte.

`ts_rank_cd` de Postgres classe les passages par fréquence et proximité des mots de la
question, mais sans IDF : un mot présent partout (« customer », « days ») compte autant
qu'un mot rare (« voucher », « RTT »). Avec des mots combinés en OU, les passages bavards
qui répètent les mots courants passent devant le passage qui contient le mot rare.
L'IDF de BM25 corrige cela : moins un mot est fréquent dans le corpus, plus il pèse.
"""

import math


def idf(total: int, document_frequency: int) -> float:
    """IDF de BM25 (variante toujours positive) d'un mot présent dans `document_frequency`
    passages sur `total`."""
    if total < 0 or not 0 <= document_frequency <= total:
        raise ValueError("il faut 0 <= document_frequency <= total")
    return math.log((total - document_frequency + 0.5) / (document_frequency + 0.5) + 1)
