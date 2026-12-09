# Rapport d'évaluation

- Date : 2026-12-09 22:22
- Mode : recherche et réponse
- Fournisseur : ollama
- Embeddings : bge-m3
- LLM : qwen2.5:7b
- Jeu de référence : jeu_reference.jsonl
- Durée : 1318 s
- Questions : 45 sur le corpus, 12 hors corpus

## Métriques

| Métrique | Valeur | Seuil | Définition |
|---|---|---|---|
| hit@5 | 0.98 | >= 0.85 : atteint | document attendu dans les 5 premiers passages |
| MRR@5 | 0.89 |  | moyenne de 1/rang du document attendu |
| Précision des citations | 1.00 |  | citations qui viennent du bon document |
| Rappel des faits | 0.93 |  | faits attendus présents dans la réponse |
| Refus correct | 1.00 | >= 0.80 : atteint | questions hors corpus refusées |
| Faux refus | 0.04 |  | questions du corpus refusées (plus bas = mieux) |

## Échecs (3 sur 57 questions)

### 1. Can a customer still get their money back three weeks after the parcel arrived?

- Document attendu : refund-policy.pdf
- document attendu absent des 5 premiers passages (trouvés : shipping-policy.html, ticket-100027.txt, meeting-support-2025-11-13-104.docx, ticket-100110.txt, ticket-100083.txt)
- faux refus
- Réponse : I couldn't find this information in the documents.

### 2. Can customers reach support on a Sunday?

- Document attendu : support-sla.md
- faits manquants : « saturday »
- Réponse : No support is available on Sundays [1].

### 3. Combien coûte l'abonnement annuel Pro de l'appli Trail ?

- Document attendu : trail-pricing.html
- faux refus
- Réponse : Je ne trouve pas cette information dans les documents.

## Toutes les questions

