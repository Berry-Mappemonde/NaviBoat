# NaviBoat — Plan de développement ingénierie

> Base vérifiée : `Berry-Mappemonde/NaviBoat`, branche `main`, commit `cdbf0a49` (CI verte, 2 décembre 2026, heure de Toronto, UTC-5).
> Rédigé le 2 décembre 2026. Document de pilotage : à faire évoluer à chaque jalon. Non poussé sur GitHub.

Chiffres de référence (seuls autorisés) : expédition Berry-Mappemonde 38 747 mn, départ le 15 mai 2027, équipage de 6 ; Blue Intelligence 31 780 marinas, 4 195 AMP, 285 ZEE ; tarification coût + 0,01 €.

---

## 1. Synthèse

Le MVP fusionné est un prototype fonctionnel et cohérent avec l'ADR-001 (offre unifiée typée, Mode A / Mode B, calcul coût + 0,01 €, séquestre simulé, vitrine Berry-Mappemonde), mais tout tourne sur SQLite avec `create_all`, sans utilisateurs, sans PSP réel et avec 20 ports d'échantillon. Le plan industrialise en six jalons (M1 → M6) et 10 sprints de deux semaines, du 7 décembre 2026 au 7 mai 2027, avec hypercare du 10 au 14 mai 2027, veille du départ du 15 mai 2027.

| Indicateur (commit `cdbf0a49`) | Valeur |
| --- | --- |
| Endpoints REST | 14 (6 routeurs sous `/api`) |
| Tables SQLAlchemy | 8 |
| Tests pytest | 14 (verts) |
| Ports seed | 20 (sur 31 780 marinas Blue Intelligence) |
| Offres seed | 16 (10 legs Berry-Mappemonde + 2 legs « hop » + 4 offres Mode B) |

---

## 2. Baseline M0 — inventaire vérifié

### 2.1 Arborescence

```
.github/workflows/ci.yml
README.md · docs/cahier-des-charges-mvp.md · docs/adr-001-arbitrages-mvp.md
backend/
  app/main.py · config.py · database.py
  app/api/router.py · api/routes/{bookings,health,offers,ports,pricing,voyages}.py
  app/models/{booking,enums,offer,port,tariff,voyage}.py
  app/schemas/common.py
  app/services/{escrow,pricing,validation}.py
  app/seed/run_seed.py
  requirements.txt · pytest.ini
  tests/{conftest,test_api,test_escrow,test_models,test_pricing,test_validation}.py
frontend/
  package.json · vite.config.ts · tsconfig.json · index.html
  src/{App.tsx,MapView.tsx,api.ts,main.tsx,styles.css,vite-env.d.ts}
```

### 2.2 Endpoints existants (préfixe `/api`)

| Méthode | Chemin | Fichier | Rôle |
| --- | --- | --- | --- |
| GET | `/health` | `routes/health.py` | Sonde de vie |
| GET | `/offers` | `routes/offers.py` | Liste filtrée `offer_type`, `legal_mode`, `active_only` |
| GET | `/offers/{offer_id}` | `routes/offers.py` | Détail offre |
| GET | `/offers/{offer_id}/compliance` | `routes/offers.py` | Résultat de `validate_offer_compliance` |
| GET | `/ports` | `routes/ports.py` | Recherche nom `q` + bbox `min_lat/max_lat/min_lon/max_lon`, `limit` ≤ 2000 |
| GET | `/ports/catalog/stats` | `routes/ports.py` | Compteurs de référence 31 780 / 4 195 / 285 (constantes) + ports/offres seed |
| GET | `/voyages` | `routes/voyages.py` | Liste (option `showcase_only`) |
| GET | `/voyages/showcase/berry-mappemonde` | `routes/voyages.py` | Vitrine (`voyage-berry-mappemonde`) |
| GET | `/voyages/{voyage_id}` | `routes/voyages.py` | Détail voyage + legs |
| GET | `/pricing/preview` | `routes/pricing.py` | Ventilation coût + frais PSP + 0,01 € |
| POST | `/bookings` | `routes/bookings.py` | Réservation + autorisation séquestre simulée |
| POST | `/bookings/escrow/{escrow_id}/departure` | `routes/bookings.py` | Capture au départ du leg |
| POST | `/bookings/escrow/{escrow_id}/arrival` | `routes/bookings.py` | Capture à l'arrivée |
| POST | `/bookings/escrow/{escrow_id}/release` | `routes/bookings.py` | Libération après fenêtre de versement |

### 2.3 Modèles

