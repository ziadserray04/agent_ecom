# Comparaison : notre modele entraine et Qwen

Date : 2026-12-23 21:24 - questions : 9 (Olist + Twitter) - Qwen : qwen3.5:4b

Les deux modeles recoivent exactement les memes questions, pour les memes clients.

| Mesure | Notre modele entraine | Qwen (pre-entraine) |
|---|---|---|
| Bon agent choisi (questions Olist) | 100 % | 100 % |
| Reponse ecrite par le modele (sinon template) | 78 % | 67 % |
| Reponses sans information inventee | 100 % | 100 % |
| Temps moyen par reponse (s) | 0.3 | 11.8 |
| Longueur moyenne (mots) | 31 | 37 |

## Exemples (memes questions)

**Question (Olist) :** Where is my order 00010242fe8c5a6d1ba2dd792cb16214?

- *Notre modele entraine* (2.2 s, agent tracking) : We'd like to look into this with you. Order 00010242fe8c5a6d1ba2dd792cb16214: Your order has been delivered. It was delivered on 20 September 2017.
- *Qwen (pre-entraine)* (14.5 s, agent tracking) : Your order 00010242fe8c5a6d1ba2dd792cb16214 has been delivered on 2017-09-20 and is not late. We are glad to confirm that your purchase of R$ 72.19 was completed successfully.

**Question (Olist) :** My order 0017afd5076e074a48f1f1a4c7bac9c5 arrived very late, this is not acceptable.

- *Notre modele entraine* (0.1 s, agent complaints) : I'm sorry for the delay. I have opened ticket #415 (late delivery) for order 0017afd5076e074a48f1f1a4c7bac9c5. Our support team will follow up with you here.
- *Qwen (pre-entraine)* (13.3 s, agent complaints) : I sincerely apologize that your order 0017afd5076e074a48f1f1a4c7bac9c5 was delivered 4 days late. Since a new ticket has been created for this issue, our support team will follow up on ticket 421 shortly.

**Question (Olist) :** My order 00010242fe8c5a6d1ba2dd792cb16214 arrived damaged, the box was broken.

- *Notre modele entraine* (0.1 s, agent complaints) : I'm sorry for the trouble. I have opened ticket #416 (damaged product) for order 00010242fe8c5a6d1ba2dd792cb16214. Our support team will follow up with you here.
- *Qwen (pre-entraine)* (12.8 s, agent complaints) : I am sorry to hear that your order 00010242fe8c5a6d1ba2dd792cb16214 arrived with a damaged product. Since this is a new ticket, we have opened ticket #422 and our support team will follow up shortly.

**Question (Olist) :** I want a refund for my order 0017afd5076e074a48f1f1a4c7bac9c5.

- *Notre modele entraine* (0.1 s, agent complaints) : I'm sorry for the trouble. I have opened ticket #417 (refund request) for order 0017afd5076e074a48f1f1a4c7bac9c5. Your refund request of R$ 853.39 has been recorded and will be reviewed by an advisor (simulated refund). Our support team will follow up with you here.
- *Qwen (pre-entraine)* (12.9 s, agent complaints) : I am sorry to hear about the delay with your order, and our support team will follow up regarding your refund request of R$ 853.39. Since this is a new ticket (ticket #423), an advisor will review it shortly as refunds are simulated in this demo.

**Question (Olist) :** I want to talk to a real person, please.

- *Notre modele entraine* (0.1 s, agent escalation) : I am transferring you to a human advisor. Your reference is ticket #418. An advisor will reply to you here as soon as possible.
- *Qwen (pre-entraine)* (0.0 s, agent escalation) : I am transferring you to a human advisor. Your reference is ticket #424. An advisor will reply to you here as soon as possible.

**Question (Olist) :** Can you give me a discount code?

- *Notre modele entraine* (0.0 s, agent triage) : I can help you with: tracking an order, a problem with an order (late, not received, damaged, wrong item, refund), the status of your tickets, or transferring you to a human advisor. You can include your order id in your message.
- *Qwen (pre-entraine)* (5.4 s, agent triage) : I can help you with: tracking an order, a problem with an order (late, not received, damaged, wrong item, refund), the status of your tickets, or transferring you to a human advisor. You can include your order id in your message.

**Question (Twitter) :** 2 orders delayed in last 3 weeks! #Prime Customer support not helping #Feeling_cheated #203116253203

- *Notre modele entraine* (0.1 s, agent escalation) : I'm sorry for the delay. I have opened ticket #419 (late delivery) for order a59ef0abffbef8ddaae23600b6ee6604. Our support team will follow up with you here. I am transferring you to a human advisor. Your reference is ticket #419. An advisor will reply to you here as soon as possible.
- *Qwen (pre-entraine)* (12.9 s, agent escalation) : I'm sorry about this. I have opened ticket #425 (late delivery) for order a59ef0abffbef8ddaae23600b6ee6604. Our support team will follow up with you here. I am transferring you to a human advisor. Your reference is ticket #425. An advisor will reply to you here as soon as possible.

**Question (Twitter) :** I ordered the first 2 seasons of supernatural earlier this week and they were both supposed to be delivered by today. Yet you have only sent me the second season? How can I watch the second without the first? Help

- *Notre modele entraine* (0.1 s, agent complaints) : I'm sorry for the trouble. I have opened ticket #420 (other issue) for order a59ef0abffbef8ddaae23600b6ee6604. Our support team will follow up with you here.
- *Qwen (pre-entraine)* (16.4 s, agent complaints) : I sincerely apologize for the delay in receiving your complete order, which is now 327 days late. Our support team has opened ticket #426 to investigate this issue and will follow up shortly.

## Note humaine

Ouvrez `reports/comparaison/comparaison.csv`, notez chaque reponse de 1 (mauvaise) a 5 (parfaite)
dans les colonnes note_trained et note_qwen, puis lancez :  python scripts/comparer_modeles.py --notes
