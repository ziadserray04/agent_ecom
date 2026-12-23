# Dossier models/

Notre modele, entraine par l'equipe sur les tweets de clients (jeu Twitter), avec scikit-learn.
Il fait le meme travail que Qwen (le modele pre-entraine), en 2 parties : comprendre le message,
puis ecrire la reponse. Dans le chat, les deux travaillent ensemble (hybride) et le bouton
"Compare our model and Qwen" montre leurs deux reponses cote a cote.

## Partie 1 : comprendre (classifieur d'intentions)

- `intent_classifier.joblib` : TF-IDF + regression logistique. Cree par `python scripts/entrainer_modele.py`.
- `intent_metrics.json` : chiffres de l'evaluation (affiches sur la page "Our model").
- `annotations/` : les tweets choisis et leurs etiquettes
  - `selection_*.csv` : tweets tires au hasard (toujours les memes) dans data/processed/twitter ;
  - `llm_*.csv` : etiquettes du "professeur" (regles, sinon Ollama), par `python scripts/annoter_tweets.py` ;
  - `humain_*.csv` : etiquettes donnees a la main par l'equipe (verite terrain pour l'evaluation).

## Partie 2 : ecrire (redacteur par selection)

- `paires/` : paires "message du client -> reponse du conseiller", par `python scripts/preparer_paires.py`
  (reponses nettoyees : pas de marque, de chiffre, de date, de lien ni de promesse).
- `response_writer.joblib` : cree par `python scripts/entrainer_redacteur.py`.
  1) KMeans regroupe les reponses des conseillers en "types de reponse" ;
  2) une regression logistique apprend quel type convient a quel message de client.
  La phrase choisie est suivie des faits de la base (template) : le modele ne peut rien inventer.
- `response_writer_metrics.json` : chiffres de l'evaluation.

Sans ces fichiers, l'application marche comme avant (regles + LLM).

Resultats : `reports/modele/resultats.md`, `reports/redacteur/resultats.md`,
et la comparaison avec Qwen dans `reports/comparaison/resultats.md` (`python scripts/comparer_modeles.py`).

Securite : un fichier .joblib peut executer du code a son ouverture. On ne charge que NOS fichiers,
jamais un fichier recu de l'exterieur.
