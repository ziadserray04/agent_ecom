# Support client e-commerce multi-agents (PFA EMSI n43)

Assistant de support client pour une boutique en ligne, construit avec **4 agents IA** (LangGraph).
Un client peut suivre ses commandes, signaler un probleme, suivre ses tickets et parler a un conseiller
humain. Un conseiller traite les tickets et les demandes de remboursement (simules) dans une console.

Le projet utilise **deux modeles** qui font le meme travail (comprendre le message, puis ecrire la reponse) :
**notre modele**, entraine par l'equipe sur les tweets de support client (scikit-learn), et **Qwen 3.5 4B**,
un modele pre-entraine execute en local. Dans le chat, les deux travaillent ensemble (architecture hybride),
et l'interface peut comparer leurs reponses a la meme question.

Regles du sujet respectees : l'agent n'invente jamais d'information, un client ne voit que ses propres
commandes, les remboursements sont simules, les echanges avec le client sont en anglais.

---

## Equipe

| Membre | Role principal |
|---|---|
| Ziad Serray | Chef de projet. Agents LangGraph, API FastAPI, base PostgreSQL, entrainement de notre modele |
| Ilyas Kharroubi | Evaluation (Ragas, comparaison notre modele / Qwen, notes humaines), tests pytest |
| Ilyas Loulidi | Interface Next.js (chat client, console conseiller, page Our model), captures, documentation |

Encadrant : (a completer) - EMSI Casablanca, filiere IA & Data (IAD), annee 2026-2027.

---

## Fonctionnalites

**Cote client** (interface en anglais)
- Suivi de commande avec le statut exact, la date prevue et le retard eventuel.
- Reclamation guidee : retard, colis non recu, article abime, mauvais article, remboursement.
  Un ticket est cree avec la bonne categorie et la bonne priorite.
- Suivi des tickets dans le chat : reponses du conseiller, decision de remboursement, resolution.
- Transfert vers un conseiller humain (automatique pour une reclamation grave, ou a la demande).

**Cote client** (suite)
- Boutons de suite adaptes a la derniere reponse (ex. apres un suivi : "Problem with order #...").
- Avis sur chaque reponse du robot (pouce en haut / en bas), enregistre avec l'auteur de la reponse.

**Cote conseiller** (console)
- Vue d'ensemble : tickets ouverts, en attente, remboursements a decider, delai moyen de la premiere
  reponse, tickets par categorie, remboursements simules, avis des clients par auteur de la reponse.
- **Aide IA** dans chaque ticket ouvert : ce que notre modele entraine a compris (intention, categorie,
  confiance) et un brouillon de reponse construit avec les faits de la base. Le conseiller l'insere en
  un clic, le relit et le modifie avant d'envoyer.
- Liste des tickets avec onglets (en attente, remboursements, nouveaux, en cours, resolus, fermes),
  alertes et compteurs.
- Detail d'un ticket : historique, commande liee, reponse au client, changement de statut.
- Remboursement simule : approuver ou refuser, avec confirmation. L'IA ne decide jamais seule.

**Mode demo** (`?demo=1`)
- Bouton **Compare our model and Qwen** sous chaque reponse : la meme question est posee aux deux modeles,
  et leurs reponses s'affichent cote a cote, avec le temps de chacun (rien n'est enregistre).
- Page **Our model** (`/model`) : tester notre modele sur une phrase, voir comment il travaille avec Qwen,
  ses resultats (matrice de confusion, comparaison avec les references), la derniere comparaison avec
  Qwen sur les memes questions, et l'avis des clients.

---

## Architecture

```mermaid
flowchart LR
    C[Client - navigateur] --> W[Next.js + React<br/>port 3000]
    A[Conseiller - navigateur] --> W
    W -->|JSON + jeton JWT| API[FastAPI<br/>port 8000]
    API --> G[LangGraph<br/>4 agents]
    G --> T[Tri]
    T --> S[Suivi]
    T --> R[Reclamations]
    T --> E[Escalade]
    S & R & E --> DB[(PostgreSQL<br/>Olist + tickets)]
    G --> M[Notre modele entraine<br/>scikit-learn]
    G -->|faits seulement| L[Ollama - Qwen 3.5 4B<br/>local]
    G --> GF[Garde-fou<br/>anti-invention]
    API -.->|traces| LF[Langfuse]
```