| Table | Modèle | Points clés |
| --- | --- | --- |
| `offers` | `Offer` | `offer_type` × `legal_mode`, champs Mode A (`daily_cost_cap_per_person_eur`, `zero_profit_acknowledged`, `skipper_equal_share`) et Mode B (`nuc_flag`, `skipper_credential`, `passenger_liability_insurance_ref`, `deposit_amount_eur`), `base_amount_eur` en `Float` |
| `cost_share_ledgers` | `CostShareLedger` | Mode A, `items_json` texte, `cap_respected` booléen déclaratif |
| `ports` | `Port` | `latitude`/`longitude` `Float`, commentaire « PostGIS-ready » |
| `tariff_config` | `TariffConfig` | `naviboat_fee_amount` 0,01, `psp_fee_percent` 0,029, `psp_fee_fixed` 0,25, `effective_from/to` |
| `voyages` | `Voyage` | `showcase_flag`, `total_distance_nm`, `departure_date`, `crew_size` |
| `voyage_legs` | `VoyageLeg` | `leg_index`, ports, `departure_at`, `arrival_eta`, `distance_nm`, `berths_total/left` |
| `bookings` | `Booking` | `guest_name` texte libre, statut `BookingStatus` |
| `escrow_authorizations` | `EscrowAuthorization` | 1 par booking, `ALLOWED_TRANSITIONS` authorized → capture_pending → captured → released, branche refunded |

Enums (`models/enums.py`) : `OfferType` (4), `LegalMode` (2, alias ADR `cost_share` / `commercial`), `BookingStatus` (4), `EscrowStatus` (5), `CaptureTrigger` (`leg_departure`, `leg_arrival`, `checkin`).

### 2.4 Services, seed, frontend, CI

