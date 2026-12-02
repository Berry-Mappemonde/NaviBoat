# NaviBoat

**NaviBoat** est le « Uber de la circumnavigation » : une place de marché de voyage multi-escales qui met en relation capitaines, équipiers et, le cas échéant, locataires de cabine ou de coque, étape par étape.

Ce n’est pas un clone de SamBoat. Le marché de la location de bateaux est déjà consolidé (Click&Boat Group, SamBoat / Dream Yacht Group, fusion Boatsetter × GetMyBoat). NaviBoat se distingue par le **trajet découpé en legs**, le matching capitaine ↔ équipier, la carte maritime intelligente, les formalités et la météo par escale, et un **paiement séquestre capturé au départ de chaque étape**. Dès la Phase 1, le produit couvre tout le spectre : coque nue, charter avec skipper, cabine, et legs de grande croisière.

## Synergie avec les actifs existants

NaviBoat s’appuie sur les briques déjà construites par Clément Filisetti (NAVIGUIDE / Blue Intelligence / Berry-Mappemonde) :

- **Blue Intelligence** : 31 780 marinas, 4 195 aires marines protégées, 285 ZEE, pour ancrer chaque leg à un vrai port et signaler les zones sensibles.
- **NAVIGUIDE Simulator** : routage océanique, météo et fiches d’escales, pour donner à chaque étape une fenêtre de navigation et une ETA.
- **BI Escales** : autorisation puis capture conditionnelle au départ d’une bordée ou à l’arrivée d’une escale.

Stack visée pour le MVP : FastAPI, PostgreSQL/PostGIS, React/Leaflet, Stripe Connect.

## Documents

- Cahier des charges MVP (analyse publique sourcée, 2 décembre 2026, heure de Toronto, UTC-5) : [`docs/cahier-des-charges-mvp.md`](docs/cahier-des-charges-mvp.md)
- Arbitrages Phase 1 actés le 2 décembre 2026 : [`docs/adr-001-arbitrages-mvp.md`](docs/adr-001-arbitrages-mvp.md)
- Page interactive du cahier des charges : [Uber de la circumnavigation — cahier des charges MVP](https://cursor.com/canvas/store-44a3dc71-7ec9-4b11-9a75-a8cdae45cc03/6ba72ef5-bb7a-48a0-82ab-04f98226348f)

Le cahier des charges et l’ADR-001 séparent nettement deux régimes juridiques, ouverts ensemble dès le départ, à ne jamais mélanger dans une même fiche, un même prix ou une même facture :

- **Mode A** — co-navigation / caisse de bord (partage strict de frais, zéro bénéfice, quote-part du chef de bord, plafond affiché et tracé).
- **Mode B** — commercial (charter cabine ou location, skipper professionnel, navire à utilisation commerciale, assurance RC passagers).

## Arbitrages actés (ADR-001)

Décisions de Clément Filisetti, 2 décembre 2026 (heure de Toronto, UTC-5). Le détail, les conséquences techniques et les garde-fous sont dans [`docs/adr-001-arbitrages-mvp.md`](docs/adr-001-arbitrages-mvp.md).

1. **Produit Phase 1 — hybride complet.** Tout le spectre, du copycat fonctionnel de SamBoat (location de bateau entier / coque nue, journée ou croisière) à la location à la cabine avec skipper professionnel, jusqu’aux legs de grande croisière et de circumnavigation. Une seule entité `Listing` / `Offer` typée (`bareboat`, `skippered_charter`, `cabin`, `voyage_leg`) partage le même moteur carte/recherche, calendrier, séquestre et avis.
2. **Cadre légal — Mode A et Mode B ouverts dès le jour 1.** Co-navigation plafonnée et tracée d’un côté, charter commercial (capitaine 200 / BACPN, navire NUC, assurance RC passagers, contrat dématérialisé) de l’autre, avec séparation explicite dans le schéma, l’interface et la facturation.
3. **Couverture — monde entier + vitrine Berry-Mappemonde.** Carte mondiale dès le lancement, branchée sur les 31 780 marinas, 4 195 AMP et 285 ZEE de Blue Intelligence. Mise en avant de la route officielle de l’expédition Berry-Mappemonde (38 747 milles nautiques, départ le 15 mai 2027, équipage de 6) comme voyage inaugural multi-escales.
4. **Tarification — prix coûtant + 0,01 €.** Zéro marge plateforme au démarrage : répercussion transparente des frais réels de paiement/séquestre, plus 1 centime de frais NaviBoat par transaction, paramétrable sans refactoring. Objectif d’acquisition : 10 à 20 fois moins cher que les places de marché établies, sur la part prélevée par la plateforme.

Restent à préciser en cours de Phase 1 (hors de ces quatre arbitrages) : le partenariat courtier d’assurance, sans porter le risque, et le véhicule juridique détaillé (intermédiaire, PSP agréé, éventuelle immatriculation ORIAS).

## Licence et méthode

Les documents de ce dépôt s’appuient uniquement sur des sources publiques (centres d’aide, CGU, communiqués, sites institutionnels). Ils ne reproduisent ni code propriétaire, ni bases d’annonces, ni API privées.

## MVP — exécution locale

Prérequis : **Python 3.11+**, **Node.js 20+**.

### Backend (FastAPI + SQLite dev)

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Au démarrage, la base SQLite est créée et peuplée (voyage vitrine Berry-Mappemonde, offres types Mode A / Mode B, ports échantillon compatibles schéma Blue Intelligence). API : `http://127.0.0.1:8000/api/health`.

### PostgreSQL / PostGIS (local)

```bash
docker compose up -d db
cd backend
export NAVIBOAT_DATABASE_URL=postgresql+psycopg://naviboat:naviboat@localhost:5432/naviboat
python -m alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Variables d'environnement (`NAVIBOAT_` préfixe) : `DATABASE_URL`, `CORS_ORIGINS` (liste séparée par des virgules), `PSP_FEE_PERCENT`, `PSP_FEE_FIXED_EUR`.

### Frontend (React + Vite + Leaflet)

```bash
cd frontend
npm install
npm run dev
```

Interface : `http://127.0.0.1:5173` (proxy `/api` → backend). Aucune clé API carte : tuiles OpenStreetMap.

### Tests et build

```bash
cd backend && python -m pytest -q
cd frontend && npm run typecheck && npm run build
```

La CI GitHub Actions (`.github/workflows/ci.yml`) exécute les mêmes vérifications sur chaque push et pull request.
