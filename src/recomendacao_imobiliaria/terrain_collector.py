"""Metricas de relevo por H3 a partir do Copernicus DEM GLO-30.

Produz, por celula:
- ``slope_pct``: declividade mediana dos pixels (%);
- ``slope_p90_pct``: declividade do decil mais ingreme (%), sensivel a encostas;
- ``steep_share``: fracao da celula acima de 30% (limite da Lei 6.766/79 para parcelamento);
- ``relative_height_m``: altura da parte baixa da celula (p10) acima do ponto mais
  baixo num raio de ~750 m. Aproxima a altura acima da drenagem (HAND) sem roteamento
  de fluxo; valores baixos indicam fundo de vale/varzea.
- ``lowland_share``: fracao da celula que e varzea (ate LOWLAND_HEIGHT_M acima do fundo
  e com declividade ate LOWLAND_SLOPE_PCT). Ve a faixa estreita de varzea que a
  mediana/p10 da celula esconde.

E triagem territorial: projeto executivo exige levantamento topografico.

Limitacao conhecida: o GLO-30 e modelo de SUPERFICIE (inclui predios e copa).
Em bairros verticalizados, bordas de edificios viram "encosta" (validado em
Vila Velha: Praia da Costa saiu com p90 de 36%). Para producao, trocar por um
modelo de terreno nu, como o ANADEM (ANA/UFRGS, 30 m, cobre o Brasil).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

STEEP_SLOPE_PCT = 30.0
RELATIVE_HEIGHT_RADIUS_M = 750.0
LOWLAND_HEIGHT_M = 3.0
LOWLAND_SLOPE_PCT = 5.0
METERS_PER_DEGREE_LAT = 110_574.0
METERS_PER_DEGREE_LON_EQUATOR = 111_320.0


def slope_pct_from_elevation_range(elevation_range_m: float, cell_width_m: float) -> float:
    """Aproximacao grosseira (amplitude/largura). Mantida por compatibilidade."""
    if cell_width_m <= 0:
        return 0.0
    return round(max(0.0, elevation_range_m) / cell_width_m * 100, 3)


def pixel_size_m(resolution_deg: float, latitude: float) -> tuple[float, float]:
    """Tamanho (dx, dy) em metros de um pixel em graus na latitude informada."""
    dx = resolution_deg * METERS_PER_DEGREE_LON_EQUATOR * math.cos(math.radians(latitude))
    return dx, resolution_deg * METERS_PER_DEGREE_LAT


def pixel_slope_pct(elevation: np.ndarray, dx_m: float, dy_m: float) -> np.ndarray:
    """Declividade por pixel (%) por diferencas centrais; NaN onde falta dado."""
    elev = np.asarray(elevation, dtype="float64")
    gy, gx = np.gradient(elev, dy_m, dx_m)
    return np.hypot(gx, gy) * 100.0


def local_minimum(elevation: np.ndarray, radius_px: int) -> np.ndarray:
    """Minimo numa vizinhanca quadrada de raio ``radius_px`` (ignora NaN).

    Aplica ``radius_px`` vezes um filtro 3x3, o que dispensa SciPy e mantem
    memoria linear no tamanho do raster.
    """
    current = np.where(np.isfinite(elevation), elevation, np.inf).astype("float64")
    for _ in range(max(0, int(radius_px))):
        padded = np.pad(current, 1, mode="edge")
        rows, cols = current.shape
        current = np.min(
            np.stack([padded[i:i + rows, j:j + cols] for i in range(3) for j in range(3)]),
            axis=0,
        )
    current[~np.isfinite(current)] = np.nan
    return current


def relative_height(elevation: np.ndarray, radius_px: int) -> np.ndarray:
    """Altura de cada pixel acima do ponto mais baixo da vizinhanca."""
    return np.asarray(elevation, dtype="float64") - local_minimum(elevation, radius_px)


def summarize_cell(slope: np.ndarray, rel_height: np.ndarray) -> dict[str, float] | None:
    """Agrega pixels de uma celula; ``None`` se nao houver pixel valido."""
    valid_slope = slope[np.isfinite(slope)]
    valid_height = rel_height[np.isfinite(rel_height)]
    if not valid_slope.size:
        return None
    row = {
        "slope_pct": round(float(np.median(valid_slope)), 3),
        "slope_p90_pct": round(float(np.percentile(valid_slope, 90)), 3),
        "steep_share": round(float(np.mean(valid_slope >= STEEP_SLOPE_PCT)), 4),
    }
    if valid_height.size:
        row["relative_height_m"] = round(float(np.percentile(valid_height, 10)), 2)
        both = np.isfinite(slope) & np.isfinite(rel_height)
        if both.any():
            low = (rel_height[both] <= LOWLAND_HEIGHT_M) & (slope[both] <= LOWLAND_SLOPE_PCT)
            row["lowland_share"] = round(float(np.mean(low)), 4)
    return row


def terrain_rows(h3_ids, raster: np.ndarray, lons: np.ndarray, lats: np.ndarray, resolution_deg: float) -> list[dict]:
    """Calcula metricas por H3 a partir de um mosaico DEM em EPSG:4326."""
    import h3

    dx, dy = pixel_size_m(resolution_deg, float(np.nanmean(lats)))
    slope = pixel_slope_pct(raster, dx, dy)
    rel_h = relative_height(raster, round(RELATIVE_HEIGHT_RADIUS_M / min(dx, dy)))
    rows = []
    for h3_id in h3_ids:
        cell_lats, cell_lons = zip(*h3.cell_to_boundary(h3_id))
        lat_idx = np.where((lats >= min(cell_lats)) & (lats <= max(cell_lats)))[0]
        lon_idx = np.where((lons >= min(cell_lons)) & (lons <= max(cell_lons)))[0]
        if not len(lat_idx) or not len(lon_idx):
            continue
        block = np.ix_(lat_idx, lon_idx)
        summary = summarize_cell(slope[block], rel_h[block])
        if summary:
            rows.append({"h3_id": h3_id, **summary})
    return rows


ANADEM_TILE_URL = "https://metadados.snirh.gov.br/files/anadem_v1_tiles/anadem_v1_{tile}.tif"


def mgrs_zone_band(lon: float, lat: float) -> str:
    """Zona e banda MGRS (ex.: 23K), que nomeia os tiles do ANADEM."""
    bands = "CDEFGHJKLMNPQRSTUVWX"
    return f"{int((lon + 180) // 6) + 1}{bands[int((lat + 80) // 8)]}"


def read_anadem(bbox: list[float]):
    """Le so a janela do bbox nos tiles do ANADEM (leitura parcial por HTTP Range)."""
    import rasterio
    from rasterio.windows import from_bounds

    tiles = {mgrs_zone_band(x, y) for x in (bbox[0], bbox[2]) for y in (bbox[1], bbox[3])}
    if len(tiles) != 1:
        raise RuntimeError(f"Area cruza tiles ANADEM {sorted(tiles)}; mosaico ainda nao implementado.")
    url = ANADEM_TILE_URL.format(tile=tiles.pop())
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open(f"/vsicurl/{url}") as src:
        window = from_bounds(*bbox, transform=src.transform).round_offsets().round_lengths()
        raster = src.read(1, window=window, masked=True).filled(np.nan).astype("float64")
        transform = src.window_transform(window)
        resolution = src.res[0]
    lons = transform.c + (np.arange(raster.shape[1]) + 0.5) * transform.a
    lats = transform.f + (np.arange(raster.shape[0]) + 0.5) * transform.e
    return raster, lons, lats, resolution, url


def collect_dem_slope_for_grid(output_csv: str = "data/risk_dem_inputs.csv", settings=None, source: str = "cop-dem") -> str:
    """Le o DEM da area do grid H3 e exporta metricas de relevo por celula.

    ``source``: ``cop-dem`` (Copernicus GLO-30, superficie) ou ``anadem``
    (ANA/UFRGS, terreno sem o vies da vegetacao; predios continuam).
    """
    import h3
    from sqlalchemy import text

    from .config import load_settings
    from .db import db_engine

    settings = settings or load_settings()
    with db_engine(settings) as engine:
        h3_ids = [row[0] for row in engine.connect().execute(text("SELECT h3_id FROM geo.grid_h3"))]
    points = [point for h3_id in h3_ids for point in h3.cell_to_boundary(h3_id)]
    # Margem de ~1 km para o minimo local nao ser truncado na borda do municipio.
    pad = 0.01
    bbox = [min(p[1] for p in points) - pad, min(p[0] for p in points) - pad,
            max(p[1] for p in points) + pad, max(p[0] for p in points) + pad]
    if source == "anadem":
        raster, xs, ys, resolution, _ = read_anadem(bbox)
        rows = terrain_rows(h3_ids, raster, xs, ys, resolution)
        output = Path(output_csv)
        output.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(output, index=False)
        return str(output)
    import planetary_computer
    import pystac_client
    import stackstac

    catalog = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=planetary_computer.sign_inplace)
    items = list(catalog.search(collections=["cop-dem-glo-30"], bbox=bbox).items())
    if not items:
        raise RuntimeError("Copernicus DEM nao retornou tiles para o limite municipal.")
    resolution = 0.0003  # ~30 m, resolucao nativa do GLO-30
    data = stackstac.stack(items, assets=["data"], bounds_latlon=bbox, epsg=4326, resolution=resolution).squeeze()
    raster = data.values
    # Tiles vizinhos chegam empilhados; cada pixel so tem valor em um deles.
    if raster.ndim == 3:
        raster = np.nanmax(raster, axis=0)
    rows = terrain_rows(h3_ids, raster, data.coords["x"].values, data.coords["y"].values, resolution)
    output = Path(output_csv)
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(output, index=False)
    return str(output)