- `services/pricing.py` : `Decimal` + `ROUND_HALF_UP`, `total = base + psp + naviboat_fee`, tarif lu dans `TariffConfig` (créé à la volée s'il manque).
- `services/escrow.py` : machine à états en mémoire de transaction, pas de PSP.
- `services/validation.py` : règles Mode A / Mode B appliquées au moment du `POST /bookings` uniquement.
- `seed/run_seed.py` : 20 ports, voyage vitrine (38 747 mn, 15 mai 2027, équipage de 6, 10 legs), `voyage-med-hop`, `voyage-atlantic-hop`, 4 offres Mode B.
- Frontend React 18 + Vite 5 + TypeScript 5.6 + `react-leaflet` 4 : vues `explore` / `berry`, filtres, ventilation de prix, polylignes droites entre ports, tuiles OSM sans clé.
- CI `.github/workflows/ci.yml` : job `backend` (Python 3.11, pytest) et job `frontend` (Node 20, typecheck + build) ; push sur `main` et `"paypal-*"`.

### 2.5 Écarts constatés à industrialiser

| # | Écart | Preuve | Gravité |
| --- | --- | --- | --- |
| G1 | SQLite + `Base.metadata.create_all`, aucune migration | `database.py` `init_db()` | Bloquant prod |
| G2 | Montants en `Float` en base | `Offer.base_amount_eur`, `EscrowAuthorization.authorized_amount_eur` | Bloquant finance |
| G3 | Aucun utilisateur, auth ni RBAC | `Booking.guest_name` texte libre | Bloquant |
| G4 | Séquestre 100 % simulé, sans idempotence, sans void/refund exposé | `services/escrow.py`, `routes/bookings.py` | Bloquant |
| G5 | Conformité Mode A/B seulement applicative, au checkout | `assert_offer_valid` dans `create_booking` | Élevée |
| G6 | `voyage_leg` commercial accepté avec NUC OU assurance (ADR exige toutes les preuves) | `validation.py` | Élevée |
| G7 | `berths_left` jamais décrémenté, pas de verrou de concurrence | `create_booking_with_escrow` | Élevée |
| G8 | Somme des `distance_nm` des 10 legs seed = 25 700 mn, différente du total 38 747 mn ; `departure_at` identique pour les 10 legs | `BERRY_LEG_CHAIN`, `base_depart` | Moyenne |
| G9 | Bbox flottante sans index spatial ni antiméridien ; le front charge `limit=500` ports d'un coup | `routes/ports.py`, `api.ts` | Moyenne |
| G10 | `offer-skippered-cannes` titré « Cannes » mais `origin_port_id = port-split` | `_seed_sample_offers` | Faible |
| G11 | CORS codé en dur, `datetime.utcnow` naïf, libellé de frais en anglais | `main.py`, modèles, `pricing.py` | Faible |
| G12 | Pas de lint, typage Python, couverture, tests front ni E2E ; filtre `"paypal-*"` | `ci.yml` | Moyenne |

---

## 3. Architecture cible

```
[Navigateur React/TS + Leaflet] --HTTPS--> [API FastAPI (uvicorn/gunicorn)]
[API] --SQLAlchemy 2 / Alembic--> [PostgreSQL 16 + PostGIS 3.4]
[API] --enqueue / cache--> [Redis] --> [Workers Arq : captures planifiées, réconciliation, ingestion]
[PSP Stripe Connect | PayPal] --webhooks signés--> [API /webhooks] --outbox--> [Workers]
[Workers] --API PSP (Idempotency-Key)--> [PSP]
[Pipeline Blue Intelligence (Blue-Intelligence-Map)] --GeoJSON / ETL--> [PostGIS : ports, mpas, eez]
[NAVIGUIDE Simulator] --routes, ETA, météo--> [API services/naviguide_client.py]
[Stockage objet S3 (justificatifs, KYC, contrats)] <-- [API]
[OpenTelemetry + Sentry + logs JSON] <-- API, Workers, Front
```

### ADR proposées

| ADR | Décision | Justification | Alternative écartée |
| --- | --- | --- | --- |
| ADR-002 | PostgreSQL 16 + PostGIS 3.4, `geography(Point/MultiPolygon, 4326)` + index GiST | Requêtes bbox/rayon indexées, `ST_Intersects` AMP/ZEE, déjà visé par l'ADR-001 | MongoDB géospatial (pas de contraintes relationnelles fortes) |
| ADR-003 | Alembic, migrations expand/contract, plus aucun `create_all` hors tests | Zéro downtime, rejouable | `create_all` actuel |
| ADR-004 | Montants en unités mineures `BIGINT` (centimes) + `currency CHAR(3)` | Pas d'erreurs flottantes, ledger exact | `Float` actuel |
| ADR-005 | Ledger en partie double interne, source de vérité ; PSP = source de vérité des fonds | Réconciliation, audit, litiges | Statut porté par la seule table escrow |
| ADR-006 | Stripe Connect (comptes Express, `capture_method=manual`, charges séparées + transferts) en PSP principal ; adaptateur PayPal (savoir-faire `BI-Escales-PayPal`) derrière la même interface `PaymentProvider` | KYC/KYB délégué, payouts multi-pays, empreinte carte | PSP unique codé en dur |
| ADR-007 | Redis + Arq (async natif) pour tâches planifiées et outbox | Cohérent FastAPI async, léger | Celery (plus lourd) |
| ADR-008 | Auth OIDC externe (JWT RS256) + RBAC applicatif en base | Pas de gestion de mots de passe maison | Sessions maison |
| ADR-009 | Carte : Leaflet conservé (ADR-001) ; points en GeoJSON clusterisé par viewport, polygones AMP/ZEE en tuiles vectorielles `ST_AsMVT` | 31 780 points + polygones lourds fluides | Envoyer tout le référentiel au client |
| ADR-010 | Déploiement conteneurisé, staging + prod (cible Render, à confirmer) | Blueprints, Postgres managé, preview envs | VPS manuel |

---

## 4. Modèle de données & cloisonnement Mode A / Mode B

### 4.1 Tables cibles

| Domaine | Tables | Contraintes clés |
| --- | --- | --- |
| Identité | `users`, `user_roles`, `profiles` (PII chiffrées) | `UNIQUE(oidc_sub)`, rôles énumérés |
| Flotte & titres | `vessels`, `skipper_credentials`, `insurance_policies`, `documents` | `credential_type IN (capitaine_200, bacpn, titre_etranger)`, `verified_at`, `expires_at` |
| Catalogue | `offers` (étendue), `availability` | `EXCLUDE USING gist (vessel_id WITH =, period WITH &&)` pour coque nue |
| Voyages | `voyages`, `voyage_legs` (+ `route geography(LineString)`) | `UNIQUE(voyage_id, leg_index)`, `CHECK (berths_left BETWEEN 0 AND berths_total)` |
| Référentiel BI | `ports`, `mpas`, `eez`, `port_mpa`, `port_eez` | GiST sur `geom`, `source_version`, `source_id` unique |
| Réservations | `bookings`, `booking_seats` | Verrou `SELECT … FOR UPDATE` sur le leg |
| Mode A | `cost_share_ledgers`, `cost_share_items`, `receipts` | items justifiés, plafond recalculé en base |
| Mode B | `invoices`, `invoice_lines`, `tax_rates` | facture interdite si `legal_mode = co_navigation` |
| Finance | `payment_intents`, `escrow_holds`, `ledger_accounts`, `journal_entries`, `journal_lines`, `payouts`, `disputes`, `psp_events`, `idempotency_keys`, `outbox` | équilibre débit = crédit par écriture, `UNIQUE(psp_event_id)` |
| Paramétrage | `tariff_config` (versionnée) | `EXCLUDE` sur chevauchement de période |
| Audit | `audit_log` | append-only, chaînage de hash |

### 4.2 Règles Mode A / Mode B

| Règle | Mode A `co_navigation` | Mode B `commercial_charter` |
| --- | --- | --- |
| Types d'offre | `voyage_leg` uniquement | `bareboat`, `skippered_charter`, `cabin`, `voyage_leg` |
| Prix | plafond de participation / jour / personne, soldé sur ledger | prix de location ou de charter |
| Bénéfice | interdit, quote-part du chef de bord incluse | autorisé |
| Pièces | justificatifs de frais | NUC, brevet capitaine 200 / BACPN ou titre reconnu, assurance RC passagers |
| Caution | interdite | autorisée (empreinte proche du check-in) |
| Document financier | relevé de caisse de bord, pas de facture de transport | contrat + facture avec TVA |
| Frais NaviBoat | 0,01 € | 0,01 € |
| DAC7 | qualification avec un conseil | déclarable |

### 4.3 Contraintes SQL (migration Alembic)

```sql
ALTER TABLE offers ADD CONSTRAINT ck_offer_type_mode
  CHECK (offer_type = 'voyage_leg' OR legal_mode = 'commercial_charter');
ALTER TABLE offers ADD CONSTRAINT ck_mode_a
  CHECK (legal_mode <> 'co_navigation' OR (
    daily_cost_cap_per_person_minor > 0
    AND zero_profit_acknowledged AND skipper_equal_share
    AND deposit_amount_minor IS NULL));
ALTER TABLE offers ADD CONSTRAINT ck_mode_b
  CHECK (legal_mode <> 'commercial_charter' OR (
    vessel_nuc_verified AND insurance_policy_id IS NOT NULL));
ALTER TABLE offers ADD CONSTRAINT ck_voyage_leg
  CHECK (offer_type <> 'voyage_leg' OR (
    origin_port_id IS NOT NULL AND dest_port_id IS NOT NULL AND voyage_id IS NOT NULL));
-- invoices : trigger BEFORE INSERT refusant toute facture liée à une offre Mode A
-- legal_mode immuable après publication : trigger BEFORE UPDATE
```

---

## 5. Moteur financier « coût + 0,01 € » & séquestre

`total = montant_offre_ou_quote_part + frais_psp_réels + 0,01 €`

- Le calcul reste dans `backend/app/services/pricing.py`, passé en entiers (centimes), tarif lu dans `TariffConfig`.
- Les frais PSP affichés au checkout sont une estimation à partir du barème ; les frais réels proviennent de la balance transaction du PSP et sont régularisés dans le ledger.

### 5.1 Machine à états du séquestre (cible)

`requires_payment_method` → `authorized` → (`reauth_required` → `authorized`) → `capture_scheduled` → `captured` → `payout_pending` → `paid_out`
Branches : `authorized`/`capture_scheduled` → `voided` (annulation avant capture) ; `captured` → `refunded_partial` / `refunded` ; `captured`/`paid_out` → `disputed` → `dispute_won` / `dispute_lost` ; tout état PSP → `failed`.

Déclencheurs : `leg.departed` (check-in signé par le capitaine), `leg.arrived` (arrivée d'escale), `booking.cancelled`, clause météo, expiration d'autorisation.

### 5.2 Écritures du ledger (centimes)

| Événement | Débit | Crédit |
| --- | --- | --- |
| Autorisation | — (hors bilan, `escrow_holds`) | — |
| Capture | `psp_clearing` | `escrow_liability` (base) + `naviboat_fee_revenue` (0,01 €) + `psp_fee_recovery` |
| Frais PSP réels | `psp_fee_expense` | `psp_clearing` |
| Versement J+1 | `escrow_liability` | `host_payable` → `psp_clearing` au payout |
| Remboursement | `escrow_liability` | `psp_clearing` |
| Régularisation Mode A (sous plafond) | `escrow_liability` | `guest_refund` |

Invariants : somme des débits = somme des crédits par `journal_entry` (trigger différé) ; aucun solde négatif sur `escrow_liability` par booking.

### 5.3 Fiabilité

- Clés d'idempotence : en-tête `Idempotency-Key` sur tout POST financier, table `idempotency_keys(key, request_hash, response, expires_at)` ; même clé transmise au PSP.
- Webhooks signés : vérification `Stripe-Signature` (ou PayPal `verify-webhook-signature`), stockage brut dans `psp_events` avec `UNIQUE(event_id)`, traitement asynchrone, rejouable.
- Outbox transactionnelle pour toute action PSP déclenchée par un changement d'état.
- Autorisation carte limitée à 7 jours en général : enregistrement du moyen de paiement (SetupIntent) à la réservation, autorisation off-session à J-7 du leg, capture au départ ou à l'arrivée, gestion SCA.
- Annulation / void automatique : job Arq sur legs annulés, autorisations expirées, conditions météo.
- Réconciliation quotidienne : rapprochement ledger ↔ balance transactions ↔ payouts, rapport d'écarts, alerte si écart > 0 centime.
- KYC/KYB : comptes connectés Stripe Express (capitaines, loueurs), payouts bloqués tant que `charges_enabled`/`payouts_enabled` faux ; pièces Mode B revues par `ops_compliance`.

---

## 6. Intégration des actifs Berry-Mappemonde

### 6.1 Blue Intelligence → PostGIS

1. Contrat d'export : GeoJSON versionné produit par `Blue-Intelligence-Map` (modules `backend/app/services/marina_world.py`, `zee_crossings.py`, `geojson_import.py`, workflow `weekly-data-build.yml`).
2. ETL `backend/app/ingest/blue_intelligence/` : chargement en table de staging, validation (géométries `ST_IsValid`, SRID 4326, doublons), upsert idempotent par `source_id`, `source_version`.
3. Contrôles de comptage bloquants : 31 780 marinas, 4 195 AMP, 285 ZEE ; `/api/ports/catalog/stats` lit les comptes réels en base au lieu des constantes.
4. Index : GiST sur `geom`, `pg_trgm` sur `name`, colonnes géométriques simplifiées par niveau de zoom pour AMP/ZEE.
5. Jointures précalculées `port_mpa` / `port_eez` (`ST_Intersects`, `ST_DWithin`) pour alerter « zone sensible » sur chaque leg.
6. Licence : vérifier `backend/data/LICENSE_EEZ_v12.txt` (Blue-Intelligence-Map) pour l'usage commercial.

API viewport : `GET /api/geo/ports?bbox=minLon,minLat,maxLon,maxLat&zoom=z` (`ST_MakeEnvelope`, gestion de l'antiméridien par découpage de bbox, clustering serveur aux faibles zooms), `GET /api/geo/tiles/{layer}/{z}/{x}/{y}.mvt` pour `mpas` et `eez`. Cibles : p95 < 150 ms (bbox), payload < 200 Ko, cache Redis + ETag.

Frontend : `frontend/src/map/` (hook `useViewportPorts` avec debounce sur `moveend`, couche cluster, couches AMP/ZEE activables), suppression du chargement global `fetchPorts()`.

### 6.2 NAVIGUIDE Simulator

- Client `backend/app/services/naviguide_client.py` (HTTP, timeouts, retries, cache) : route, distance, ETA, fenêtres météo par leg.
- `voyage_legs.route geography(LineString)` + `distance_nm` calculée ; le front dessine la route réelle au lieu de segments droits.
- Vitrine Berry-Mappemonde : voyage `voyage-berry-mappemonde` (38 747 mn, départ le 15 mai 2027, équipage de 6) ; test d'invariant : somme des legs = 38 747 mn, chronologie `departure_at` croissante, `berths_total` = 6.
- Mode dégradé si NAVIGUIDE indisponible : dernière route connue + bannière.

---

## 7. Feuille de route M0 → M6

Sprints de deux semaines (heure de Toronto, UTC-5). Pause du 21 décembre 2026 au 1er janvier 2027.

| Sprint | Dates |
| --- | --- |
| S1 | 7 → 18 déc. 2026 |
| S2 | 4 → 15 janv. 2027 |
| S3 | 18 → 29 janv. 2027 |
| S4 | 1er → 12 févr. 2027 |
| S5 | 15 → 26 févr. 2027 |
| S6 | 1er → 12 mars 2027 |
| S7 | 15 → 26 mars 2027 |
| S8 | 29 mars → 9 avr. 2027 |
| S9 | 12 → 23 avr. 2027 |
| S10 | 26 avr. → 7 mai 2027 |
| Hypercare | 10 → 14 mai 2027 |

### M0 — Baseline (livré le 2 décembre 2026)
Commit `cdbf0a49`, 14 endpoints, 8 tables, 14 tests verts, CI backend + frontend.

### M1 — Fondations industrielles (S1)
- Objectifs : PostgreSQL/PostGIS + Alembic, CI durcie, conformité alignée sur l'ADR-001.
- Livrables : `backend/alembic/`, `backend/app/database.py`, `backend/app/config.py`, `docker-compose.yml`, `.github/workflows/ci.yml`, `.github/workflows/ci-postgis.yml`, `backend/app/services/validation.py`, `backend/app/seed/run_seed.py`.
- Dépendances : aucune.
- Estimation : 4 j-agent.
- DoD : `alembic upgrade head` sur base vide = schéma complet ; tests verts sur SQLite et PostGIS ; ruff + mypy + eslint dans la CI ; `"paypal-*"` retiré ; G6, G8 (chronologie), G10, G11 corrigés.

### M2 — Identité, rôles & conformité (S2–S3)
- Objectifs : comptes, RBAC, flotte, titres, assurances, contraintes Mode A/B en base, publication d'offre.
- Livrables : `backend/app/auth/`, `backend/app/api/deps.py`, `backend/app/models/{user,vessel,credential,insurance,document,audit}.py`, `backend/app/api/routes/{me,vessels,compliance}.py`, `POST /api/offers`.
- Dépendances : M1.
- Estimation : 9 j-agent.
- DoD : aucune route d'écriture sans JWT ; une offre Mode A non conforme est refusée par PostgreSQL (test d'intégration) ; `legal_mode` immuable après publication ; audit log append-only testé.

### M3 — Référentiel géospatial Blue Intelligence & carte (S3–S5, en parallèle de M2)
- Objectifs : 31 780 marinas, 4 195 AMP, 285 ZEE dans PostGIS, recherche par viewport.
- Livrables : `backend/app/ingest/blue_intelligence/`, `backend/app/models/geo.py`, `backend/app/api/routes/geo.py`, `frontend/src/map/`, `frontend/src/MapView.tsx`.
- Dépendances : M1 (PostGIS).
- Estimation : 8 j-agent.
- DoD : comptes exacts contrôlés par le pipeline ; p95 bbox < 150 ms sur 31 780 points ; carte jamais vide sur une zone sans offre ; `catalog/stats` lit la base.

### M4 — Moteur financier & séquestre PSP (S5–S8)
- Objectifs : ledger en partie double, Stripe Connect sandbox, webhooks, machine à états v2, réconciliation, facturation Mode B, régularisation Mode A.
- Livrables : `backend/app/services/{ledger,escrow,reconciliation}.py`, `backend/app/services/psp/{base,stripe_adapter,paypal_adapter}.py`, `backend/app/api/routes/webhooks.py`, `backend/app/workers/`, `backend/app/models/{ledger,payment,invoice}.py`.
- Dépendances : M2 (comptes connectés, KYC).
- Estimation : 14 j-agent.
- DoD : tests de propriété (Hypothesis) verts ; aucun double débit sous rejeu de webhooks ; réconciliation sandbox à 0 écart sur 7 jours ; void automatique testé ; factures uniquement en Mode B.

### M5 — NAVIGUIDE, vitrine Berry-Mappemonde & parcours de réservation (S7–S9)
- Objectifs : routes réelles, vitrine cohérente, checkout complet Mode A et Mode B.
- Livrables : `backend/app/services/naviguide_client.py`, migration `voyage_legs.route`, `frontend/src/pages/{Checkout,Booking,Ledger}.tsx`, `frontend/e2e/` (Playwright).
- Dépendances : M3, M4.
- Estimation : 9 j-agent.
- DoD : somme des legs = 38 747 mn ; départ le 15 mai 2027 ; `berths_total` = 6 ; parcours E2E « réserver un leg Mode A » et « réserver une cabine Mode B » verts en CI.

### M6 — Pré-production, sécurité & lancement (S9–S10 + hypercare)
- Objectifs : staging + prod, observabilité, sécurité, charge, runbooks.
- Livrables : `render.yaml` (ou équivalent), `backend/app/observability.py`, `.github/workflows/deploy.yml`, `docs/runbooks/`.
- Dépendances : M4, M5.
- Estimation : 7 j-agent.
- DoD : gel fonctionnel le 30 avril 2027 ; ZAP baseline sans alerte haute ; test de charge validé ; restauration de sauvegarde testée ; prod ouverte avant le 15 mai 2027.

---

## 8. Backlog des prochaines PRs (agents cloud Cursor)

Contraintes : 3 agents cloud simultanés au maximum, une PR = un sujet, CI verte obligatoire avant fusion, fichiers « possédés » par une seule PR par vague. Les numéros sont indicatifs (GitHub attribue le numéro à l'ouverture).

| PR | Vague | Titre | Périmètre | Dépend de | Estim. |
| --- | --- | --- | --- | --- | --- |
| #2 | 1 | `chore(ci)` hygiène CI | `ci.yml` : retrait `"paypal-*"`, ruff, mypy, eslint, `pytest-cov`, `concurrency` ; `backend/pyproject.toml`, `requirements-dev.txt`, `frontend/eslint.config.js` | — | 0,5 j |
| #3 | 1 | `feat(db)` PostgreSQL/PostGIS + Alembic + montants en centimes | `backend/alembic/`, `database.py`, `config.py` (CORS, env), modèles en `BIGINT` minor units, `docker-compose.yml`, `.github/workflows/ci-postgis.yml` | — | 1,5 j |
| #4 | 1 | `fix(domain)` conformité ADR-001 + seed cohérent + tests de propriété | `services/validation.py` (G6), `services/pricing.py` (entiers), `schemas/common.py`, `seed/run_seed.py` (G8 chronologie, G10), tests Hypothesis | — | 1,5 j |
| #5 | 2 | `feat(auth)` OIDC + utilisateurs + RBAC | `app/auth/`, `api/deps.py`, `models/user.py`, migration | #3 | 2 j |
| #6 | 2 | `feat(compliance)` flotte, titres, assurances, documents S3 | `models/{vessel,credential,insurance,document}.py`, `routes/compliance.py` | #5 | 2,5 j |
| #7 | 2 | `feat(offers)` contraintes CHECK Mode A/B + `POST /api/offers` + audit log | migration, `routes/offers.py`, `models/audit.py` | #3, #4 | 2 j |
| #8 | 3 | `feat(geo)` ingestion Blue Intelligence → PostGIS | `app/ingest/blue_intelligence/`, `models/geo.py` | #3 | 2,5 j |
| #9 | 3 | `feat(geo)` API viewport + clustering + MVT | `routes/geo.py`, `routes/ports.py` | #8 | 2 j |
| #10 | 3 | `feat(map)` carte viewport + couches AMP/ZEE | `frontend/src/map/`, `MapView.tsx`, `api.ts` | #9 | 2 j |
| #11 | 4 | `feat(finance)` ledger en partie double + idempotence | `services/ledger.py`, `models/ledger.py`, middleware | #3 | 2,5 j |
| #12 | 4 | `feat(workers)` Redis + Arq + outbox | `app/workers/`, `docker-compose.yml` | #3 | 1,5 j |
| #13 | 4 | `feat(psp)` adaptateur Stripe Connect (manual capture, J-7) | `services/psp/` | #5, #11 | 3 j |
| #14 | 5 | `feat(psp)` webhooks signés + `psp_events` | `routes/webhooks.py` | #12, #13 | 1,5 j |
| #15 | 5 | `feat(escrow)` machine à états v2 + void auto + réconciliation | `services/escrow.py`, `services/reconciliation.py` | #11–#14 | 3 j |
| #16 | 5 | `feat(billing)` factures Mode B + TVA + ledger Mode A justifié | `models/invoice.py`, `services/cost_share.py` | #7, #11 | 2,5 j |
| #17 | 6 | `feat(naviguide)` client + routes LineString + vitrine 38 747 mn | `services/naviguide_client.py`, seed | #8 | 2,5 j |
| #18 | 6 | `feat(checkout)` parcours de réservation + Playwright | `frontend/src/pages/`, `frontend/e2e/` | #10, #15 | 3 j |
| #19 | 6 | `feat(obs)` OpenTelemetry + Sentry + logs JSON | `app/observability.py`, front | #2 | 1,5 j |
| #20 | 7 | `chore(deploy)` staging + prod + migrations zéro downtime | `render.yaml`, `deploy.yml` | #3, #19 | 2 j |
| #21 | 7 | `chore(security)` ZAP, gitleaks, rate limiting, en-têtes | CI, middleware | #20 | 1,5 j |

Ordre de fusion de la vague 1 : #2 → #4 → #3 (rebase de #3 sur `main` si conflit sur les modèles).

---

## 9. Qualité, sécurité, tests & CI/CD

### 9.1 Pyramide de tests

| Niveau | Outils | Cible |
| --- | --- | --- |
| Unitaires | pytest | ≥ 90 % de couverture sur `services/` |
| Propriété | Hypothesis (`RuleBasedStateMachine`) | prix : `total = base + psp + 0,01 €`, arrondis ; ledger équilibré ; aucune transition illégale |
| Intégration | pytest + testcontainers PostGIS | contraintes CHECK Mode A/B, requêtes bbox, migrations up/down |
| Contrat | Schemathesis sur l'OpenAPI FastAPI ; types front générés (`openapi-typescript`) | 0 dérive entre `api.ts` et l'API |
| E2E | Playwright | parcours Mode A, Mode B, vitrine Berry-Mappemonde |
| Charge | k6 | bbox p95 < 150 ms, checkout p95 < 400 ms |

### 9.2 Sécurité applicative

- RBAC : `guest`, `crew`, `captain`, `owner`, `ops_compliance`, `finance`, `admin` ; contrôles par dépendance FastAPI et par ressource.
- Audit log immuable : `audit_log` append-only (`REVOKE UPDATE, DELETE`), chaînage SHA-256, export périodique.
- PII : chiffrement applicatif (enveloppe KMS) des pièces et coordonnées, documents S3 chiffrés à URL signée, rétention RGPD.
- Secrets : variables d'environnement du fournisseur d'hébergement, gitleaks en CI, rotation des clés PSP.
- Anti-fraude Mode A : plafond recalculé à partir des justificatifs, blocage si quote-part du chef de bord absente, détection de récurrence suspecte (même capitaine, fréquence, montants au plafond), revue manuelle.
- Webhooks : signature obligatoire, tolérance d'horodatage, rejeu idempotent.

### 9.3 Pipeline CI/CD

1. PR : lint (ruff, eslint), types (mypy, `tsc`), tests unitaires, tests PostGIS, contrat OpenAPI, build front.
2. `main` : mêmes jobs + E2E Playwright + image Docker.
3. Staging : déploiement automatique, `alembic upgrade head` en pré-déploiement, smoke tests.
4. Prod : promotion manuelle, migrations expand/contract (`lock_timeout`, `CREATE INDEX CONCURRENTLY`), rollback applicatif.
5. Observabilité : OpenTelemetry (traces FastAPI, SQLAlchemy, Arq), Sentry front + back, logs JSON avec `request_id`, alertes webhooks en échec et écarts de réconciliation.

Diff CI immédiat (PR #2) :

```yaml
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
```

---

## 10. Registre des risques

| # | Risque | Prob. | Impact | Mitigation |
| --- | --- | --- | --- | --- |
| R1 | Requalification du Mode A en transport rémunéré | Moyenne | Critique | Contraintes en base, ledger justifié, anti-fraude, avis juridique avant ouverture |
| R2 | Autorisation carte expirée avant un leg lointain | Élevée | Élevé | SetupIntent + autorisation J-7 off-session, gestion SCA |
| R3 | Statut de détention de fonds (intermédiation en paiement) | Moyenne | Critique | Fonds uniquement chez un PSP agréé, validation juridique du montage Connect |
| R4 | Licence des données ZEE pour usage commercial | Moyenne | Élevé | Revue de `LICENSE_EEZ_v12.txt`, attribution, alternative si restriction |
| R5 | Performance carte (31 780 points + polygones) | Moyenne | Moyen | GiST, clustering, MVT, cache, budgets p95 |
| R6 | Incohérence de la vitrine (legs seed ≠ 38 747 mn) | Certaine | Moyen | Route NAVIGUIDE + test d'invariant (PR #17) |
| R7 | Titres Mode B falsifiés ou expirés | Moyenne | Élevé | Revue manuelle, expiration surveillée, blocage du checkout |
| R8 | TVA, DAC7, facturation | Moyenne | Élevé | Conseil fiscal, export DAC7, factures Mode B uniquement |
| R9 | Conflits de fusion avec 3 agents en parallèle | Élevée | Moyen | Vagues, propriété des fichiers, PR atomiques |
| R10 | Glissement avant le 15 mai 2027 | Moyenne | Élevé | Gel le 30 avril 2027, priorité vitrine + Mode A |
| R11 | Fuite de PII (pièces, brevets) | Faible | Critique | Chiffrement, URL signées, accès RBAC, audit |
| R12 | Dépendance à NAVIGUIDE | Moyenne | Moyen | Cache, mode dégradé, contrat d'API versionné |

---

## 11. Sources inspectées

- https://github.com/Berry-Mappemonde/NaviBoat/tree/cdbf0a49de737fd0650b141a0cdd7c44be074d09
- `README.md`, `docs/adr-001-arbitrages-mvp.md`, `docs/cahier-des-charges-mvp.md`, `.github/workflows/ci.yml`
- `backend/app/**`, `backend/tests/**`, `backend/requirements.txt`, `frontend/package.json`, `frontend/src/**`
- Dépôts sources de données : `Berry-Mappemonde/Blue-Intelligence-Map`, `Berry-Mappemonde/NAVIGUIDE`, `Berry-Mappemonde/BI-Escales-PayPal`
