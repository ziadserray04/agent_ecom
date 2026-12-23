# Modele d'intentions entraine par l'equipe

Entraine le 2026-12-23T19:24:29 sur 1590 tweets de clients (Twitter, train + validation).
Modele : TF-IDF (mots 1-2, lettres 3-5) + regression logistique (scikit-learn), C = 0.3, seuil de confiance = 0.4.

Vitesse : 3.04 ms par message pour le modele, 14.01 s par message pour le LLM (Ollama).

## Test : etiquettes du professeur (regles + LLM)

| Methode | Exemples | Exactitude | F1 macro |
|---|---|---|---|
| Notre modele | 335 | 0.707 | 0.508 |
| Regles seules (sans apprentissage) | 335 | 0.391 | 0.351 |

Avec le seuil : le modele repond seul pour 37% des messages, avec une exactitude de 0.856. Les autres vont au LLM.

Matrice de confusion (notre modele) :

| vrai \ predit | suivi | reclamation | suivi ticket | humain | autre |
|---|---|---|---|---|---|
| suivi | 14 | 1 | 0 | 0 | 3 |
| reclamation | 18 | 153 | 0 | 2 | 32 |
| suivi ticket | 0 | 1 | 0 | 1 | 0 |
| humain | 1 | 3 | 0 | 8 | 3 |
| autre | 4 | 29 | 0 | 0 | 62 |

