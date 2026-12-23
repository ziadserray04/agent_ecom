# Redacteur entraine par l'equipe (partie 2 de notre modele)

Entraine le 2026-12-23T20:22:12 sur 2299 paires Twitter (message client -> reponse conseiller). Intentions donnees par la partie 1 de notre modele. 30 types de reponse (KMeans), puis regression logistique (scikit-learn).

Vitesse : 1.44 ms par reponse.

## Test (440 paires jamais vues)

| Methode | Mots en commun (F1) | ROUGE-L |
|---|---|---|
| Notre redacteur | 0.275 | 0.274 |
| Toujours la meme phrase | 0.242 | 0.212 |
| Phrase au hasard | 0.147 | 0.142 |

Comparaison avec la vraie reponse du conseiller : 1 = identique, 0 = aucun mot en commun.
Ces scores sont bas pour toutes les methodes (beaucoup de facons de bien repondre) : on compare
surtout notre redacteur aux deux references.

## Exemples

- Client : where is my order? I paid for 1 day delivery yesterday and no notification to say to pick it up at the pick up point.
  - Conseiller : I am sorry for the wait!
  - Notre redacteur : I'm sorry for the delay.
- Client : No. But the amazon package tape was broken, and i could see visibly where someone taped it back with their own tape
  - Conseiller : If the tape becomes damaged during transit, the shipper will sometimes re-tape a package so the contents don't fall out.
  - Notre redacteur : I'm sorry for the delay.
- Client : Someone opened my amazon package, and retaped it. I don't know if it was the delivery driver or someone in the neighborhood
  - Conseiller : I'm sorry your package was tampered with.
  - Notre redacteur : I'm sorry for the trouble.
- Client : It did not say on the tracking who was carrying it. I did get contacted from Amazon and now they promised first thing in the morning.
  - Conseiller : I'm sorry for the delay. Please keep us in the loop and let us know if you receive the package by the new date.
  - Notre redacteur : I'm sorry for the delay.
- Client : Tuesday but i got an email saying it was delivered on monday and ive asked everyone in my household but they all confirmed nothing came in
  - Conseiller : I'm sorry about the trouble with this! We'd like to help.
  - Notre redacteur : I'm sorry for the delay.
- Client : Bought an item on ebay, it arrived today and it's not as described (seller classified it as something else to do a markup). They don't accept returns, but I want a refund since it was false advertising. What can I do?
  - Conseiller : It's possible to still open a return in these cases even if the seller doesn't accept it as it qualifies for our Money Back Guarantee program.
  - Notre redacteur : I'm sorry for the delay.
- Client : no delivery after 7 days of fake promises.. this is not what is expected from a brand that is "Trusted By Crores ofIndians"
  - Conseiller : That's not cool; I'm so sorry to learn about the delay with the delivery. We never want you to experience this.
  - Notre redacteur : I'm sorry for the delay.
- Client : When we got the table from it wasn't delivered to our door. No, my awesome audience of zero. It was left in our driveway. By the time we got the table inside, guess what we found? I know, the suspense is killing you. It's killing me too.
  - Conseiller : This is certainly not the order experience we want our guests to have.
  - Notre redacteur : I'm sorry for the trouble.
- Client : Well it now says being delivered tomorrow. I have to work and wont be home for package. Why guarantee a date if it always changes?
  - Conseiller : I'm very sorry your package has been delayed!
  - Notre redacteur : I'm sorry for the delay.
- Client : if my package is expected to be delivered tomorrow why does it not show shipped yet status?
  - Conseiller : Please keep us updated on the packages arrival.
  - Notre redacteur : I'm sorry for the delay.
