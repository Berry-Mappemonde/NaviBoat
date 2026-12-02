# NaviBoat

**NaviBoat** est le « Uber de la circumnavigation » : une place de marché de voyage multi-escales qui met en relation capitaines, équipiers et, le cas échéant, locataires de cabine ou de coque, étape par étape.

Ce n’est pas un clone de SamBoat. Le marché de la location de bateaux est déjà consolidé (Click&Boat Group, SamBoat / Dream Yacht Group, fusion Boatsetter × GetMyBoat). NaviBoat se distingue par le **trajet découpé en legs**, le matching capitaine ↔ équipier, la carte maritime intelligente, les formalités et la météo par escale, et un **paiement séquestre capturé au départ de chaque étape**.

## Synergie avec les actifs existants

NaviBoat s’appuie sur les briques déjà construites par Clément Filisetti (NAVIGUIDE / Blue Intelligence / Berry-Mappemonde) :

- **Blue Intelligence** : 31 780 marinas, 4 195 aires marines protégées, 285 ZEE, pour ancrer chaque leg à un vrai port et signaler les zones sensibles.
- **NAVIGUIDE Simulator** : routage océanique, météo et fiches d’escales, pour donner à chaque étape une fenêtre de navigation et une ETA.
- **BI Escales** : autorisation puis capture conditionnelle au départ d’une bordée ou à l’arrivée d’une escale.

Stack visée pour le MVP : FastAPI, PostgreSQL/PostGIS, React/Leaflet, Stripe Connect.

## Documents

- Cahier des charges MVP (analyse publique sourcée, 2 décembre 2026, heure de Toronto, UTC-5) : [`docs/cahier-des-charges-mvp.md`](docs/cahier-des-charges-mvp.md)
- Page interactive du même cahier des charges : [Uber de la circumnavigation — cahier des charges MVP](https://cursor.com/canvas/store-44a3dc71-7ec9-4b11-9a75-a8cdae45cc03/6ba72ef5-bb7a-48a0-82ab-04f98226348f)

Le cahier des charges sépare nettement deux modes produit, à ne jamais mélanger dans une même fiche :

- **Mode A** — co-navigation / caisse de bord (partage strict de frais, zéro bénéfice, quote-part du chef de bord).
- **Mode B** — commercial (charter cabine ou location, skipper professionnel, navire à utilisation commerciale, assurance RC passagers).

## Arbitrages ouverts avant la Phase 1

Aucune de ces décisions n’est encore tranchée. Elles doivent l’être avant d’écrire la première ligne du MVP (cible : 4 à 6 semaines, un ou deux bassins pilotes).

1. **Produit prioritaire** — legs d’équipage (caisse de bord), charter cabine commercial, location coque nue, ou un hybride volontairement réduit à un bassin.
2. **Bassins ou routes pilotes** — par exemple Côte d’Azur / Baléares, et/ou un couloir atlantique saisonnier (Canaries – Cap-Vert – Antilles).
3. **Modèle de frais** — frais unique type Airbnb côté offreur, split fee, frais passager sans commission capitaine type BlaBlaCar, ou adhésion type VogAvecMoi.
4. **Ouverture de la co-navigation dès le MVP** — mode A dès la Phase 1, ou commencement uniquement par le flux commercial (mode B), juridiquement plus net.

Deux points de cadrage restent également à confirmer (détail dans le cahier des charges) : partenariat courtier d’assurance sans porter le risque, et véhicule juridique (intermédiaire, PSP agréé, éventuelle immatriculation ORIAS).

## Licence et méthode

Les documents de ce dépôt s’appuient uniquement sur des sources publiques (centres d’aide, CGU, communiqués, sites institutionnels). Ils ne reproduisent ni code propriétaire, ni bases d’annonces, ni API privées.
