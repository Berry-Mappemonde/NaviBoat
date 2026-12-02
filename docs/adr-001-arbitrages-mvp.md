# ADR-001 — Arbitrages MVP NaviBoat

| Champ | Valeur |
| --- | --- |
| Statut | Accepté |
| Date | 2 décembre 2026 (heure de Toronto, UTC-5) |
| Décideur | Clément Filisetti |
| Dépôt | [Berry-Mappemonde/NaviBoat](https://github.com/Berry-Mappemonde/NaviBoat) |
| Relie | [Cahier des charges MVP](cahier-des-charges-mvp.md) |

Cet ADR acte les quatre arbitrages de la Phase 1. Il prévaut, sur ces quatre points, sur les options encore ouvertes du cahier des charges du 2 décembre 2026.

---

## Contexte

Le cahier des charges MVP décrivait NaviBoat comme un « Uber de la circumnavigation », à la croisée de trois familles de mécaniques : le catalogue, la caution et le contrat des places de marché type SamBoat / Click&Boat ; la confiance et la carte d’abord d’Airbnb ; le trajet découpé en sous-trajets de BlaBlaCar, avec matching et suivi de type Uber.

Quatre choix restaient ouverts avant d’écrire la première ligne :

1. le produit prioritaire de la Phase 1 (coque nue, cabine, legs d’équipage, ou hybride réduit) ;
2. le cadre légal d’ouverture (Mode A seul, Mode B seul, ou les deux) ;
3. le périmètre géographique (un ou deux bassins pilotes, versus une couverture plus large) ;
4. le modèle de monétisation (commission mixte, frais passager type BlaBlaCar, ou adhésion).

Clément Filisetti a tranché ces quatre points le 2 décembre 2026. La ligne directrice est volontairement ambitieuse : couvrir tout le spectre d’offres dès le premier jour, ouvrir les deux régimes juridiques en les séparant nettement, viser le monde entier en s’appuyant sur Blue Intelligence, et adopter une tarification d’acquisition au prix coûtant.

Les actifs à réutiliser sans les dupliquer restent Blue Intelligence (31 780 marinas, 4 195 aires marines protégées, 285 ZEE), NAVIGUIDE Simulator (routage, météo, fiches d’escales) et BI Escales (autorisation puis capture conditionnelle au départ d’une bordée ou à l’arrivée d’une escale).

---

## Décisions actées

### Arbitrage 1 — Produit Phase 1 : hybride complet sur tout le spectre

La Phase 1 n’est pas un sous-ensemble volontairement réduit. Elle couvre **tout le range**, d’un copycat fonctionnel de SamBoat jusqu’au voyage multi-escales :

- location de bateau entier / coque nue, à la journée ou à la croisière ;
- location à la cabine, avec skipper professionnel ;
- legs et étapes de grande croisière et de circumnavigation (mode BlaBlaCar maritime), avec places ou couchettes restantes par segment.

Une seule entité unifiée `Listing` / `Offer` typée porte ces offres :

| `offer_type` | Intention produit |
| --- | --- |
| `bareboat` | Location du bateau entier, sans skipper fourni par l’offre (coque nue). |
| `skippered_charter` | Location du bateau entier avec skipper professionnel. |
| `cabin` | Location d’une cabine ou d’un poste à bord, typiquement sur un charter. |
| `voyage_leg` | Segment A → B d’un voyage plus long (grande croisière ou circumnavigation). |

Toutes les offres partagent le même moteur de carte et de recherche, le même calendrier de disponibilité, le même séquestre et le même système d’avis. La typologie change les règles de conformité, le pricing et le parcours de réservation, pas la plateforme sous-jacente.

### Arbitrage 2 — Cadre légal : Mode A et Mode B ouverts ensemble dès le départ

Les deux régimes sont ouverts dès le jour 1. Ce n’est pas un report du Mode A. En revanche, l’ouverture conjointe n’autorise **aucune ambiguïté** entre partage de frais et activité commerciale.

**Mode A — co-navigation / caisse de bord**

- partage strict des frais réels de la sortie ou du leg ;
- quote-part du chef de bord incluse ;
- zéro bénéfice pour le chef de bord ou le propriétaire au titre de la navigation ;
- plafond de frais par jour et par personne **affiché et tracé** (ledger avec justificatifs).

**Mode B — charter commercial**

- loueur professionnel, ou particulier s’appuyant sur un skipper diplômé (capitaine 200 ou BACPN, ou titre étranger reconnu selon le pavillon) ;
- navire à utilisation commerciale (NUC) ou équivalent pavillon ;
- assurance responsabilité civile passagers ;
- contrat de location dématérialisé, caution et états des lieux lorsque l’offre le requiert.

La séparation est **explicite** dans le schéma de données (`legal_mode`), dans l’interface (libellés, mentions légales, parcours de publication) et dans les flux de paiement et de facturation. Une même fiche ne peut pas basculer implicitement d’un régime à l’autre, ni présenter un « loyer » comme une caisse de bord.

Le typage d’offre et le régime juridique sont liés, mais pas fusionnés :

- `bareboat` et `skippered_charter` relèvent du Mode B ;
- `cabin` relève du Mode B ;
- `voyage_leg` peut être Mode A (équipier en partage de frais) ou Mode B (cabine ou poste commercial sur un leg) — le champ `legal_mode` est alors obligatoire et visible.

### Arbitrage 3 — Couverture géographique : monde entier dès le jour 1, plus vitrine Berry-Mappemonde

Pas de bassin pilote fermé. La carte est mondiale dès le lancement, en s’appuyant sur les **31 780 marinas**, **4 195 aires marines protégées** et **285 ZEE** de Blue Intelligence. L’absence d’annonces dans une zone ne doit pas vider la carte : les ports, AMP et formalités restent consultables.

En parallèle, NaviBoat met en avant, éditorialement et fonctionnellement, la **route officielle de l’expédition Berry-Mappemonde** comme voyage vitrine inaugural multi-escales :

- 38 747 milles nautiques ;
- départ le 15 mai 2027 ;
- équipage de 6.

Cette route sert de premier inventaire vivant (legs, escales, fenêtres météo, formalités), de démonstrateur du matching et du séquestre par étape, et de récit d’acquisition. Elle n’est pas une limitation géographique : elle s’inscrit dans la carte mondiale, elle ne la remplace pas.

### Arbitrage 4 — Tarification ultra-agressive : prix coûtant + 0,01 €

Politique d’acquisition volontairement agressive, avec pour cible d’être 10 à 20 fois moins cher que SamBoat, Click&Boat ou Airbnb sur la part prélevée par la plateforme.

Au démarrage :

- **zéro marge plateforme** ;
- répercussion **transparente** des seuls frais réels de paiement et de séquestre (Stripe Connect, PayPal ou PSP équivalent) ;
- **0,01 €** (un centime) de frais NaviBoat par transaction.

Le checkout affiche une ventilation claire : prix de l’offre ou quote-part de caisse de bord, frais PSP, frais NaviBoat de 0,01 €, total. Les paramètres (montant fixe NaviBoat, mode de répercussion des frais PSP, éventuellement un taux futur) vivent dans une **table tarifaire** et/ou des variables de configuration, afin de pouvoir les ajuster plus tard sans refactoring du moteur de paiement.

L’objectif de la Phase 1 n’est pas la rentabilité. C’est la liquidité et la clarté des prix.

---

## Conséquences techniques

### Modèle de données

Prévoir une entité unique `Listing` / `Offer`, plutôt que quatre micro-produits disjoints :

```text
Offer
  offer_type: bareboat | skippered_charter | cabin | voyage_leg
  legal_mode: cost_share | commercial          -- Mode A | Mode B
  vessel_id, skipper_id?, voyage_id?
  origin_port_id, dest_port_id?                -- dest obligatoire si voyage_leg
  availability / calendar
  price_or_cost_share_cap
  compliance: nuc_flag, skipper_ticket, passenger_liability_insurance
  review_thread_id

Voyage
  title, planned_route (NAVIGUIDE)
  showcase_flag                                -- ex. route Berry-Mappemonde
  legs[] → Offer(offer_type = voyage_leg)

CostShareLedger                                -- Mode A uniquement
  daily_cap_per_person, items[], receipts[]
  skipper_share, crew_shares[], cap_respected

TariffConfig
  naviboat_fee_amount                          -- 0.01 EUR au lancement
  naviboat_fee_currency
  psp_fee_passthrough: true
  effective_from / effective_to
```

Contraintes à encoder en base, pas seulement en UI :

- `skippered_charter` impose `legal_mode = commercial` et un skipper dont le titre est vérifié ;
- `cost_share` interdit tout champ de « loyer » ou de commission capitaine ; le prix affiché est un plafond de participation, soldé sur ledger ;
- `voyage_leg` exige une origine, une destination et un rattachement à un `Voyage` ;
- les 31 780 ports Blue Intelligence, les AMP et les ZEE sont des référentiels liés, pas une copie morte.

### Paiement

Le flux reste celui de BI Escales, commun à toutes les typologies : autorisation à la réservation, capture au départ du leg ou au check-in, versement à J+1 sauf litige.

Conséquences spécifiques de l’arbitrage 4 :

- le moteur de pricing calcule `total = montant_offre_ou_quote_part + frais_psp_réels + naviboat_fee` ;
- `naviboat_fee` vaut 0,01 € au lancement, lu dans `TariffConfig`, jamais écrit en dur dans les contrôleurs ;
- le checkout et la facture détaillent les trois composantes ;
- Mode A : séquestre de la participation plafonnée, régularisation après ledger, pas de facture de prestation de transport ;
- Mode B : contrat commercial, caution (empreinte proche du check-in, fenêtre carte typiquement 7 jours), facture de location ou de charter ;
- les fonds transitent par un PSP agréé (Stripe Connect ou équivalent) ; NaviBoat ne les détient pas en propre.

### UX

- Une seule recherche carte-d’abord, monde entier, branchée sur Leaflet et Blue Intelligence, avec filtres `offer_type` et `legal_mode`.
- Chaque fiche affiche de façon non compactable le régime juridique (« Partage de frais — co-navigation » ou « Offre commerciale — charter / location ») et, en Mode A, le plafond par jour et par personne.
- La route officielle Berry-Mappemonde (38 747 milles nautiques, départ le 15 mai 2027, équipage de 6) a une vitrine dédiée (itinéraire, legs, escales, météo NAVIGUIDE, formalités) et reste réservable comme les autres voyages.
- Sur une zone sans offre, la carte continue d’afficher ports, AMP et ZEE, plutôt qu’un état vide.
- Le checkout montre la ventilation prix coûtant + frais PSP + 0,01 € avant toute confirmation.

### Légal

- NaviBoat reste un intermédiaire de mise en relation, pas un loueur ni un transporteur.
- L’ouverture simultanée des Modes A et B renforce, au lieu de l’atténuer, l’obligation de traçabilité : deux parcours de publication, deux jeux de pièces justificatives, deux modèles de contrat, deux typologies de facture.
- Mode A : plafonds, ledger, quote-part du chef de bord, interdiction du bénéfice ; s’aligner sur le flyer du secrétariat d’État chargé de la Mer (juillet 2024) et sur l’article L. 3132-1 du code des transports pour le principe de non-rémunération.
- Mode B : titres du navire (NUC ou équivalent), brevet du skipper (capitaine 200 / BACPN ou titre reconnu), assurance RC passagers, contrat dématérialisé.
- DPI-DAC7 demeure applicable dès lors qu’il y a location de moyen de transport ; le Mode A, s’il reste un pur partage de frais, doit être qualifié avec un conseil et déclaré ou exclu selon cette qualification, sans improvisation produit.
- L’immatriculation ORIAS n’est requise que si NaviBoat intermédie de l’assurance. La Phase 1 peut exiger la police du propriétaire ou un partenariat courtier, sans porter le risque.

---

## Garde-fous opérationnels

- Ne jamais fusionner Mode A et Mode B dans une même fiche, un même libellé de prix ou une même facture.
- Ne jamais présenter un skipper rémunéré, une location de coque ou une cabine tarifée comme de la co-navigation.
- Afficher et journaliser le plafond Mode A ; bloquer la publication ou le checkout si le plafond est dépassé ou si la quote-part du chef de bord est absente.
- Exiger et stocker, en Mode B, les preuves de titre du navire, de diplôme du skipper et d’assurance RC passagers avant toute réservation confirmée (`skippered_charter`, `cabin`, et `voyage_leg` commercial).
- N’écrire aucun frais NaviBoat en dur : toute évolution (y compris l’abandon du centime) passe par `TariffConfig`.
- Répercuter les frais PSP au réel, avec un arrondi documenté, et les afficher au centime près.
- Ne pas limiter la recherche à un bassin ; utiliser Blue Intelligence comme fond de carte mondial dès le premier déploiement.
- Traiter la route Berry-Mappemonde comme vitrine inaugurale (38 747 milles nautiques, départ le 15 mai 2027, équipage de 6), sans en faire le seul inventaire.
- Dans le produit, le marketing et la documentation, n’utiliser que les chiffres officiels actés ici pour l’expédition (38 747 milles nautiques, 15 mai 2027, équipage de 6) et ceux de Blue Intelligence (31 780 marinas, 4 195 AMP, 285 ZEE).
- Ne pas porter le risque d’assurance en propre au lancement, ne pas détenir les fonds des utilisateurs hors PSP agréé, et ne pas scrappeur les annonces ou les API privées des plateformes concurrentes.