| # | Question | Attendu | Rang | Résultat |
|---|---|---|---|---|
| 1 | Can a customer still get their money back three weeks after the parcel arrived? | refund-policy.pdf | - | échec (refus) |
| 2 | Once the warehouse has the returned item, how long until the customer sees the refund? | refund-policy.pdf | 1 | ok |
| 3 | If a customer takes store credit instead of a refund, how much credit do they get? | refund-policy.pdf | 1 | ok |
| 4 | Un client a pris l'abonnement Trail Pro il y a dix jours et veut être remboursé, c'est possible ? | refund-policy.pdf | 1 | ok |
| 5 | Do we pay back the original delivery fees when someone returns an item? | refund-policy.pdf | 1 | ok |
| 6 | Who needs to approve a refund exception of more than 200 euros? | refund-policy.pdf | 1 | ok |
| 7 | How much does express delivery cost? | shipping-policy.html | 1 | ok |
| 8 | À partir de quel montant de commande la livraison standard est-elle offerte ? | shipping-policy.html | 1 | ok |
| 9 | A customer got a crushed parcel. How long do they have to tell us? | shipping-policy.html | 1 | ok |
| 10 | How long is the warranty on an Expedition tent? | warranty.html | 1 | ok |
| 11 | What do we do with a warranty claim when the product can't be repaired? | warranty.html | 1 | ok |
| 12 | Combien de jours par semaine est-ce que je peux télétravailler ? | teletravail.docx | 1 | ok |
| 13 | C'est combien, l'indemnité pour le travail à la maison ? | teletravail.docx | 1 | ok |
| 14 | J'ai plus d'un an d'ancienneté, est-ce que je peux faire plus de jours de télétravail ? | teletravail.docx | 1 | ok |
| 15 | How many days of paid holiday does a full-time employee get each year? | conges-payes.md | 5 | ok |
| 16 | Combien de jours de RTT avons-nous dans l'année ? | conges-payes.md | 1 | ok |
| 17 | Je veux partir deux semaines en vacances, je dois prévenir combien de temps avant ? | conges-payes.md | 2 | ok |
| 18 | Can I keep my unused vacation days for next year? | conges-payes.md | 5 | ok |
| 19 | What's the most I can claim for dinner on a business trip? | expense-policy.pdf | 1 | ok |
| 20 | How much can I spend per night on a hotel in London? | expense-policy.pdf | 1 | ok |
| 21 | Si je prends ma voiture perso pour un déplacement pro, on me rembourse combien du kilomètre ? | expense-policy.pdf | 4 | ok |
| 22 | How far ahead do I have to book my business travel? | expense-policy.pdf | 1 | ok |
| 23 | What's the minimum length for a password? | security-policy.md | 1 | ok |
| 24 | I think I clicked on a phishing link, what should I do? | security-policy.md | 1 | ok |
| 25 | How long do we keep customer invoices? | data-retention.pdf | 1 | ok |
| 26 | Combien de temps garde-t-on les logs de l'application ? | data-retention.pdf | 1 | ok |
| 27 | A customer asked us to erase their personal data. What's our deadline to answer? | data-retention.pdf | 1 | ok |
| 28 | How quickly does a Pro subscriber get a first answer from support? | support-sla.md | 1 | ok |
| 29 | Can customers reach support on a Sunday? | support-sla.md | 1 | échec |
| 30 | Combien coûte l'abonnement annuel Pro de l'appli Trail ? | trail-pricing.html | 1 | échec (refus) |
| 31 | Is there a student discount on Trail subscriptions? | trail-pricing.html | 1 | ok |
| 32 | How many loyalty points do you need for a 10 euro voucher? | loyalty-program.txt | 1 | ok |
| 33 | Au bout de combien de temps les points de fidélité expirent-ils ? | loyalty-program.txt | 1 | ok |
| 34 | A customer found the tent they bought from us cheaper at another authorised shop last week. What can we do? | price-match.docx | 2 | ok |
| 35 | Do we price match Black Friday deals? | price-match.docx | 1 | ok |
| 36 | Tous les combien est-ce qu'on change d'ordinateur portable ? | equipement-it.docx | 1 | ok |
| 37 | On m'a volé mon ordinateur de travail, je dois faire quoi ? | equipement-it.docx | 1 | ok |
| 38 | How many extra paid days off does the second parent get after a birth? | conge-parental.md | 1 | ok |
| 39 | Je reviens de congé parental, est-ce que je peux reprendre à temps partiel ? | conge-parental.md | 1 | ok |
| 40 | The whole shop is down, what does the on-call engineer have to do? | incident-runbook.md | 1 | ok |
| 41 | When is the postmortem due after a SEV2? | incident-runbook.md | 1 | ok |
| 42 | Am I allowed to accept a gift from a supplier? | gifts-policy.txt | 1 | ok |
| 43 | Les formations obligatoires des nouveaux arrivants, c'est à faire en combien de temps ? | onboarding.docx | 1 | ok |
| 44 | Are our shops open on Sundays? | store-opening-hours.html | 1 | ok |
| 45 | À quelle heure ouvrent et ferment les magasins ? | store-opening-hours.html | 2 | ok |
| 46 | Who won the 2018 World Cup? | - | - | ok (refus) |
| 47 | What is the capital of Australia? | - | - | ok (refus) |
| 48 | Can I bring my dog to the office? | - | - | ok (refus) |
| 49 | Quel est le salaire moyen d'un développeur chez Nordivia ? | - | - | ok (refus) |
| 50 | How do I descale the coffee machine on the third floor? | - | - | ok (refus) |
| 51 | Quelle est la recette de la tarte tatin ? | - | - | ok (refus) |
| 52 | What is Nordivia's share price today? | - | - | ok (refus) |
| 53 | Qui est le PDG de Nordivia ? | - | - | ok (refus) |
| 54 | What's the guest Wi-Fi password? | - | - | ok (refus) |
| 55 | Comment déclarer mes impôts sur le revenu ? | - | - | ok (refus) |
| 56 | What is the dress code for the company's annual party? | - | - | ok (refus) |
| 57 | Quel est le budget marketing prévu pour 2027 ? | - | - | ok (refus) |
