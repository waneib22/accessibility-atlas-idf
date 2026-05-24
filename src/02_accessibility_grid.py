"""Grille d'accessibilité 500 m + agrégation par commune (KDTree)."""

from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "output"

# Lambert-93 : projection métrique officielle France métropolitaine.
# Indispensable pour que les distances soient en mètres (vs degrés en WGS84).
METRIC_CRS = "EPSG:2154"
GRID_SPACING_M = 500
THRESHOLD_WELL_SERVED_M = 400   # ~5 min de marche
THRESHOLD_DESERT_M = 800        # ~10 min de marche


communes = gpd.read_file(PROCESSED_DIR / "communes.gpkg").to_crs(METRIC_CRS)
stops = gpd.read_file(PROCESSED_DIR / "transit_stops.gpkg").to_crs(METRIC_CRS)

# Grille régulière sur la bbox, clippée à l'union des communes
boundary = communes.geometry.union_all()
minx, miny, maxx, maxy = communes.total_bounds
xs = np.arange(minx, maxx + GRID_SPACING_M, GRID_SPACING_M)
ys = np.arange(miny, maxy + GRID_SPACING_M, GRID_SPACING_M)
xx, yy = np.meshgrid(xs, ys)
grid = gpd.GeoDataFrame(
    geometry=gpd.points_from_xy(xx.ravel(), yy.ravel()),
    crs=METRIC_CRS,
)
grid = grid[grid.geometry.within(boundary)].reset_index(drop=True)
print(f"{len(grid):,} cellules grille")

# KDTree : nearest stop pour chaque cellule
stop_coords = np.column_stack([stops.geometry.x.values, stops.geometry.y.values])
grid_coords = np.column_stack([grid.geometry.x.values, grid.geometry.y.values])
distances, _ = cKDTree(stop_coords).query(grid_coords, k=1)
grid["nearest_stop_m"] = distances

grid["access_class"] = pd.cut(
    grid["nearest_stop_m"],
    bins=[-0.1, THRESHOLD_WELL_SERVED_M, THRESHOLD_DESERT_M, np.inf],
    labels=["well_served", "medium", "desert"],
)

# Agrégation par commune
grid_with_commune = gpd.sjoin(
    grid, communes[["code", "nom", "geometry"]], predicate="within"
).drop(columns="index_right")

commune_stats = (
    grid_with_commune.groupby(["code", "nom"], observed=True)
    .agg(
        n_grid_cells=("nearest_stop_m", "size"),
        mean_distance_m=("nearest_stop_m", "mean"),
        median_distance_m=("nearest_stop_m", "median"),
        pct_desert=("access_class", lambda s: (s == "desert").mean() * 100),
    )
    .reset_index()
)
commune_accessibility = communes.merge(commune_stats, on=["code", "nom"], how="left")

grid.to_file(PROCESSED_DIR / "accessibility_grid.gpkg", driver="GPKG")
commune_accessibility.to_file(
    PROCESSED_DIR / "commune_accessibility.gpkg", driver="GPKG"
)

# Carte choroplèthe
commune_viz = commune_accessibility.to_crs("EPSG:4326")
m = folium.Map(location=[48.86, 2.35], zoom_start=10, tiles="cartodbpositron")

folium.Choropleth(
    geo_data=commune_viz,
    data=commune_viz,
    columns=["code", "mean_distance_m"],
    key_on="feature.properties.code",
    fill_color="YlOrRd",
    fill_opacity=0.75,
    line_opacity=0.3,
    legend_name="Distance moyenne au transport le plus proche (m)",
    nan_fill_color="lightgray",
    name="Mean distance",
).add_to(m)

folium.GeoJson(
    commune_viz,
    name="Commune (hover)",
    style_function=lambda _: {"color": "transparent", "fillOpacity": 0},
    tooltip=folium.GeoJsonTooltip(
        fields=["nom", "mean_distance_m", "median_distance_m", "pct_desert"],
        aliases=["Commune", "Distance moy. (m)", "Médiane (m)", "% désert"],
        localize=True,
    ),
).add_to(m)

folium.LayerControl().add_to(m)
m.save(OUTPUT_DIR / "accessibility_map.html")
