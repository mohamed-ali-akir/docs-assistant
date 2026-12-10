# Ablation de la recherche

- Date : 2026-12-10 13:58
- Embeddings : bge-m3 (ollama)
- Jeu de référence : jeu_reference.jsonl, 57 questions

Recherche seule, sans LLM : chaque ligne retire ou ajoute une brique.

| Variante | hit@5 | MRR@5 | Durée |
|---|---|---|---|
| Vecteurs seuls | 0.93 | 0.90 | 7.1 s |
| Mots seuls, sans IDF | 0.73 | 0.66 | 0.2 s |
| Mots seuls | 0.80 | 0.72 | 0.4 s |
| Hybride sans IDF | 0.93 | 0.87 | 2.8 s |
| Hybride (production) | 0.98 | 0.89 | 2.9 s |