Comment une reponse est construite :

| Etape | Qui | Exemple |
|---|---|---|
| 1. Comprendre la question | Regles (mots-cles), sinon notre modele s'il est sur de lui, sinon Qwen | "Where is my order?" -> suivi de commande |
| 2. Chercher les faits | Le code, par une requete SQL dans la base Olist | statut "shipped", date prevue, retard |
| 3. Ecrire la reponse | Cas clair (etape 1 faite par les regles ou notre modele) : notre modele, instantane. Cas difficile : Qwen, qui ne recoit QUE ces faits | "Your order was shipped on..." |
| 4. Verifier | Le garde-fou : chaque chiffre, date, montant et identifiant doit etre dans les faits | sinon la reponse est refusee |
| 5. Secours | Une reponse modele (template) construite avec les faits | si le modele invente ou si Ollama est eteint |

Les faits viennent toujours de la base : les modeles ne font que comprendre et reformuler.

---

## Nos deux modeles

| | Notre modele entraine | Qwen 3.5 4B |
|---|---|---|
| Origine | Entraine par l'equipe sur les tweets du projet | Pre-entraine (Alibaba), telecharge avec Ollama |
| Technique | TF-IDF + regression logistique, KMeans (scikit-learn) | LLM de 4 milliards de parametres |
| Comprendre (partie 1) | Classifieur d'intentions (5 intentions) | Lit le message et repond en JSON |
| Ecrire (partie 2) | Choisit une phrase apprise des conseillers, suivie des faits (cas clairs) | Ecrit une phrase avec les faits (cas difficiles) |
| Temps par reponse | 0.2 s | 11.7 s |

### Partie 1 : comprendre (classifieur d'intentions)

- Donnees : 1 925 tweets de clients tires au hasard (1 260 entrainement, 330 validation, 335 test).
- Etiquettes donnees par un "professeur" : les regles, sinon Qwen (`scripts/annoter_tweets.py`).
- Modele : TF-IDF (mots et morceaux de mots) + regression logistique, reglage sur la validation.

| Test (335 tweets jamais vus) | Exactitude | F1 macro |
|---|---|---|
| Notre modele | 70.7 % | 0.51 |
| Regles seules (sans apprentissage) | 39.1 % | 0.35 |

Seuil de confiance 0.40 : notre modele repond seul pour 37.3 % des messages, avec 85.6 % d'exactitude ;
les autres vont a Qwen. Temps : 3.3 ms par message, contre environ 14 s pour Qwen.

### Partie 2 : ecrire (redacteur par selection)

- Donnees : 2 299 paires "message du client -> reponse du conseiller" tirees des tweets
  (`scripts/preparer_paires.py`), nettoyees : pas de marque, de chiffre, de date, de lien, de promesse.
- Modele : KMeans regroupe les reponses des conseillers en 30 types ; une regression logistique apprend
  quel type convient a quel message. La phrase choisie est suivie des faits de la base (template) :
  le modele ne peut rien inventer, et le garde-fou verifie quand meme.

| Test (440 paires jamais vues) | Mots en commun (F1) | ROUGE-L |
|---|---|---|
| Notre redacteur | 0.275 | 0.274 |
| Toujours la meme phrase | 0.242 | 0.212 |
| Phrase au hasard | 0.147 | 0.142 |

Comparaison avec la vraie reponse du conseiller. Les scores sont bas pour toutes les methodes (il y a
beaucoup de facons de bien repondre) : on compare surtout notre redacteur aux deux references.

### Comparaison sur les memes questions

