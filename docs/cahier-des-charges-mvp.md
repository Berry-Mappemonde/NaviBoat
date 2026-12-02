# Uber de la circumnavigation — cahier des charges MVP

Cahier des charges MVP pour un mix Airbnb × SamBoat × Uber/BlaBlaCar, centré sur le voyage multi-escales, la confiance opérationnelle et le séquestre par étape.

Analyse 100 % publique, sourcée, sans copie de code ni d’annonces privées. Sources consultées le 2 décembre 2026 (heure de Toronto, UTC-5).

Page interactive associée : [Uber de la circumnavigation — cahier des charges MVP](https://cursor.com/canvas/store-44a3dc71-7ec9-4b11-9a75-a8cdae45cc03/6ba72ef5-bb7a-48a0-82ab-04f98226348f).

## Sommaire

- [Synthèse et positionnement](#synthèse-et-positionnement)
- [Marché consolidé des locations](#marché-consolidé-des-locations)
- [Comparatif sourcé des plateformes](#comparatif-sourcé-des-plateformes)
  - [Périmètre](#périmètre)
  - [Économie](#économie)
  - [Confiance, caution et assurance](#confiance-caution-et-assurance)
  - [Annulation et clause météo](#annulation-et-clause-météo)
  - [Acquisition et SEO](#acquisition-et-seo)
- [Mécaniques à importer](#mécaniques-à-importer)
  - [Airbnb](#airbnb)
  - [Uber](#uber)
  - [BlaBlaCar](#blablacar)
- [Bourses aux équipiers](#bourses-aux-équipiers)
- [Cadre juridique critique](#cadre-juridique-critique)
- [Architecture et modèle de données](#architecture-et-modèle-de-données)
- [Feuille de route MVP](#feuille-de-route-mvp)
- [Décisions à trancher](#décisions-à-trancher)
- [Sources principales](#sources-principales)

---

## Synthèse et positionnement

> **Ne pas cloner un catalogue de coques.** Un clone pur de SamBoat se heurte à un marché déjà consolidé et cher à l’acquisition. L’ouverture réaliste est un « Uber de la circumnavigation » : un voyage découpé en étapes, avec matching capitaine ↔ équipier, carte maritime intelligente, formalités et météo par escale, et paiement séquestre capturé au départ du leg.

Ce document est un reverse engineering fonctionnel exclusivement à partir de sources publiques (centres d’aide, CGU, pages d’assurance, communiqués, sites institutionnels). Aucun code propriétaire, aucune API privée et aucun scrap d’annonces n’ont été utilisés. Les chiffres non publiés ou contradictoires sont signalés comme tels, avec la source et la date.

La synthèse cible combine trois familles de mécaniques :

- le catalogue bateaux, la caution et l’assurance des places de marché type SamBoat et Click&Boat ;
- la confiance, la carte d’abord et le séjour/cabine d’Airbnb ;
- le trajet découpé en sous-trajets, le matching et le suivi d’Uber et surtout de BlaBlaCar.

Les actifs déjà disponibles chez Clément Filisetti rendent cette synthèse constructible : Blue Intelligence (31 780 marinas, 4 195 aires marines protégées, 285 ZEE), NAVIGUIDE Simulator (routage, météo, fiches d’escales) et BI Escales (autorisation puis capture conditionnelle au départ d’une bordée ou à l’arrivée d’une escale).

```mermaid
flowchart LR
  cat["Catalogue<br/>SamBoat / Click&Boat"] -->|bateau, caution, contrat| cible["Produit cible<br/>Voyage multi-escales"]
  trust["Confiance<br/>Airbnb"] -->|carte, avis, Instant Book| cible
  legs["Étapes<br/>BlaBlaCar / Uber"] -->|matching et legs| cible
  nav["Mer intelligente<br/>NAVIGUIDE / BI"] -->|météo, ZEE, séquestre| cible
```

### Pourquoi cet angle tient

- Le besoin réel d’une circumnavigation ou d’une longue croisière, c’est de pourvoir des équipiers ou des cabines étape par étape, pas seulement de louer une coque au départ.
- Les bourses aux équipiers actuelles mettent en relation, mais ne portent presque jamais le paiement, le routage, les formalités ni une vérification structurée.
- Blue Intelligence, NAVIGUIDE et BI Escales existent déjà et couvrent la carte, la météo par leg et le séquestre conditionnel.

### Pourquoi un clone pur pèse

- Click&Boat a absorbé Nautal, Scansail et Océans Évasion ; SamBoat appartient à Dream Yacht Group ; Boatsetter et GetMyBoat ont annoncé leur fusion le 18 décembre 2025, marques encore distinctes.
- L’acquisition de propriétaires et le référencement local sont déjà chers sur un simple annuaire de bateaux.
- Le curseur juridique entre partage de frais et transport commercial est étroit, contrôlé, et doit séparer clairement deux modes produit.

---

## Marché consolidé des locations

Deux pôles structurent le marché mondial de la location en ligne, auxquels s’ajoute désormais une consolidation américaine.

### Click&Boat Group

Acquisitions publiques : Océans Évasion (juillet 2019), Scansail (mars 2020) et Nautal (juillet 2020), après Sailsharing et Captain’Flit. Le communiqué Nautal évoquait alors une flotte passant de 35 000 à 45 000 bateaux et cinq rachats en six ans. Fusions-absorptions ultérieures de Scansail et d’Océans Évasion dans Clickandboat SAS (annonces légales 2023). Investissement significatif de fonds conseillés par Permira, aux côtés de Boats Group, annoncé le 19 juillet 2021 (partenariat stratégique, pas une acquisition totale d’après le communiqué). Click&Boat est immatriculée à l’ORIAS sous le n° 15 005 093 en qualité de mandataire d’intermédiaire d’assurance (CGU, 15 octobre 2025).

### SamBoat / Dream Yacht Group

Rachat de SamBoat par Dream Yacht Charter annoncé en novembre 2018 (La Tribune, Challenges, eCAP Partner). L’éditeur du site est LACANI SAS (RCS Bordeaux 799 758 412), représentant légal indiqué « DYgroup », immatriculée à l’ORIAS sous le n° 16001576 en qualité de mandataire d’assurance. CGU mises à jour le 4 avril 2026. Les programmes Dream Yacht Charter (Performance, Guarantee) sont un métier de gestion de flotte, distinct de la place de marché SamBoat.

### Boatsetter + GetMyBoat

Fusion annoncée le 18 décembre 2025, siège combiné à Miami, CEO Michael Farb. Les deux marques et applications restent actives, sans changement immédiat pour les utilisateurs (communiqué GetMyBoat, mise à jour le 19 novembre 2026). Le communiqué revendique plus d’un demi-milliard de dollars de réservations sur 184 pays : chiffre d’entreprise, non auditable ici.

---

## Comparatif sourcé des plateformes

Quatre places de marché bateaux, plus les mécaniques Airbnb utiles au nautisme. Les pourcentages non publiés ou contradictoires entre pages officielles sont laissés explicites.

### Périmètre

| Plateforme | Périmètre public | Offre visible |
| --- | --- | --- |
| SamBoat | Mondial, particuliers et professionnels | Voiliers, catamarans, bateaux à moteur, avec ou sans skipper, journée ou croisière. Les pages d’aide revendiquent « + 50 000 bateaux » : chiffre marketing, non vérifié indépendamment. |
| Click&Boat | Mondial, particulier, professionnel et co-navigation en France | Même typologie, plus une offre de co-navigation encadrée dans les CGU. Le pied de page d’aide évoque « plus de 40 000 bateaux ». Instant Booking optionnel, revendiqué « jusqu’à +20 % de réservations » (centre d’aide, 15 avril 2026). |
| GetMyBoat | Mondial, essentiellement États-Unis + international | Location avec ou sans capitaine, add-ons, réservation instantanée configurable. Le communiqué de fusion cite 180 000+ bateaux dans 160+ pays et 2 millions de clients : chiffres d’entreprise. |
| Boatsetter | Fort ancrage États-Unis, également hors US | Journée bateau, capitaine, peer-to-peer et opérateurs commerciaux. Instant Book présent. Hors États-Unis, la politique d’annulation par défaut est « Strict », sauf mention contraire sur l’annonce. |
| Airbnb (référence) | Séjours, pas le nautisme | Carte d’abord, Instant Book conditionnable, double notation, prix total avant paiement. Utile comme référence de confiance, pas comme concurrent direct. |

### Économie

| Plateforme | Côté propriétaire | Côté locataire |
| --- | --- | --- |
| SamBoat | Commission de 20 % à la charge du propriétaire. 10 % sur les extras payés en ligne, y compris extras obligatoires, sauf skipper. Aide officielle (page « Operation and referencing of the advertisements »). | Les prix affichés sont TTC et « incluent l’assurance bateau et les frais de service », selon la même page. Aucun pourcentage public distinct de frais locataire n’a été trouvé sur les pages d’aide consultées. Paiement CB Visa/Mastercard ou virement ; Mangopay pour le séquestre. Versement au propriétaire sous 24 h après le premier jour de location. |
| Click&Boat | Commission « 26 % max. (sauf accords spécifiques) », fixe, calculée sur le prix de location hors assurances et options (centre d’aide, 11 février 2026 / 2 juin 2026). Déduite à la confirmation. | Frais de service locataire évoqués « entre 10 et 23 % du prix de la location » dans un article d’aide du 13 février 2024 : fourchette ancienne, à revérifier à la réservation. Paiement via Stripe ou Dalenys (CGU, 15 octobre 2025). Versement au particulier dans les 24 h après le début, sauf réclamation avant 14 h le jour de la remise. Virements SEPA initiés lun./jeu. hors saison, lun./mer./ven. du 1er mai au 30 septembre (aide, 30 juillet 2025). |
| GetMyBoat | 11,5 % sur transactions en USD, 14,5 % sur les autres devises (Owner Quick Tips, 16 novembre 2026). Direct Bookings via Charge : 1,5 % USD / 3 % autres devises. | Centre d’aide (10 novembre 2026) : 10 % en USD, 13 % sur les autres devises. Les Conditions d’utilisation (9 février 2026) disent « jusqu’à 13 % » plus un forfait de 20 $ US, plus 3 % de conversion le cas échéant. Écart officiel à trancher au checkout. Frais de service non remboursables en cas d’annulation, sauf circonstances exceptionnelles. |
| Boatsetter | Fee Policy officielle : le propriétaire perçoit entre 65 % et 88,5 % du prix affiché selon le bateau et l’assurance. Un article FAQ mis à jour le 16 février 2026 cite encore 90 % avec une assurance commerciale propre et 65 à 80 % avec une police peer-to-peer « GEICO » : texte plus ancien, incohérent avec la Fee Policy et avec le partenaire Buoy désormais décrit dans la Boatsetter Promise. Retenir la Fee Policy et vérifier le détail compte par compte. | Un service fee locataire est facturé, non remboursable, mais son taux n’est pas publié sur la Fee Policy. Frais de traitement des paiements annexes (carburant, caution, etc.) : 3,0 % + 0,15 $ par opération. |
| Airbnb | Depuis 2026, la plupart des hôtes paient un frais unique de 15,5 % (16 % au Brésil et au Mexique), déduit du prix et des frais optionnels. Resource Center Airbnb, 13 octobre 2026. Des exceptions restent possibles. | Le modèle « split fee » (frais hôte + frais voyageur) est décrit comme abandonné au profit d’un frais unique côté hôte, donc d’un prix voyageur plus lisible. Taxes incluses dans le total affiché avant paiement. |

### Confiance, caution et assurance

| Plateforme | Caution et assurance | Contrat et vérification |
| --- | --- | --- |
| SamBoat | SamBoat ne propose plus d’assurance propriétaire : le loueur doit s’assurer auprès d’un tiers (aide « Is insurance offered to cover my boat? »). Côté locataire, rachat de caution dès 30 €, garantie affichée 5 000 € ; assurance annulation dès 20 €, garantie affichée 20 000 € (page Assurance). | Mise en relation sécurisée, contrat de location, documents de propriété et d’assurance exigés pour référencer une annonce. Le détournement de locataires hors plateforme est un motif de déréférencement. |
| Click&Boat | Le propriétaire doit assurer l’activité de location ou de co-navigation. Offre d’assurance plaisance tous risques à la journée via partenaires (CGU : AXA et Allianz), recommandée si moins de 15 jours de location par an, à la charge du propriétaire et déduite du revenu. Annulation/assistance locataire via Assur-travel. Caution : empreinte à la réservation pour les particuliers ; l’aide suggère 1 000 à 3 000 € en moyenne, au moins égale à la franchise (22 avril 2022). | État des lieux d’entrée et de sortie + contrat signé obligatoires, surtout si assurance partenaire. Réclamation possible sous 2 h après le check-in. Dossier de sinistre ouvrible sous 24 h après le retour, avec photos et devis. Instant Booking confirme sans contrôle préalable du permis par la plateforme : vérification identité/permis le jour J. |
| GetMyBoat | GetMyBoat « does not offer insurance » (Owner Quick Tips). Les CGU précisent que la plateforme n’est pas assureur, courtier ni mandataire ; elle peut seulement renvoyer vers un tiers. | Pas de caution préalable systématique : un « security allowance » ne peut être débité qu’après une réclamation valable, typiquement dans les 48 h. GetMyBoat se définit comme une « venue », non partie au contrat de location. |
| Boatsetter | Toute annonce est présentée comme assurée, via l’assurance commerciale du propriétaire (preuves étatiques et USCG) ou via le partenaire peer-to-peer Buoy. Couverture commerciale Buoy « at no additional cost to the Owner » pour la Floride (SB 606). La FAQ de février 2026 cite encore GEICO : partenaire historique, à ne plus retenir comme état actuel sans vérification. Aucune mention publique vérifiée de Pantaenius ou BoatUS comme partenaire actuel de Boatsetter dans les pages consultées. | Caution minimale de 500 $ bloquée sur la carte, libérée 72 h après la fin si aucune réclamation. À défaut de pouvoir prendre la caution, la location peut être annulée. |
| Airbnb | Dans de nombreux marchés, la plupart des hôtes ne peuvent plus exiger de caution. Lorsqu’une caution reste autorisée, elle doit être divulguée avant réservation. | Instant Book peut être conditionné (identité vérifiée, historique sans incident, question préalable). Double notation hôte ↔ voyageur. Messagerie anti-contournement et versement après check-in. |

### Annulation et clause météo

| Plateforme | Politiques d’annulation | Clause météo |
| --- | --- | --- |
| SamBoat | Souples : remboursement jusqu’à la veille, hors frais SamBoat. Zen (défaut) : à 5 jours ou plus, le propriétaire garde 30 % ; à moins de 5 jours, 100 %. Modérées : 50 % au-delà de 2 semaines, 100 % en deçà. Strictes : aucun remboursement, sauf BMS sur toute la durée. Personnalisées : réservées aux professionnels. | Un BMS pendant toute la durée, ou une catastrophe naturelle majeure, permet d’annuler sans frais, quelles que soient les conditions du propriétaire. Couverture météo optionnelle : 3 % du prix, minimum 6 €, pour locations d’une journée jusqu’à 2 500 € ; remboursement intégral si BMS ou si le propriétaire confirme le mauvais temps. Service non remboursable une fois souscrit. |
| Click&Boat | Flexible : 100 % jusqu’à la veille, hors frais et commission. Modérée : 70 % jusqu’à 10 jours avant, 0 % ensuite. Stricte : 60 % jusqu’à 30 jours avant, 0 % ensuite. Sur mesure pour certains professionnels. L’annulation propriétaire sans motif valable entraîne le remboursement intégral du locataire et des pénalités. | Pour une demi-journée ou une journée seulement : BMS ou appréciation du propriétaire. Sans Garantie Météo, le locataire est remboursé du prix ; les frais de service et la commission reviennent en avoir. Le centre d’aide (6 août 2025) parle d’un avoir de 90 jours ; la page Politique d’annulation parle d’un an. Incohérence à lever. Avec Garantie Météo, remboursement intégral hors prix de la garantie. Le propriétaire n’est ni payé ni pénalisé. |
| GetMyBoat | Politique propre à chaque annonce. Défaut : remboursement intégral jusqu’à 5 jours avant le départ (aide, 10 septembre 2026). Les CGU décrivent aussi Flexible (100 % à plus de 24 h, 50 % dans les 24 h), Moderate et Strict. Les frais de service restent non remboursables. | Pas de clause météo institutionnelle du type BMS trouvée dans les pages d’aide consultées. Le risque météo relève surtout de la politique de l’annonce et d’un éventuel accord avec le propriétaire. |
| Boatsetter | Politiques standardisées choisies par le propriétaire (Flexible, Moderate, Strict). Les barèmes précis n’apparaissaient pas dans le corps de la page officielle Cancellation Policy consultée le 2 décembre 2026, qui détaille surtout les circonstances atténuantes : ne pas les reconstituer à partir de sites tiers. Annulation propriétaire : pas de versement ; frais de 20 % du prix bateau si ≤ 7 jours avant le départ. | Tempête nommée ou numérotée à moins de 150 miles. Urgences, alertes ou avis officiels, uniquement s’ils affectent le lieu et la durée et sont en vigueur dans les 8 heures précédant l’heure prévue. La pluie « ordinaire », y compris en Floride, n’est pas une circonstance valable. Le mauvais temps courant reste à la discrétion du propriétaire ou du capitaine. |
| Airbnb | Politiques Flexible, Moderate, Limited, Firm, etc., avec une fenêtre de remboursement intégral de 24 h si la réservation a été confirmée au moins 7 jours avant l’arrivée (séjours standards). | Pas d’équivalent BMS. Des circonstances atténuantes existent, mais le nautisme exige une clause météo spécifique, plus proche de SamBoat ou Click&Boat que d’Airbnb. |

### Acquisition et SEO

| Plateforme | Architecture d’URL publique | Réservation et classement |
| --- | --- | --- |
| SamBoat | `https://www.samboat.fr/location-bateau/{ville}` puis `/{type}/{id}`, par exemple `/location-bateau/menton/voilier/45505`. | Classement « recommandé » selon délai de réponse, avis, fraîcheur, taux de completion, certification. Tris prix, notes, remise. Demande de réservation ou flux confirmé selon l’annonce. |
| Click&Boat | Annonce : `/location-bateau/{ville}/{type}/{slug}`. Hub : `/location/type-voiliers/pays-france/departement-alpes-maritimes/ville-cannes`. Maillage pays / région / ville / type. | Instant Booking optionnel, meilleur référencement revendiqué. Taux d’annulation propriétaire dégrade la visibilité. Demande classique : le propriétaire a entre 1 et 72 h pour accepter, sinon expiration sans paiement. |
| GetMyBoat | Hub lieu : `/boat-rental/Miami--FL--United-States/`. Fiche : `/trips/{id}/`. | Instant Book configurable (dates, durées, capitaine, tarif). Sinon, acceptation manuelle de l’offre. |
| Boatsetter | `/boat-rentals/{ville}--{etat}--united-states`, plus des silos par type (`/yacht-rentals/`, `/pontoon-boat-rentals/`) et par État. | Instant Book disponible. Avis vérifiés après location. Promesse de confiance (« Boatsetter Promise ») utilisée comme levier d’acquisition. |
| Airbnb | Pages lieu, typologie, expérience, très dense en SEO local. | Split carte/liste, filtres temps réel, Instant Book, avis bidirectionnels. C’est le standard UX à importer, pas le maillage nautique à copier. |

---

## Mécaniques à importer

### Airbnb

À transposer dans le nautisme, en les adaptant au CV nautique, à la météo et à la caution.

- Recherche carte d’abord, écran partagé carte/liste, filtres temps réel par zone de navigation, type de bateau, avec/sans skipper, journée vs croisière, couchettes.
- Tarification transparente tout compris avant paiement, sur le modèle du frais unique Airbnb 15,5 % côté hôte (Resource Center, 13 octobre 2026), plutôt qu’un split fee peu lisible.
- Instant Book seulement si le CV nautique, le permis et l’identité sont déjà vérifiés : ne pas reproduire le trou Click&Boat où la vérification du permis a lieu le jour J.
- Check-in et check-out guidés par checklist photo, contrat signé, blocage de paiement si réclamation rapide après la remise.
- Messagerie anti-contournement (motif de déréférencement chez SamBoat ; interdiction de reconduire la location hors plateforme dans les CGU Click&Boat).
- Double notation propriétaire ↔ locataire/skipper/équipier, et séquestre versé à J+1 après check-in réussi, sauf litige.

### Uber

Uber n’est pas un modèle tarifaire unique à copier : son take rate n’est pas un pourcentage public mondial unique et varie selon les villes et les produits. En revanche, ses mécaniques opérationnelles se transposent bien à un voyage en mer, à condition de tenir compte d’échelles de temps en jours ou semaines, pas en minutes.

- Matching géolocalisé offre/demande : un capitaine publie un leg (port A → port B, dates, places), les équipiers ou passagers sont proposés selon zone, fenêtre météo, CV et places restantes. Ce n’est pas un hail immédiat style course urbaine.
- Onboarding et vérification : chez Uber US, contrôle d’identité, MVR, casier, resoumission annuelle et vérification faciale périodique (pages Safety / Algorithmic Transparency 2026). Équivalent nautique : identité, permis ou brevet, CV nautique, documents bateau, assurance, et renouvellement avant saison.
- Suivi d’étape en direct : position AIS ou, à défaut, points de route du simulateur NAVIGUIDE, heure de départ réelle, ETA d’escale, écart à la route prévue.
- Tarification dynamique : pertinente sur un flux commercial (charter cabine, pénurie de places sur un leg saisonnier). Incompatible avec un strict partage de frais, où le prix est plafonné par les coûts réels.
- Paiement sans friction : autorisation à la réservation, capture au départ du leg (logique BI Escales), versement au capitaine après confirmation de bonne fin.
- Sécurité : bouton d’urgence avec position, contacts d’urgence, support 24/7 sur les legs hauturiers, et double notation capitaine ↔ équipier, avec seuil minimal optionnel comme le Rider Rating Preference d’Uber (2025).

### BlaBlaCar

BlaBlaCar est le référentiel le plus important pour une circumnavigation : un long trajet découpé en sous-trajets, avec des places vendues ou partagées segment par segment.

- Villes étapes et « Sous-Trajets » : le conducteur publie un itinéraire avec arrêts intermédiaires ; chaque tronçon a son propre prix conseillé, ajustable dans une limite anti-abus (CGU BlaBlaCar applicables à compter du 15 juin 2026 ; calculateur officiel).
- Places restantes par segment : un passager A→C et un passager B→C ne consomment pas la même ressource sur tout le trajet. À transposer aux couchettes ou postes d’équipage par leg.
- Partage de frais, pas de bénéfice : article L. 3132-1 du code des transports. Le ministère de la Transition écologique (mise à jour 26 juin 2025) rappelle que seuls les frais de déplacement sont partageables (usure, entretien, carburant, assurance, péages, stationnement) et recommande des offres ≤ 0,20 €/km par passager, au regard d’un barème fiscal maximal de 0,60 €/km. Un dépassement expose à une requalification.
- Modèle économique plateforme : BlaBlaCar ne prend pas de commission sur le montant versé au conducteur (« si vous proposez 20 €, vous recevez 20 € »). Des frais de service, variables selon distance, lieu et prix, sont payés par le passager et affichés avant réservation. Aucun pourcentage unique n’est publié dans l’article d’aide consulté.
- Séquestre puis versement après la course : le passager paie à la réservation ; le conducteur est payé une heure après l’heure d’arrivée prévue si tout s’est bien passé (virement jusqu’à 3 jours ouvrés, PayPal sous un jour ouvré). C’est le schéma à calquer, leg par leg, avec BI Escales.
- Caisse de bord nautique : sur une transat, les frais réels (carburant, droits de port, formalités, avitaillement, communications) doivent être tracés, partagés y compris la quote-part du chef de bord, et plafonnés. Sans ce ledger, le « cobaturage » bascule vite dans le lucratif.

---

## Bourses aux équipiers

Ces acteurs prouvent la demande de matching capitaine ↔ équipier, et surtout ce qui leur manque pour porter une circumnavigation.

| Acteur | Modèle public | Limites constatées |
| --- | --- | --- |
| VogAvecMoi | Adhésion forfaitaire, pas de commission sur les embarquements. Tarifs publics au 2 décembre 2026 : observateur gratuit ; Club Liberté 14,99 €/mois (minimum 2 mois) ; 6 mois 49 € ; 12 mois 79 €. Le blog officiel oppose ce choix à la commission BlaBlaCar, notamment parce que beaucoup de propriétaires (le blog avance 50 %) ne demandent aucune participation. | Mise en relation communautaire. Pas de séquestre de caisse de bord, pas de routage/météo d’itinéraire, pas de formalités de port d’entrée ni de capture de paiement par escale. La co-navigation y est explicitement non lucrative. |
| Cobaturage | Plateforme historique lancée en 2014 (cobaturage.fr), gratuite, paiement de la participation souvent remis en main propre au départ (Voile & Moteur, 2015). Des articles de 2021 décrivaient encore une marketplace et un projet de paiement en ligne. | Au 2 décembre 2026, cobaturage.fr n’apparaît plus comme cette marketplace, et cobaturage.com fonctionne surtout comme un site éditorial sur la navigation collaborative, renvoyant notamment vers VogAvecMoi. Ne pas la traiter comme un concurrent transactionnel actuel. |
| ShareMySea (contexte FR) | Petites annonces nautisme encore actives. Offre gratuite (annonces 30 jours, 1 photo, simulateur de frais de co-navigation). Premium 19,90 € TTC/an, Premium+ 39,90 € TTC/an, essai 7 jours (page /nos-offres). La FAQ indique l’absence de commission sur la co-navigation. | Reste un annuaire et un simulateur, pas un séquestre par leg ni un moteur d’itinéraire circumnavigation. |
| FindACrew | Réseau mondial (lancé le 1er décembre 2004, Nautycal Pty Ltd, Australie). Inscription, recherche et profils gratuits, « no commissions ». Au moins une des deux parties doit être Premium pour échanger coordonnées et messages personnels. Tarifs publics (page Pricing, devises AUD) : Premium 30 jours 75 $ AUD, 90 jours 150 $ AUD, 180 jours 270 $ AUD ; vérification photo d’identité optionnelle (PIV) 25 $ AUD. | Outil de mise en contact, pas agence de crew, pas partie aux contrats, pas de paiement séquestre, pas de routage ni de formalités. La vérification d’identité est optionnelle, pas un socle de confiance transactionnelle. |
| CrewBay | Freemium. Compte gratuit : profil, annonce, messages. Premium optionnel (visibilité, messages illimités, photos, détails de contact). Les pages officielles consultées ne publient pas de tarif Premium. Les CGU indiquent un renouvellement automatique et l’absence de remboursement au prorata. | Clause explicite : « Crewbay does not screen crew or boat members » et ne garantit ni l’aptitude, ni l’état du navire. Service d’introduction seulement, sans séquestre ni suivi de voyage. |

Le vide de marché n’est donc pas « trouver un équipier », déjà couvert par des clubs et des boards. C’est d’enchaîner, pour un même voyage, le matching, la caisse de bord ou le tarif cabine, le séquestre, la météo, les formalités d’entrée et la preuve de bonne fin à chaque escale.

---

## Cadre juridique critique

> **Deux modes produit, jamais mélangés dans la même fiche.** En France, la co-navigation n’est légale que comme partage strict de frais, non rémunéré. Dès qu’il y a bénéfice, skipper payant ou « location avec skipper » par un particulier, on bascule dans le transport ou la location commerciale, avec titres du navire, brevet professionnel, assurance passagers, et sanctions pénales possibles.

Le flyer officiel du secrétariat d’État chargé de la Mer (« La co-navigation », DICOM/MER, juillet 2024) est la référence à suivre, pas le libellé parfois plus large de certaines CGU de places de marché. La participation ne doit pas dépasser les coûts générés par la sortie (carburant, amarrage, pique-nique, boissons, etc.) divisés par le nombre de personnes à bord, y compris le chef de bord. « En faire un commerce est un délit. » Sont interdits l’embarquement payant de passagers et la location de navire avec skipper par des particuliers, sauf navire titré pour un usage commercial et chef de bord titulaire d’un brevet de la marine marchande.

Les services de l’État en Ille-et-Vilaine (communiqué mis à jour le 23 mai 2025) confirment des contrôles d’annonces en ligne de location avec skipper, des poursuites pour travail dissimulé et exercice irrégulier du commandement, et précisent qu’un marin commercial doit au minimum détenir le brevet de capitaine 200 ou le BACPN. Peines encourues citées : jusqu’à 3 ans d’emprisonnement, 45 000 € d’amende, et confiscation possible du bateau. Hors pavillon français, un équivalent fréquent est un certificat commercial de type Yachtmaster Commercial, à vérifier selon le pavillon et la zone, sans l’assimiler automatiquement au droit français.

| Mode | Ce qui est permis | Ce que le produit doit imposer |
| --- | --- | --- |
| A — Co-navigation / caisse de bord | Voyage que le chef de bord ferait de toute façon, participation limitée aux frais réels de la sortie ou du leg, quote-part du chef de bord incluse, zéro bénéfice. | Ledger de frais avec justificatifs, plafond automatique, interdiction d’une commission sur un « loyer ». Un frais de service plateforme de type BlaBlaCar (côté équipier, affiché, plafonné) est plus cohérent qu’une commission capitaine. Pas de tarification dynamique. |
| B — Commercial / charter cabine ou location | Prestation lucrative, location coque nue, cabine payante ou skipper rémunéré. | Navire à utilisation commerciale (NUC) ou équivalent pavillon, skipper professionnel (capitaine 200 / BACPN ou titre étranger reconnu), assurance RC passagers, contrat commercial, commission plateforme possible, caution et états des lieux. |

Autres contraintes incontournables pour la société éditrice :

- se définir comme intermédiaire de mise en relation, pas comme loueur ni transporteur ;
- ne pas détenir de fonds sans agrément de prestataire de services de paiement (DSP2) et passer par un PSP agréé (Stripe Connect, ou équivalent type Mangopay utilisé par SamBoat) ;
- s’immatriculer à l’ORIAS seulement si l’on intermédie de l’assurance ;
- déclarer les vendeurs au titre de DPI-DAC7, qui couvre explicitement la location de moyen de transport (articles 1649 ter A à 1649 ter E du CGI, opérations à compter du 1er janvier 2023, [impots.gouv.fr — DPI-DAC7](https://www.impots.gouv.fr/transfert-dinformations-en-application-des-dispositifs-dpi-dac7-plateformes-deconomie-collaborative)).

---

## Architecture et modèle de données

Stack recommandée, alignée sur les habitudes de Clément tout en servant le géospatial et le séquestre : FastAPI, PostgreSQL/PostGIS (plutôt que MongoDB ou SQLite pour les legs, les disponibilités et les requêtes de zone), React/Leaflet, Stripe Connect, stockage objets (S3 ou R2) pour contrats, permis, photos d’état des lieux et justificatifs de caisse de bord. Blue Intelligence alimente ports, AMP et ZEE ; NAVIGUIDE calcule la route et la fenêtre météo de chaque leg ; BI Escales porte l’autorisation et la capture.

```text
Users
  rôles: skipper, owner, crew, guest, pro_charter
  identity_status, payout_account (Stripe Connect)

NauticalCV
  licenses[] (permis côtier, fluvial, capitaine 200, BACPN, Yachtmaster…)
  sea_miles_declared, references, insurance_docs
  verification: pending | verified | rejected | expired

Boats
  kind, home_port_id, commercial_flag (NUC ou équivalent)
  compliance_docs[], insurance_policy, deposit_amount

Voyages
  skipper_id, boat_id, mode: cost_share | commercial
  title, season, planned_route (lien NAVIGUIDE)

Legs
  voyage_id, origin_port_id, dest_port_id
  departure_at, arrival_eta, berths_total, berths_left
  weather_window, entry_formalities, eez_alerts[]
  price_or_cost_share_cap, cancellation_policy

Availability & SeasonalPricing   // location coque nue, mode B
Skippers                         // skippers pro rattachés, titres à jour
Bookings
  leg_id ou boat_id, mode, status
  weather_clause (BMS, named_storm, gov_warning, discretionary)

Payments / Escrow / Deposits
  authorization_id, capture_at (leg_departure | arrival | checkin)
  deposit_hold, payout_at (J+1 post check-in, sauf litige)

CostShareLedger                  // mode A uniquement
  items[] (fuel, berth, provisioning, formalities)
  receipts[], skipper_share, crew_shares[], cap_respected

CheckInOutReports, Reviews, Messages
VesselPositions                  // AIS optionnel, sinon points simulateur
EmergencyEvents
Ports / Marinas                  // 31 780 ports Blue Intelligence
```

Flux de paiement recommandé, proche de Click&Boat, SamBoat et BlaBlaCar, mais découpé par leg.

```mermaid
flowchart TD
  book["Réservation<br/>Débit ou autorisation du prix du leg"] --> escrow["Séquestre PSP<br/>Stripe Connect, fonds non détenus en propre"]
  escrow -->|empreinte séparée| hold["Caution<br/>Empreinte proche du check-in"]
  escrow --> depart["Départ du leg<br/>Capture BI Escales"]
  depart -->|check-in OK| payout["Versement J+1<br/>Sauf litige avant cut-off"]
```

Limite bancaire critique : une empreinte carte en ligne expire généralement en 7 jours (documentation Stripe : 7 jours pour une transaction initiée par le client sur Visa, Mastercard, Amex, Discover ; 5 jours environ pour une Visa MIT). On ne peut donc pas bloquer une caution plusieurs semaines avant une croisière. Pratique recommandée : autoriser le prix du voyage à la réservation (ou acompte + solde à J-30 comme chez Click&Boat au-delà de 500 € et 45 jours), et ne lancer l’empreinte de caution que dans les jours précédant le check-in, éventuellement via une autorisation étendue si le MCC le permet. Ne pas supposer qu’une location de bateau bénéficie automatiquement de la fenêtre 30 jours réservée à certains MCC (hébergement).

---

## Feuille de route MVP

Périmètre livrable en 4 à 6 semaines avec des agents cloud Cursor, sur un dépôt unique, à condition de choisir un mode juridique et un bassin pilote avant d’écrire la première ligne.

### Phase 1 — 4 à 6 semaines, un ou deux bassins pilotes

Socle comptes, CV nautique (dépôt + revue manuelle), fiches bateau, voyage multi-escales, legs avec places/couchettes restantes, recherche carte Leaflet branchée sur les ports Blue Intelligence, messagerie, contrat PDF, check-in/out photo, clause météo type BMS / avis officiel, séquestre Stripe Connect et capture au départ du leg. Mode A : ledger de caisse de bord plafonné. Mode B, seulement si un loueur ou skipper pro pilote est déjà identifié. Pas d’assurance portée en propre : exiger une police du propriétaire et préparer un partenariat courtier. Routes typiques : Méditerranée (escales courtes) et/ou un couloir atlantique saisonnier (ex. Canaries – Cap-Vert – Antilles), sans viser le monde entier.

### Phase 2 — Confiance et réseau

Instant Book conditionné au CV vérifié, double notation, formalités de port d’entrée et alertes ZEE/AMP par leg, fenêtre météo NAVIGUIDE, suivi d’étape (points simulateur, AIS optionnel), bouton d’urgence avec position, pages SEO port/leg, déclaration DPI-DAC7, partenariat d’assurance et rachat de caution.

### Phase 3 — Échelle

Plus de bassins et de saisons, skippers professionnels vérifiés au titre, tarif cabine commercial, éventuelle tarification dynamique uniquement en mode B, automatisation poussée des formalités, application mobile, et outils propriétaires (calendrier, pricing saisonnier).

### Hors périmètre volontaire de la Phase 1

- Porter le risque d’assurance en propre, ou vendre une police sans statut ORIAS.
- La co-navigation « lucrative déguisée », le surge pricing en mode partage de frais, et le hail temps réel type course Uber.
- Couvrir tous les océans, scrap d’offres concurrentes, ou reprise d’inventaires tiers.
- Détenir les fonds des utilisateurs hors PSP agréé.

---

## Décisions à trancher

Statut au 2 décembre 2026 (heure de Toronto, UTC-5) : aucune de ces décisions n’est encore tranchée par Clément.

- [ ] Produit prioritaire de la Phase 1 : legs d’équipage (caisse de bord), charter cabine commercial, location coque nue, ou un hybride volontairement réduit à un bassin.
- [ ] Bassins ou routes pilotes (ex. Côte d’Azur / Baléares, et/ou un couloir atlantique saisonnier).
- [ ] Modèle économique : frais unique type Airbnb côté offreur, split fee, frais passager sans commission capitaine type BlaBlaCar, ou adhésion type VogAvecMoi.
- [ ] Ouvrir ou non la co-navigation (mode A) dès le MVP, ou commencer uniquement par le flux commercial (mode B), juridiquement plus net.
- [ ] Assurance : exigence d’une police propriétaire uniquement, ou partenariat courtier dès la Phase 1 (sans porter le risque).
- [ ] Confirmation de la stack PostgreSQL/PostGIS + Stripe Connect, et du véhicule juridique (intermédiaire, PSP, éventuelle immatriculation ORIAS).

Les quatre arbitrages à trancher en priorité avant d’ouvrir le développement de la Phase 1 sont les quatre premiers de cette liste (produit, bassins, modèle de frais, ouverture de la co-navigation).

---

## Sources principales

Sélection des pages officielles utilisées. D’autres aides et communiqués sont cités dans le corps du texte. Consultation le 2 décembre 2026 (heure de Toronto, UTC-5).

1. [SamBoat — fonctionnement, commission 20 %, Mangopay, versement J+1](https://www.samboat.com/help/operation-and-referencing-of-the-advertisements-133)
2. [SamBoat — conditions d’annulation et clause BMS](https://www.samboat.fr/aide/quelles-sont-les-conditions-dannulation-dune-location-41)
3. [Click&Boat — commission propriétaire, max. 26 %](https://help.clickandboat.com/hc/fr/articles/4416564482578-Calculer-les-tarifs-des-r%C3%A9servations-sur-mon-annonce) (2 juin 2026)
4. [Click&Boat — CGU (assurance AXA/Allianz, Stripe/Dalenys, caution, paiement)](https://www.clickandboat.com/en/terms-and-conditions) (15 octobre 2025)
5. [GetMyBoat — frais propriétaire 11,5 % / 14,5 %](https://getmyboat.zendesk.com/hc/en-us/articles/14264870432027-Owner-Quick-Tips) (16 novembre 2026)
6. [Boatsetter — Fee Policy (65–88,5 %, caution 500 $, service fee non publié)](https://www.boatsetter.com/legal/fee_policy)
7. [Boatsetter × GetMyBoat — communiqué de fusion](https://www.getmyboat.com/journal/company-news/boatsetter-getmyboat-merge/) (19 novembre 2026)
8. [Airbnb — frais unique hôte 15,5 %](https://www.airbnb.com/resources/hosting-homes/a/how-much-does-airbnb-charge-hosts-288) (13 octobre 2026)
9. [BlaBlaCar — frais de service passager, pas de commission conducteur](https://support.blablacar.com/fr-fr/contents/Frais-de-service-OFAtqpgO)
10. [Ministère de la Mer — flyer officiel co-navigation](https://www.mer.gouv.fr/sites/default/files/2023-07/Flyer%20co-navigation_web.pdf) (juillet 2024)
11. [Préfecture d’Ille-et-Vilaine — contrôles skippers, capitaine 200 / BACPN](https://www.ille-et-vilaine.gouv.fr/Actualites/Espace-presse/2025/Travail-illegal-Controles-des-annonces-en-ligne-de-location-de-navire-avec-skipper) (23 mai 2025)
12. [impots.gouv.fr — DPI-DAC7, location de moyen de transport](https://www.impots.gouv.fr/transfert-dinformations-en-application-des-dispositifs-dpi-dac7-plateformes-deconomie-collaborative)
13. [Stripe — durée des empreintes carte (fenêtre 7 jours)](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method)
14. [VogAvecMoi — tarifs d’adhésion](https://www.vogavecmoi.com/fr/club/shop/plans)
15. [FindACrew — tarifs Premium (AUD)](https://www.findacrew.com/pricing)
16. [ShareMySea — formules 19,90 € et 39,90 € TTC/an](https://sharemysea.fr/nos-offres)
