# agent_ecom

Système multi-agents de support client e-commerce.

## Données retenues

Depuis le 4 décembre 2026, le projet utilise uniquement **Olist** et
**Customer Support on Twitter**. Le pack est décrit dans [data/README.md](data/README.md).

| Source | Contenu | Utilisation prévue |
| --- | --- | --- |
| Olist | 99 441 commandes et 7 tables associées | Consultation des commandes, articles, paiements, dates de livraison et avis |
| Customer Support on Twitter | 10 000 fils, 41 601 tweets, 8 enseignes sélectionnées | Étude des demandes, annotation des intentions et évaluation du routage |

Les tables Olist sont reliées par leurs identifiants. Les utilisateurs Twitter
ne sont pas associés aux clients Olist. Les commandes sont historiques ; les
conversations Twitter ne constituent pas un jeu d'intentions déjà annoté.

## Périmètre du prototype

Le développement vise le suivi de commande, le transfert à un conseiller et
la gestion des réclamations : catégorisation, consultation de la commande
autorisée, création d'un ticket et suivi de son traitement. Ces fonctions sont
prévues ; le dépôt contient actuellement la préparation des données.

Les tickets créés dans le prototype seront des données de l'application, pas
des réclamations historiques fournies par Olist. Les règles de retour et de
remboursement restent à définir ; les actions financières seront simulées.
Les réponses produit seront limitées aux attributs effectivement disponibles.

## Préparation et vérification

Python **3.11+**, sans dépendance externe :

```bash
python scripts/validate_datasets.py
# Reconstituer les fichiers depuis les deux sources si nécessaire :
python scripts/prepare_datasets.py
```

Le workflow [Import project datasets](https://github.com/Ilyasjr3654/agent_ecom/actions/workflows/import-datasets.yml)
vérifie les empreintes des sources et publie les fichiers compressés dans `data/`.
Les versions et empreintes sont conservées dans `data/sources.lock.json` et
`data/manifest.json`.

Voir les [licences et attributions](data/LICENSES.md) avant réutilisation.
La [fiche de semaine 1](semaine%201/Fiche_de_cadrage_PFA43_remplie.md) conserve le
cadrage initial, avec une note précisant le périmètre actuel.
