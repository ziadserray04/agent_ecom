# Evaluation du chatbot (Ragas + mesures du projet)

- Date : 2026-12-16 15:25
- Modele du chatbot : qwen3.5:4b (Ollama, local)
- Juge Ragas : qwen3.5:4b + embeddings nomic-embed-text (Ollama, local), Ragas 0.4.4

| Mesure | Olist | Twitter | Total |
|---|---|---|---|
| Questions | 6 | 3 | 9 |
| Bon agent choisi | 100 % | - | 100 % |
| Reponses sans chiffre invente (garde-fou) | 100 % | 100 % | 100 % |
| Reponses redigees par l'IA (validees) | 67 % | 67 % | 67 % |
| Temps de reponse moyen (s) | 20.5 | 24.4 | 21.8 |
| Ragas faithfulness (0 a 1) | 0.80 | 0.67 (1 non notees) | 0.77 (1 non notees) |
| Ragas answer_relevancy (0 a 1) | 0.60 | 0.40 | 0.54 |

Lecture : 1 = parfait. Faithfulness = la reponse ne contient que des informations presentes dans les donnees consultees par l'agent. Response relevancy = la reponse correspond a la question.

Limites : le juge est un petit modele local (il peut se tromper ou ne pas reussir a noter une reponse) ; les messages Twitter visent d'autres marques, l'agent les traite pour un client de demo.
