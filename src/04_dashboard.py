"""Dashboard final : score de mobilité + déserts prioritaires + arrêts + Vélib'."""

from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
import requests
from folium.plugins import FastMarkerCluster

ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "output"
DOCS_DIR = ROOT / "docs"
OUTPUT_DIR.mkdir(exist_ok=True)
DOCS_DIR.mkdir(exist_ok=True)

REPO_URL = "https://github.com/waneib22/accessibility-atlas-idf"

VELIB_INFO = (
    "https://velib-metropole-opendata.smovengo.cloud/opendata/"
    "Velib_Metropole/station_information.json"
)
VELIB_STATUS = (
    "https://velib-metropole-opendata.smovengo.cloud/opendata/"
    "Velib_Metropole/station_status.json"
)

MODE_COLORS = {
    "métro": "#E53935",
    "RER/Train": "#1E88E5",
    "tram": "#43A047",
    "bus": "#FB8C00",
}


commune = gpd.read_file(PROCESSED_DIR / "commune_mobility_score.gpkg").to_crs("EPSG:4326")
stops = gpd.read_file(PROCESSED_DIR / "transit_stops.gpkg").to_crs("EPSG:4326")

try:
    info = requests.get(VELIB_INFO, timeout=30).json()["data"]["stations"]
    status = requests.get(VELIB_STATUS, timeout=30).json()["data"]["stations"]
    velib_df = (
        pd.DataFrame(info)[["station_id", "name", "lat", "lon"]]
        .merge(
            pd.DataFrame(status)[
                ["station_id", "num_bikes_available", "num_docks_available"]
            ],
            on="station_id",
        )
    )
except Exception as e:
    print(f"Vélib' indisponible : {e}")
    velib_df = None


m = folium.Map(
    location=[48.86, 2.35], zoom_start=10,
    tiles="cartodbpositron", control_scale=True,
)

folium.Choropleth(
    geo_data=commune,
    data=commune,
    columns=["code", "mobility_score"],
    key_on="feature.properties.code",
    fill_color="RdYlGn",
    fill_opacity=0.75,
    line_opacity=0.3,
    legend_name="Score de mobilité (0–100)",
    nan_fill_color="lightgray",
    name="Score de mobilité",
).add_to(m)

folium.GeoJson(
    commune,
    name="Détails commune (survol)",
    style_function=lambda _: {"color": "transparent", "fillOpacity": 0},
    tooltip=folium.GeoJsonTooltip(
        fields=["nom", "mobility_score", "population", "mean_distance_m",
                "total_daily_passages", "n_modes"],
        aliases=["Commune", "Score /100", "Population", "Distance moy. (m)",
                 "Passages/jour", "Modes"],
        localize=True,
    ),
).add_to(m)

priority = commune[commune["priority_desert"]]
if len(priority) > 0:
    folium.GeoJson(
        priority,
        name=f"🚨 Déserts prioritaires ({len(priority)})",
        style_function=lambda _: {
            "color": "#B71C1C", "weight": 2.5,
            "fillColor": "#B71C1C", "fillOpacity": 0.30,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["nom", "population", "mobility_score"],
            aliases=["Commune", "Population", "Score"],
        ),
    ).add_to(m)

# Métro / RER / tram : rendu individuel (~900 arrêts au total, négligeable).
# Bus : cluster côté client (34k arrêts) pour garder le HTML léger.
for mode, color in MODE_COLORS.items():
    subset = stops[stops["mode"] == mode]
    fg = folium.FeatureGroup(name=f"🚉 {mode} ({len(subset):,})", show=False)
    if mode == "bus":
        FastMarkerCluster(
            data=list(zip(subset.geometry.y, subset.geometry.x))
        ).add_to(fg)
    else:
        for _, row in subset.iterrows():
            folium.CircleMarker(
                location=[row.geometry.y, row.geometry.x],
                radius=3.5,
                color=color, fill=True, fill_opacity=0.7, weight=0,
                popup=row["stop_name"],
            ).add_to(fg)
    fg.add_to(m)

if velib_df is not None:
    fg = folium.FeatureGroup(
        name=f"🚲 Vélib' temps réel ({len(velib_df):,})", show=False
    )
    for _, row in velib_df.iterrows():
        color = "#1565C0" if row["num_bikes_available"] > 0 else "#9E9E9E"
        folium.CircleMarker(
            location=[row.lat, row.lon],
            radius=3, color=color, fill=True, fill_opacity=0.8, weight=0,
            popup=(
                f"<b>{row['name']}</b><br>"
                f"🚲 {row['num_bikes_available']} vélos · "
                f"🅿️ {row['num_docks_available']} bornes"
            ),
        ).add_to(fg)
    fg.add_to(m)

folium.LayerControl(collapsed=False).add_to(m)

title_html = f"""
<div style="position: fixed; top: 10px; left: 50%; transform: translateX(-50%);
            z-index: 9999; background: white; padding: 10px 18px; border-radius: 6px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.15);
            font-family: -apple-system, system-ui, sans-serif; font-size: 14px;
            max-width: 92%;">
  <strong style="font-size: 15px;">Atlas d'accessibilité — Île-de-France</strong>
  &nbsp;·&nbsp; Score composite de mobilité par commune
  &nbsp;·&nbsp; <a href="{REPO_URL}" target="_blank"
    style="color: #1565C0; text-decoration: none;">code source ↗</a>
</div>
"""
footer_html = """
<div style="position: fixed; bottom: 8px; left: 12px; z-index: 9999;
            background: rgba(255,255,255,0.92); padding: 5px 10px;
            border-radius: 4px; font-family: -apple-system, system-ui, sans-serif;
            font-size: 11px; color: #555; max-width: 70%;">
  Sources&nbsp;: GTFS Île-de-France Mobilités · INSEE (geo.api.gouv.fr) ·
  Vélib' OpenData (Smovengo) · <em>france-geojson</em>
</div>
"""
m.get_root().html.add_child(folium.Element(title_html))
m.get_root().html.add_child(folium.Element(footer_html))

output = OUTPUT_DIR / "dashboard.html"
m.save(output)
(DOCS_DIR / "index.html").write_text(output.read_text())
print(f"{output} | {output.stat().st_size / 1_048_576:.1f} MB")