`python scripts\comparer_modeles.py --rapide` (Docker et Ollama allumes) : les memes 9 questions
(6 scenarios Olist + 3 tweets reels) sont posees a notre modele, puis a Qwen. Le script ecrit aussi
`models/comparison_results.json`, affiche sur la page "Our model". Resultats du 23 decembre 2026 :

| Mesure | Notre modele | Qwen |
|---|---|---|
| Bon agent choisi (questions Olist) | 100 % | 100 % |
| Reponse ecrite par le modele (sinon template) | 78 % | 67 % |
| Reponses sans information inventee | 100 % | 100 % |
| Temps moyen par reponse | 0.2 s | 11.7 s |

Ce qu'on observe : notre modele est environ 50 fois plus rapide et ne fait aucune erreur de fait, mais
ses phrases sont simples et peu variees. Qwen ecrit plus naturellement et comprend mieux les messages
compliques (un client qui a recu la saison 2 au lieu de la saison 1 : Qwen voit "wrong item", notre
modele classe la reclamation en "other issue"). D'ou l'architecture hybride : notre modele pour les cas
clairs, Qwen pour les autres. Details : `reports/comparaison/resultats.md`.

---

## Technologies

| Outil | Role dans le projet |
|---|---|
| Next.js + React | Interface client et console conseiller |
| FastAPI | API (connexion JWT, commandes, chat, tickets, console) |
| LangGraph | Orchestration des 4 agents (graphe d'etats, memoire de conversation) |
| PostgreSQL | Donnees Olist (lecture) et tickets du support |
| Ollama + Qwen 3.5 4B | LLM open source execute en local (gratuit, aucune donnee envoyee) |
| scikit-learn | Notre modele entraine (classifieur d'intentions et redacteur) |
| Ragas | Evaluation de la qualite des reponses (fidelite, pertinence) |
| Langfuse | Observabilite : une trace par question (agents, duree, tokens) |
| Docker | Base, API et site dans 3 conteneurs |
| pytest | 216 tests automatiques |

---

## Donnees

- **Olist** (data/raw/olist) : 99 441 commandes reelles et anonymisees d'un site bresilien (2016-2018),
  montants en reais (R$). Chargees dans PostgreSQL ; les fichiers ne sont jamais modifies.
- **Twitter** (data/processed/twitter) : tweets de support client (train / validation / test),
  utilises pour entrainer notre modele et pour l'evaluation avec de vrais messages de clients.
- **Date de reference** : l'application considere qu'on est le 17 octobre 2018, derniere date du jeu de
  donnees. C'est ce qui permet de calculer les retards de livraison.
- **Preparation des donnees** (texte d'origine du depot : sources, import, perimetre) :
  [docs/donnees.md](docs/donnees.md).

---

## Installation

Prerequis (gratuits) : Git, Python 3.12, Docker Desktop, Ollama.

```powershell
git clone https://github.com/ziadserray04/agent_ecom.git
cd agent_ecom

# Environnement Python (scripts et tests)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Modeles locaux (Ollama doit etre ouvert)
ollama pull qwen3.5:4b
ollama pull nomic-embed-text   # seulement pour l'evaluation Ragas

# Configuration : copier le modele, puis remplir les valeurs
Copy-Item .env.example .env
notepad .env
```

Dans `.env`, remplir au minimum : `POSTGRES_PASSWORD`, `JWT_SECRET` (32 caracteres ou plus),
`ADVISOR_CODE` (code d'acces de la console). Les cles Langfuse sont facultatives.
**Le fichier .env n'est jamais publie sur GitHub.**

Notre modele entraine est deja dans `models/`. Pour le reentrainer (facultatif) :

```powershell
python scripts\annoter_tweets.py        # etiquettes du "professeur" (Ollama ouvert, long)
python scripts\entrainer_modele.py      # partie 1 : comprendre
python scripts\preparer_paires.py       # paires client -> conseiller
python scripts\entrainer_redacteur.py   # partie 2 : ecrire
docker compose up -d --build api        # l'API reprend les nouveaux fichiers
```

---

## Lancement

```powershell
docker compose up -d --build        # base + API + site
python scripts\load_olist.py        # premiere fois seulement : charge Olist dans la base
python scripts\init_support_db.py   # premiere fois et apres une mise a jour : tables tickets et avis
python scripts\check_docker.py      # verification : 6/6 attendu
```

| Adresse | Contenu |
|---|---|
| http://localhost:3000 | Espace client |
| http://localhost:3000/?demo=1 | Espace client en mode demo (clients de demo, details techniques) |
| http://localhost:3000/advisor | Console conseiller (code `ADVISOR_CODE` du .env) |
| http://localhost:8000/docs | Documentation interactive de l'API |

Clients de demo (identifiants Olist publics) :

| Client | Customer ID |
|---|---|
| Client avec 2 commandes | `00172711b30d52eea8b313a7f2cced02` |
| Client avec une commande en route | `205d5aa158338f2b733a07326aae8c87` |

Arreter : `docker compose stop`.

---

## Scenario de demonstration

1. `python scripts\reset_demo.py` (tape OUI) pour repartir sans tickets de test.
2. Ouvrir http://localhost:3000/?demo=1 et choisir **Customer with 2 orders**.
3. **Track my order** : l'agent demande quelle commande, puis donne le statut exact.
4. **Report a problem -> Refund** : un ticket "refund request" est cree avec le montant en R$.
5. Dans un 2e onglet, ouvrir la console, onglet **Refunds**, et approuver le remboursement :
   le client voit la decision dans son chat (simulation, aucun paiement reel).
6. **Talk to an advisor** : la conversation passe au conseiller, qui repond depuis la console,
   puis resout le ticket. L'assistant virtuel reprend la main.

Astuce : poser une premiere question 5 minutes avant la demo, pour charger le modele en memoire.

---

## Tests et verifications

```powershell
pytest                              # 216 tests
python scripts\check_docker.py      # application dans Docker (6 verifications)
python scripts\check_langfuse.py    # envoi d'une trace a Langfuse
```

| Script | Utilite |
|---|---|
| `load_olist.py` / `init_support_db.py` | Charger Olist / creer les tables du support |
| `check_db.py`, `check_api.py`, `check_llm.py`, `check_agents.py` | Verifier chaque brique |
| `chat_cli.py` | Discuter avec les agents dans le terminal |
| `check_docker.py`, `check_langfuse.py` | Verifier l'application dans Docker et Langfuse |
| `evaluate_ragas.py` | Evaluer la qualite des reponses |
| `annoter_tweets.py`, `entrainer_modele.py` | Etiqueter les tweets, entrainer la partie 1 de notre modele |
| `preparer_paires.py`, `entrainer_redacteur.py` | Preparer les paires, entrainer la partie 2 de notre modele |
| `comparer_modeles.py` | Comparer notre modele et Qwen sur les memes questions |
| `reset_demo.py` | Supprimer les tickets de demo avant une repetition |

---

## Evaluation

Commande : `python -m pip install -r requirements-eval.txt` puis
`python scripts\evaluate_ragas.py --rapide` (9 questions : 6 scenarios Olist + 3 tweets reels,
environ 30 min). Resultats du 16 decembre 2026 :

| Mesure | Olist | Twitter | Total |
|---|---|---|---|
| Bon agent choisi | 100 % | - | 100 % |
| Reponses sans chiffre invente (garde-fou) | 100 % | 100 % | 100 % |
| Reponses redigees par le LLM et validees | 67 % | 67 % | 67 % |
| Temps de reponse moyen | 20.5 s | 24.4 s | 21.8 s |
| Ragas faithfulness (fidelite aux faits, 0 a 1) | 0.80 | 0.67 | 0.77 |
| Ragas answer relevancy (pertinence, 0 a 1) | 0.60 | 0.40 | 0.54 |

Amelioration de la fidelite : 0.48 -> 0.77 apres avoir donne au juge les faits en phrases claires et
interdit au LLM toute phrase qui ne vient pas des faits. Limites : 9 questions seulement, et le juge
est le meme petit modele local (une reponse n'a pas pu etre notee).
Details : `reports/evaluation/resume.md` et `reports/evaluation/resultats.csv`.

---

## Observabilite (Langfuse)

Chaque question cree une trace "support-chat" (client, conversation, agents traverses, appel au LLM,
duree, tokens). Cout affiche : 0 $, car le modele tourne en local. Langfuse est facultatif : sans
cles dans `.env`, rien n'est envoye et l'application marche normalement.

---

## Securite et regles du sujet

- **Isolation des donnees** : le client est identifie par son jeton JWT, jamais par son message.
  Les requetes SQL filtrent toujours sur ce client.
- **Garde-fou anti-invention** (`backend/app/agents/guard.py`) et reponses modeles en secours.
- **Mode degrade** : si Ollama est eteint, l'application repond avec les regles et les templates.
- **Pas d'information technique** affichee au client (sauf en mode demo).
- **Remboursement simule** et toujours valide par un humain.
- **Secrets** uniquement dans `.env`, jamais dans le depot.

---

## Limites

- Qwen sur CPU : 12 a 20 s par reponse redigee (0.2 s pour notre modele, 0 s pour les templates).
- Notre modele choisit parmi 30 phrases apprises : reponses simples et peu variees, et il comprend moins
  bien que Qwen les messages longs ou inhabituels.
- Les etiquettes de la partie 1 viennent d'un "professeur" (regles + Qwen), pas d'humains.
- Connexion client simulee : le jeu Olist n'a ni e-mail ni mot de passe.
- Un seul compte conseiller partage.
- Anglais uniquement ; les regles de tri ne comprennent pas le francais.
- Evaluation Ragas sur peu de questions, avec un petit juge local.

## Perspectives : passage en production

| Partie | Prototype (PFA) | Production |
|---|---|---|
| Commandes | Base Olist | API de la boutique (Shopify, WooCommerce...) |
| Livraison | Dates de 2018 | API du transporteur |
| Connexion | Simulee | Vraie authentification (mot de passe, code par e-mail) |
| Remboursement | Simule | Passerelle de paiement, toujours validee par un humain |
| LLM | Qwen 4B sur CPU | Serveur avec GPU, reponses en 2-3 s |
| Donnees personnelles | Donnees publiques anonymisees | Conformite loi 09-08 (CNDP), Langfuse heberge en interne |
| Notre modele | Entraine sur 2 000 tweets environ | Plus de donnees etiquetees par des humains, modele qui ecrit mot par mot (fine-tuning sur GPU) |

---

## Structure du depot

```
agent_ecom/
  backend/app/          API FastAPI (main.py, schemas, commandes, tickets, aide IA et statistiques, Langfuse)
  backend/app/agents/   Graphe LangGraph, LLM, notre modele (classifier, writer, trained), garde-fou
  frontend/             Next.js : connexion, chat client, console conseiller
  db/                   Schemas SQL (Olist, support)
  scripts/              Chargement, verifications, evaluation, remise a zero
  tests/                Tests pytest (faux LLM deterministe)
  models/               Notre modele entraine (.joblib), etiquettes et paires d'entrainement
  reports/              Resultats : evaluation Ragas, modele, redacteur, comparaison avec Qwen
  data/                 Donnees Olist et Twitter (lecture seule)
  docker-compose.yml    Base, API et site
```

---

## Captures d'ecran

| Connexion | Chat client |
|---|---|
| ![Connexion](docs/captures/connexion.png) | ![Chat](docs/captures/chat.png) |

| Console conseiller | Trace Langfuse |
|---|---|
| ![Console](docs/captures/console.png) | ![Langfuse](docs/captures/langfuse.png) |

| Comparaison notre modele / Qwen | Page "Our model" |
|---|---|
| ![Comparaison](docs/captures/comparaison.png) | ![Modele](docs/captures/modele.png) |

| Aide IA dans un ticket (console) |
|---|
| ![Aide IA](docs/captures/aide-ia.png) |
