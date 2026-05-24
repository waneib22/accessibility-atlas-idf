"""Score composite de mobilité par commune + identification des déserts prioritaires."""

from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUT_DIR = ROOT / "output"
GTFS_DIR = DATA_DIR / "gtfs"

W_DISTANCE, W_FREQUENCY, W_MODES = 0.40, 0.40, 0.20
POP_THRESHOLD = 3_000
SCORE_QUANTILE = 0.50


def minmax(s: pd.Series) -> pd.Series:
    return (s - s.min()) / (s.max() - s.min())


commune = gpd.read_file(PROCESSED_DIR / "commune_accessibility.gpkg")
stops = gpd.read_file(PROCESSED_DIR / "transit_stops.gpkg")

# Population INSEE via geo.api.gouv.fr.
# Paris doit être récupéré via le sous-endpoint arrondissements municipaux
# (france-geojson découpe Paris en 75101-75120, là où l'API par défaut
# n'expose que la commune unique 75056).
BASE_URL = (
    "https://geo.api.gouv.fr/communes"
    "?codeRegion=11&fields=nom,code,population&format=json"
)
communes_pop = pd.DataFrame(requests.get(BASE_URL, timeout=60).json())
arrond_pop = pd.DataFrame(
    requests.get(BASE_URL + "&type=arrondissement-municipal", timeout=60).json()
)
pop_df = pd.concat([communes_pop, arrond_pop], ignore_index=True)
commune = commune.merge(pop_df[["code", "population"]], on="code", how="left")

# Fréquence par arrêt : services actifs un mercredi médian de la période GTFS
calendar = pd.read_csv(GTFS_DIR / "calendar.txt")
calendar["start_date"] = pd.to_datetime(calendar["start_date"], format="%Y%m%d")
calendar["end_date"] = pd.to_datetime(calendar["end_date"], format="%Y%m%d")

midpoint = calendar["start_date"].min() + (
    calendar["end_date"].max() - calendar["start_date"].min()
) / 2
target_date = midpoint + pd.Timedelta(days=(2 - midpoint.weekday()) % 7)

active_services = calendar.loc[
    (calendar["start_date"] <= target_date)
    & (calendar["end_date"] >= target_date)
    & (calendar["wednesday"] == 1),
    "service_id",
].tolist()

trips = pd.read_csv(GTFS_DIR / "trips.txt", usecols=["trip_id", "service_id"])
active_trip_ids = set(trips[trips["service_id"].isin(active_services)]["trip_id"])

stop_times = pd.read_csv(GTFS_DIR / "stop_times.txt", usecols=["trip_id", "stop_id"])
daily_passages = (
    stop_times[stop_times["trip_id"].isin(active_trip_ids)]
    .groupby("stop_id")
    .size()
    .rename("daily_passages")
)

# Agrégation arrêts → communes
stops_freq = stops.merge(
    daily_passages, left_on="stop_id", right_index=True, how="left"
)
stops_freq["daily_passages"] = stops_freq["daily_passages"].fillna(0)

stops_with_commune = gpd.sjoin(
    stops_freq.to_crs(commune.crs),
    commune[["code", "geometry"]],
    predicate="within",
).drop(columns="index_right")

per_commune = (
    stops_with_commune.groupby("code")
    .agg(
        total_daily_passages=("daily_passages", "sum"),
        mean_daily_passages=("daily_passages", "mean"),
        n_stops=("stop_id", "nunique"),
        n_modes=("mode", "nunique"),
    )
    .reset_index()
)
commune = commune.merge(per_commune, on="code", how="left").fillna(
    {"total_daily_passages": 0, "mean_daily_passages": 0, "n_stops": 0, "n_modes": 0}
)

# Score composite. log1p sur la fréquence pour amortir les gros hubs (Châtelet ~10k/jour).
commune["norm_distance"] = 1 - minmax(commune["mean_distance_m"])
commune["norm_frequency"] = minmax(np.log1p(commune["total_daily_passages"]))
commune["norm_modes"] = minmax(commune["n_modes"])
commune["mobility_score"] = (
    W_DISTANCE * commune["norm_distance"]
    + W_FREQUENCY * commune["norm_frequency"]
    + W_MODES * commune["norm_modes"]
) * 100

score_threshold = commune["mobility_score"].quantile(SCORE_QUANTILE)
commune["priority_desert"] = (
    (commune["population"] >= POP_THRESHOLD)
    & (commune["mobility_score"] <= score_threshold)
)

n_priority = int(commune["priority_desert"].sum())
print(f"{n_priority} déserts prioritaires (pop ≥ {POP_THRESHOLD:,}, "
      f"score ≤ {score_threshold:.1f})")

commune.to_file(PROCESSED_DIR / "commune_mobility_score.gpkg", driver="GPKG")

# Carte
commune_viz = commune.to_crs("EPSG:4326")
m = folium.Map(location=[48.86, 2.35], zoom_start=10, tiles="cartodbpositron")

folium.Choropleth(
    geo_data=commune_viz,
    data=commune_viz,
    columns=["code", "mobility_score"],
    key_on="feature.properties.code",
    fill_color="RdYlGn",
    fill_opacity=0.75,
    line_opacity=0.3,
    legend_name="Score de mobilité (0–100)",
    nan_fill_color="lightgray",
    name="Mobility score",
).add_to(m)

folium.GeoJson(
    commune_viz,
    name="Commune (hover)",
    style_function=lambda _: {"color": "transparent", "fillOpacity": 0},
    tooltip=folium.GeoJsonTooltip(
        fields=["nom", "mobility_score", "population", "mean_distance_m",
                "total_daily_passages", "n_modes"],
        aliases=["Commune", "Score", "Population", "Distance moy. (m)",
                 "Passages/jour", "Modes"],
        localize=True,
    ),
).add_to(m)

priority = commune_viz[commune_viz["priority_desert"]]
if len(priority) > 0:
    folium.GeoJson(
        priority,
        name=f"🚨 Déserts prioritaires ({len(priority)})",
        style_function=lambda _: {
            "color": "#B71C1C", "weight": 2,
            "fillColor": "#B71C1C", "fillOpacity": 0.25,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["nom", "population", "mobility_score"],
            aliases=["Commune", "Population", "Score"],
        ),
    ).add_to(m)

folium.LayerControl(collapsed=False).add_to(m)
m.save(OUTPUT_DIR / "mobility_score_map.html")
