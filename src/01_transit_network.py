"""Ingestion GTFS Île-de-France Mobilités + carte des arrêts par mode."""

import time
import zipfile
from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUT_DIR = ROOT / "output"
GTFS_DIR = DATA_DIR / "gtfs"
for d in (DATA_DIR, PROCESSED_DIR, OUTPUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

COMMUNES_URL = (
    "https://france-geojson.gregoiredavid.fr/repo/regions/"
    "ile-de-france/communes-ile-de-france.geojson"
)
GTFS_URL = "https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip"

ROUTE_TYPE_NAMES = {0: "tram", 1: "métro", 2: "RER/Train", 3: "bus"}
# Plus petit = mode le plus structurant, prioritaire pour l'affichage
MODE_PRIORITY = {1: 0, 2: 1, 0: 2, 3: 3}
MODE_COLORS = {
    "métro": "#E53935",
    "RER/Train": "#1E88E5",
    "tram": "#43A047",
    "bus": "#FB8C00",
}


def download_file(url: str, dest: Path, retries: int = 3) -> None:
    """Téléchargement atomique avec retry : écrit dans un .partial puis renomme."""
    if dest.exists() and dest.stat().st_size > 0:
        return
    partial = dest.with_suffix(dest.suffix + ".partial")
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            with requests.get(url, stream=True, timeout=(30, 120)) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length", 0))
                downloaded = last_print = 0
                with open(partial, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if not chunk:
                            continue
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total and downloaded - last_print > 10 * 1024 * 1024:
                            print(f"  {downloaded // 1_048_576} / "
                                  f"{total // 1_048_576} MB "
                                  f"({downloaded * 100 // total} %)")
                            last_print = downloaded
            partial.rename(dest)
            return
        except (requests.exceptions.RequestException, OSError) as e:
            last_err = e
            print(f"  retry {attempt}/{retries}: {e}")
            partial.unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(3)
    raise RuntimeError(f"download failed after {retries} attempts: {last_err}")


# Communes IDF
communes_path = DATA_DIR / "communes_idf.geojson"
download_file(COMMUNES_URL, communes_path)
communes = gpd.read_file(communes_path)
print(f"{len(communes)} communes")

# GTFS IDFM
gtfs_zip = DATA_DIR / "IDFM-gtfs.zip"
download_file(GTFS_URL, gtfs_zip)

try:
    with zipfile.ZipFile(gtfs_zip) as z:
        if z.testzip() is not None:
            raise zipfile.BadZipFile("checksum mismatch")
except zipfile.BadZipFile:
    gtfs_zip.unlink()
    download_file(GTFS_URL, gtfs_zip)

if not GTFS_DIR.exists():
    with zipfile.ZipFile(gtfs_zip) as z:
        z.extractall(GTFS_DIR)

stops = pd.read_csv(GTFS_DIR / "stops.txt")
routes = pd.read_csv(GTFS_DIR / "routes.txt")
trips = pd.read_csv(GTFS_DIR / "trips.txt")
stop_times = pd.read_csv(GTFS_DIR / "stop_times.txt", usecols=["trip_id", "stop_id"])

# Mode dominant par arrêt : stop_times → trips → routes
st = stop_times.copy()
st["route_type"] = (
    st["trip_id"]
    .map(trips.set_index("trip_id")["route_id"])
    .map(routes.set_index("route_id")["route_type"])
)
st["prio"] = st["route_type"].map(MODE_PRIORITY).fillna(99)
stop_main_type = (
    st.sort_values("prio")
      .drop_duplicates("stop_id")
      .set_index("stop_id")["route_type"]
)
stops["route_type"] = stops["stop_id"].map(stop_main_type)
stops["mode"] = stops["route_type"].map(ROUTE_TYPE_NAMES)

# Filtre arrêts dans IDF via jointure spatiale
stops_gdf = gpd.GeoDataFrame(
    stops,
    geometry=gpd.points_from_xy(stops["stop_lon"], stops["stop_lat"]),
    crs="EPSG:4326",
)
stops_idf = (
    gpd.sjoin(stops_gdf, communes[["geometry"]], predicate="within")
    .drop(columns="index_right")
    .dropna(subset=["mode"])
)
print(f"{len(stops_idf):,} arrêts dans IDF")

communes.to_file(PROCESSED_DIR / "communes.gpkg", driver="GPKG")
stops_idf[["stop_id", "stop_name", "mode", "route_type", "geometry"]].to_file(
    PROCESSED_DIR / "transit_stops.gpkg", driver="GPKG"
)

# Carte
m = folium.Map(location=[48.86, 2.35], zoom_start=10, tiles="cartodbpositron")

folium.GeoJson(
    communes,
    name="Communes IDF",
    style_function=lambda _: {"color": "#555", "weight": 0.5, "fillOpacity": 0.05},
    tooltip=folium.GeoJsonTooltip(fields=["nom"], aliases=["Commune"]),
).add_to(m)

for mode, color in MODE_COLORS.items():
    subset = stops_idf[stops_idf["mode"] == mode]
    fg = folium.FeatureGroup(name=f"{mode} ({len(subset):,})")
    for _, row in subset.iterrows():
        folium.CircleMarker(
            location=[row.geometry.y, row.geometry.x],
            radius=2 if mode == "bus" else 4,
            color=color, fill=True, fill_opacity=0.7, weight=0,
            popup=row["stop_name"],
        ).add_to(fg)
    fg.add_to(m)

folium.LayerControl(collapsed=False).add_to(m)
m.save(OUTPUT_DIR / "transit_stops_map.html")
