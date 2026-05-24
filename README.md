# Accessibility Atlas — Île-de-France

> Cartographie des inégalités d'accès aux transports en commun à partir de données ouvertes françaises.

🗺️ **[Voir la carte interactive →](https://waneib22.github.io/accessibility-atlas-idf/)**

---

## Contexte

L'Île-de-France compte **1 297 communes** desservies par 75 opérateurs de transport. Derrière cette densité apparente se cachent des **déserts de mobilité** : des zones où le transport en commun est inaccessible à pied, et où la voiture reste indispensable au quotidien.

Ce projet quantifie ces inégalités via un **score composite de mobilité par commune**, croisé avec la population INSEE pour identifier les communes "déserts prioritaires" — population significative mais service insuffisant. Ce sont précisément ces zones qui constituent les enjeux d'arbitrage des politiques publiques de transport.

## Résultats clés

- **17 communes** identifiées comme déserts prioritaires (≥ 3 000 habitants ET score sous la médiane régionale)
- Forte concentration en **Seine-et-Marne (77)**, **Essonne (91)** et **Val-d'Oise (95)** — les territoires sans desserte ferroviaire directe
- Cas les plus significatifs : **L'Isle-Adam** (12 500 hab.), **Fontenay-Trésigny** (6 000), **Ollainville** (5 500)
- **Aucune** commune désert prioritaire dans les Yvelines (78), bien couvertes par les Transiliens N et U

## Pipeline

```
src/
├── 01_transit_network.py    # Ingestion GTFS + cartographie des arrêts par mode
├── 02_accessibility_grid.py # Grille 500 m, nearest-stop via KDTree, agrégation commune
├── 03_mobility_score.py     # Score composite + identification des déserts prioritaires
└── 04_dashboard.py          # Dashboard interactif unifié (servi par GitHub Pages)
```

### Score composite

```
mobility_score = 0.40 × (1 − distance_au_transport_normalisée)
               + 0.40 × log(passages_journaliers_normalisés)
               + 0.20 × diversité_modale_normalisée
```

Normalisation min-max sur [0, 1] puis ramené sur [0, 100]. La transformation `log` sur la fréquence amortit l'effet écrasant des grands hubs (Châtelet ≈ 10 000 passages/jour).

## Stack technique

**Python** · **GeoPandas** (manipulation géospatiale) · **Shapely** (géométrie) · **SciPy cKDTree** (recherche du plus proche voisin) · **Folium** (cartographie web interactive) · **GBFS** (Vélib' temps réel)

100 % open-source, aucun logiciel propriétaire (ArcGIS, QGIS).

## Sources de données

| Donnée | Source | Format |
|---|---|---|
| Horaires et arrêts de transport | Île-de-France Mobilités via [transport.data.gouv.fr](https://transport.data.gouv.fr) | GTFS |
| Population par commune | INSEE via [geo.api.gouv.fr](https://geo.api.gouv.fr) | JSON |
| Contours communaux | [`france-geojson`](https://france-geojson.gregoiredavid.fr) | GeoJSON |
| Vélos en libre-service | [Vélib' Métropole](https://www.velib-metropole.fr) (Smovengo) | GBFS |

## Reproduire l'analyse

```bash
git clone https://github.com/waneib22/accessibility-atlas-idf.git
cd accessibility-atlas-idf

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python src/01_transit_network.py     # ~5 min (téléchargement GTFS ~100 MB)
python src/02_accessibility_grid.py  # ~30 sec
python src/03_mobility_score.py      # ~10 sec
python src/04_dashboard.py           # ~10 sec

open output/dashboard.html
```

## Structure du projet

```
src/        scripts du pipeline (numérotés dans l'ordre d'exécution)
data/       données brutes + GeoPackages intermédiaires (gitignored)
output/     cartes HTML générées localement (gitignored)
docs/       dashboard servi par GitHub Pages
```

## Auteur

**Ibrahima Wane** — [github.com/waneib22](https://github.com/waneib22)
