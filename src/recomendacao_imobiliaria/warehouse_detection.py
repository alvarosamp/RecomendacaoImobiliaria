"""Deteccao de galpoes novos (logistica e industria) com procedencia por numero.

Tres evidencias independentes, combinadas por pegada:

1. Pegada grande (>= ``min_footprint_m2``): Microsoft Global ML Building
   Footprints (mesmo acervo do ``ms-buildings`` do Planetary Computer, lido pelo
   indice publico HTTPS, sem credencial) e OSM ``building=warehouse|industrial``.
   A area em m2 vem do poligono, nao do pixel.
2. Mudanca espectral Sentinel-2 (data seca, 10 m), reaproveitando
   ``change_detection.annual_composite``: NDVI caindo e telhado claro (alto
   brilho no visivel e no SWIR, NDVI baixo). Telha metalica nova tem NDBI
   proximo de zero ou negativo, por isso o NDBI sozinho nao basta.
3. Confirmacao por CNAE (opcional): CSV de estabelecimentos da Receita com
   lat/lon e CNAE; logistica/armazenagem (49.30, 52.xx) ou industria (10-33)
   num raio de ``cnae_radius_m`` sobe a confianca.

Cada pegada recebe ``status`` (novo / existente / indeterminado), ``confidence``
(alta/media/baixa) e ``evidence`` legivel. A agregacao por H3 grava a serie
temporal em ``geo.warehouse_h3``. Tudo aqui e triagem: um alerta "novo galpao"
precisa de inspecao visual antes de virar fato.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

MS_INDEX_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
LOGISTICS_CNAE_PREFIXES = ("4930", "5211", "5212", "5250", "5229")
INDUSTRY_CNAE_DIVISIONS = tuple(f"{d:02d}" for d in range(10, 34))


@dataclass(frozen=True)
class WarehouseParams:
    min_footprint_m2: float = 1000.0
    # Pixel "telhado claro": NDVI baixo e brilho alto no visivel e no SWIR1.
    roof_ndvi_max: float = 0.20
    roof_visible_min: float = 0.12   # media de blue/green/red
    roof_swir_min: float = 0.20      # swir16
    # Telha metalica/fibrocimento tem espectro plano; solo exposto tem SWIR >> visivel.
    roof_swir_visible_ratio_max: float = 1.5
    # Pegada nova: no ano anterior era vegetada/solo e agora e telhado.
    new_roof_fraction_min: float = 0.5
    old_roof_fraction_max: float = 0.2
    ndvi_drop_min: float = 0.15
    cnae_radius_m: float = 150.0


# ---------------------------------------------------------------------------
# Nucleo puro (testavel sem rede)
# ---------------------------------------------------------------------------

def spectral_indices(bands: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Recebe reflectancia (0-1) e devolve NDVI, NDBI e brilho visivel."""
    red, nir, swir = bands["red"], bands["nir"], bands["swir16"]
    with np.errstate(invalid="ignore", divide="ignore"):
        ndvi = (nir - red) / (nir + red)
        ndbi = (swir - nir) / (swir + nir)
    visible = (bands["blue"] + bands["green"] + red) / 3.0
    return {"ndvi": ndvi, "ndbi": ndbi, "visible": visible, "swir16": swir}


def roof_mask(indices: dict[str, np.ndarray], params: WarehouseParams) -> np.ndarray:
    return ((indices["ndvi"] <= params.roof_ndvi_max)
            & (indices["visible"] >= params.roof_visible_min)
            & (indices["swir16"] >= params.roof_swir_min)
            & (indices["swir16"] <= params.roof_swir_visible_ratio_max * indices["visible"]))


def footprint_status(before: dict[str, float], after: dict[str, float], params: WarehouseParams) -> tuple[str, list[str]]:
    """Classifica uma pegada a partir das estatisticas zonais dos dois anos.

    ``before``/``after``: ``roof_fraction``, ``ndvi_mean``, ``ndbi_mean``, ``valid_fraction``.
    """
    evidence: list[str] = []
    if min(before.get("valid_fraction", 0), after.get("valid_fraction", 0)) < 0.5:
        return "indeterminado", ["menos de 50% de pixels validos (nuvem/sombra)"]
    drop = before["ndvi_mean"] - after["ndvi_mean"]
    is_new = (after["roof_fraction"] >= params.new_roof_fraction_min
              and before["roof_fraction"] <= params.old_roof_fraction_max)
    if is_new:
        evidence.append(f"telhado claro {before['roof_fraction']:.0%} -> {after['roof_fraction']:.0%}")
        if drop >= params.ndvi_drop_min:
            evidence.append(f"NDVI caiu {drop:.2f}")
        if after["ndbi_mean"] > before["ndbi_mean"]:
            evidence.append(f"NDBI subiu {after['ndbi_mean'] - before['ndbi_mean']:+.2f}")
        return "novo", evidence
    if before["roof_fraction"] > params.old_roof_fraction_max:
        return "existente", [f"ja era telhado claro em {before['roof_fraction']:.0%} da pegada"]
    return "indeterminado", ["sem assinatura de telhado no ano posterior"]


def cnae_kind(cnae: str) -> str | None:
    digits = "".join(ch for ch in str(cnae) if ch.isdigit())
    if digits.startswith(LOGISTICS_CNAE_PREFIXES):
        return "logistica"
    if digits[:2] in INDUSTRY_CNAE_DIVISIONS:
        return "industria"
    return None


def confidence_of(status: str, sources: set[str], cnae_match: str | None) -> str:
    if status != "novo":
        return "baixa" if status == "indeterminado" else "media"
    score = 1 + (len(sources) >= 2) + (cnae_match is not None)
    return {1: "baixa", 2: "media"}.get(score, "alta")


def quadkey(lon: float, lat: float, zoom: int = 9) -> str:
    lat = max(min(lat, 85.05112878), -85.05112878)
    n = 2 ** zoom
    x = int((lon + 180.0) / 360.0 * n)
    s = math.sin(math.radians(lat))
    y = int((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n)
    digits = []
    for i in range(zoom, 0, -1):
        mask = 1 << (i - 1)
        digits.append(str((1 if x & mask else 0) + (2 if y & mask else 0)))
    return "".join(digits)


def quadkeys_for_bounds(bounds_ll, zoom: int = 9) -> set[str]:
    w, s, e, n = bounds_ll
    return {quadkey(x, y, zoom) for x in (w, e, (w + e) / 2) for y in (s, n, (s + n) / 2)}


def merge_footprints(ms: list[dict], osm: list[dict], tolerance: float = 0.3) -> list[dict]:
    """Une pegadas (UTM, ``geometry`` shapely). Sobreposicao >30% vira uma so, com as duas fontes."""
    from shapely.strtree import STRtree

    merged = [dict(f, sources={f["source"]}) for f in osm]
    tree = STRtree([f["geometry"] for f in merged]) if merged else None
    for f in ms:
        hit = None
        if tree is not None:
            for idx in tree.query(f["geometry"]):
                other = merged[int(idx)]
                inter = other["geometry"].intersection(f["geometry"]).area
                if inter >= tolerance * min(other["geometry"].area, f["geometry"].area):
                    hit = other
                    break
        if hit is not None:
            hit["sources"].add(f["source"])
        else:
            merged.append(dict(f, sources={f["source"]}))
    return merged


# ---------------------------------------------------------------------------
# Coleta (rede)
# ---------------------------------------------------------------------------

def fetch_ms_buildings(bounds_ll, min_area_m2: float, to_utm, progress=print) -> list[dict]:
    import requests
    from shapely.geometry import box, shape
    from shapely.ops import transform

    area = box(*bounds_ll)
    wanted = quadkeys_for_bounds(bounds_ll)
    index = requests.get(MS_INDEX_URL, timeout=120).text.splitlines()
    urls = [row.split(",")[2] for row in index[1:]
            if row.startswith("Brazil,") and row.split(",")[1] in wanted]
    out = []
    for url in urls:
        progress(f"  MS Buildings: {url.rsplit('/', 2)[-2]}")
        raw = gzip.decompress(requests.get(url, timeout=300).content).decode()
        for line in raw.splitlines():
            feat = json.loads(line)
            geom = shape(feat["geometry"])
            if not area.intersects(geom):
                continue
            utm = transform(to_utm, geom)
            if utm.area >= min_area_m2:
                out.append({"geometry": utm, "source": "ms_buildings", "source_ref": url})
    return out


def fetch_osm_industrial(bounds_ll, min_area_m2: float, to_utm) -> list[dict]:
    from shapely.geometry import Polygon
    from shapely.ops import transform

    w, s, e, n = bounds_ll
    query = f"""[out:json][timeout:120];
    way["building"~"^(warehouse|industrial)$"]({s},{w},{n},{e}); out geom;"""
    from .cep_neighborhoods import _overpass
    data = _overpass(query)
    out = []
    for el in data.get("elements", []):
        pts = [(p["lon"], p["lat"]) for p in el.get("geometry", [])]
        if len(pts) < 4:
            continue
        utm = transform(to_utm, Polygon(pts))
        if utm.is_valid and utm.area >= min_area_m2:
            out.append({"geometry": utm, "source": "osm", "source_ref": f"https://www.openstreetmap.org/way/{el['id']}",
                        "osm_building": el.get("tags", {}).get("building")})
    return out


def load_cnae_points(path: str | Path, to_utm) -> list[tuple[float, float, str, str]]:
    """CSV com colunas cnpj, cnae, lat, lon (ex.: extraido da base aberta da Receita + geocodificacao)."""
    pts = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            kind = cnae_kind(row.get("cnae", ""))
            if kind and row.get("lat") and row.get("lon"):
                x, y = to_utm(float(row["lon"]), float(row["lat"]))
                pts.append((x, y, kind, row.get("cnpj", "")))
    return pts


# ---------------------------------------------------------------------------
# Orquestracao
# ---------------------------------------------------------------------------

def _zonal(mask: np.ndarray, idx: dict[str, np.ndarray], roof: np.ndarray, valid: np.ndarray) -> dict[str, float]:
    n = int(mask.sum())
    v = mask & valid
    nv = int(v.sum())
    if nv == 0:
        return {"valid_fraction": 0.0, "roof_fraction": 0.0, "ndvi_mean": float("nan"), "ndbi_mean": float("nan")}
    return {
        "valid_fraction": nv / max(n, 1),
        "roof_fraction": float(roof[v].mean()),
        "ndvi_mean": float(np.nanmean(idx["ndvi"][v])),
        "ndbi_mean": float(np.nanmean(idx["ndbi"][v])),
    }


def _dry_bands(composite) -> tuple[dict[str, np.ndarray], np.ndarray]:
    bands = {b: composite.dry[b].astype("float32") / 10000.0 for b in ("blue", "green", "red", "nir", "swir16")}
    valid = composite.dry_valid & (composite.dry["red"] > 0)
    return bands, valid


def detect_warehouses(bounds_ll, year_before: int, year_after: int, *, params: WarehouseParams | None = None,
                      cnae_csv: str | None = None, cache_dir: Path | None = None, progress=print) -> dict:
    """Detecta galpoes novos num bbox (lon/lat). Nao depende do banco."""
    from pyproj import Transformer
    from rasterio.features import rasterize

    from .change_detection import annual_composite, target_grid

    params = params or WarehouseParams()
    transform, width, height, epsg = target_grid(bounds_ll)
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True).transform
    to_ll = Transformer.from_crs(epsg, 4326, always_xy=True).transform

    progress("Pegadas: OSM e MS Buildings...")
    osm = fetch_osm_industrial(bounds_ll, params.min_footprint_m2, to_utm)
    ms = fetch_ms_buildings(bounds_ll, params.min_footprint_m2, to_utm, progress)
    footprints = merge_footprints(ms, osm)
    progress(f"  {len(osm)} OSM, {len(ms)} MS, {len(footprints)} unidas (>= {params.min_footprint_m2:.0f} m2)")

    stats = {}
    for year in (year_before, year_after):
        comp = annual_composite(bounds_ll, year, cache_dir=cache_dir, progress=progress)
        bands, valid = _dry_bands(comp)
        idx = spectral_indices(bands)
        stats[year] = (idx, roof_mask(idx, params), valid, comp.sources)

    cnae_pts = load_cnae_points(cnae_csv, to_utm) if cnae_csv else []
    labels = rasterize([(f["geometry"], i + 1) for i, f in enumerate(footprints)],
                       out_shape=(height, width), transform=transform, fill=0, dtype="int32",
                       all_touched=False) if footprints else np.zeros((height, width), "int32")

    results = []
    for i, f in enumerate(footprints):
        mask = labels == i + 1
        if not mask.any():
            continue
        zb = _zonal(mask, stats[year_before][0], stats[year_before][1], stats[year_before][2])
        za = _zonal(mask, stats[year_after][0], stats[year_after][1], stats[year_after][2])
        status, evidence = footprint_status(zb, za, params)
        c = f["geometry"].centroid
        match = next((p for p in cnae_pts if math.hypot(p[0] - c.x, p[1] - c.y) <= params.cnae_radius_m), None)
        if match:
            evidence.append(f"CNPJ {match[3]} ({match[2]}) a <= {params.cnae_radius_m:.0f} m")
        lon, lat = to_ll(c.x, c.y)
        results.append({
            "lon": round(lon, 6), "lat": round(lat, 6),
            "area_m2": round(f["geometry"].area, 1),
            "area_source": "poligono " + "+".join(sorted(f["sources"])),
            "sources": sorted(f["sources"]), "source_ref": f.get("source_ref"),
            "status": status, "confidence": confidence_of(status, f["sources"], match and match[2]),
            "cnae_match": match and match[2], "evidence": evidence,
            "before": zb, "after": za, "wkt": None,
        })
        results[-1]["_geom"] = f["geometry"]

    # Telhado claro novo fora de qualquer pegada conhecida (galpao ainda nao mapeado).
    rb, ra = stats[year_before][1], stats[year_after][1]
    both_valid = stats[year_before][2] & stats[year_after][2]
    unmapped = ra & ~rb & both_valid & (labels == 0)
    from .change_detection import remove_small_patches
    unmapped = remove_small_patches(unmapped, int(params.min_footprint_m2 / 100))

    new = [r for r in results if r["status"] == "novo"]
    return {
        "bounds": list(bounds_ll), "epsg": epsg, "year_before": year_before, "year_after": year_after,
        "params": asdict(params), "footprints": results,
        "unmapped_new_roof_mask": unmapped, "transform": transform,
        "summary": {
            "footprints_evaluated": len(results),
            "new_count": len(new),
            "new_area_m2": round(sum(r["area_m2"] for r in new), 1),
            "new_area_m2_by_confidence": {k: round(sum(r["area_m2"] for r in new if r["confidence"] == k), 1)
                                          for k in ("alta", "media", "baixa")},
            "unmapped_new_roof_m2": float(unmapped.sum() * 100),
            "unmapped_note": "area em pixel de 10 m (Sentinel-2), sem pegada; erro de borda ~+-50%",
        },
        "provenance": {
            "footprints": {"ms_buildings": MS_INDEX_URL, "osm": OVERPASS_URL},
            "spectral": {str(y): stats[y][3] for y in stats},
            "cnae": cnae_csv or "nao fornecido (confianca maxima = media)",
            "method": "warehouse-v1: pegada >= min_footprint_m2 + telhado claro novo na data seca S2",
        },
    }


def aggregate_h3(result: dict, resolution: int = 9):
    """Serie por H3 (precisa da lib h3). Linhas para geo.warehouse_h3."""
    import h3

    rows: dict[str, dict] = {}
    for r in result["footprints"]:
        cell = h3.latlng_to_cell(r["lat"], r["lon"], resolution)
        row = rows.setdefault(cell, {"h3_id": cell, "year": result["year_after"], "footprint_count": 0,
                                     "footprint_area_m2": 0.0, "new_count": 0, "new_area_m2": 0.0,
                                     "max_confidence": None})
        row["footprint_count"] += 1
        row["footprint_area_m2"] += r["area_m2"]
        if r["status"] == "novo":
            row["new_count"] += 1
            row["new_area_m2"] += r["area_m2"]
            order = {"baixa": 0, "media": 1, "alta": 2}
            if row["max_confidence"] is None or order[r["confidence"]] > order[row["max_confidence"]]:
                row["max_confidence"] = r["confidence"]
    for row in rows.values():
        row["alert"] = row["new_count"] > 0
    return list(rows.values())


WAREHOUSE_SCHEMA = """
CREATE TABLE IF NOT EXISTS geo.warehouse_h3 (
    h3_id TEXT NOT NULL,
    year_before INTEGER NOT NULL,
    year_after INTEGER NOT NULL,
    footprint_count INTEGER NOT NULL,
    footprint_area_m2 DOUBLE PRECISION NOT NULL,
    new_count INTEGER NOT NULL,
    new_area_m2 DOUBLE PRECISION NOT NULL,
    max_confidence TEXT,
    alert BOOLEAN NOT NULL,
    provenance JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (h3_id, year_before, year_after)
)
"""


def write_outputs(result: dict, output_dir: str | Path) -> dict[str, str]:
    """GeoJSON das pegadas (com status/evidencia) e resumo JSON."""
    from shapely.geometry import mapping
    from shapely.ops import transform
    from pyproj import Transformer

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    to_ll = Transformer.from_crs(result["epsg"], 4326, always_xy=True).transform
    feats = []
    for r in result["footprints"]:
        props = {k: v for k, v in r.items() if not k.startswith("_") and k != "wkt"}
        feats.append({"type": "Feature", "geometry": mapping(transform(to_ll, r["_geom"])), "properties": props})
    gj = out / f"galpoes_{result['year_before']}_{result['year_after']}.geojson"
    gj.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, default=str))
    summ = out / f"galpoes_{result['year_before']}_{result['year_after']}_resumo.json"
    summ.write_text(json.dumps({k: result[k] for k in ("bounds", "year_before", "year_after", "params", "summary",
                                                      "provenance")}, indent=2, default=str))
    return {"geojson": str(gj), "summary": str(summ)}


def run_for_city(year_before: int, year_after: int, *, bbox=None, cnae_csv=None, output_dir=None,
                 write_db: bool = False, progress=print) -> dict:
    """CLI: bbox explicito, ou limite municipal do banco quando omitido."""
    if bbox is None:
        from .change_detection import _load_grid
        from .config import load_settings
        city_ll, _, _ = _load_grid(load_settings())
        bbox = city_ll.bounds
    cache = Path(output_dir) / "cache" if output_dir else None
    result = detect_warehouses(tuple(bbox), year_before, year_after, cnae_csv=cnae_csv, cache_dir=cache,
                               progress=progress)
    if output_dir:
        result["summary"]["outputs"] = write_outputs(result, output_dir)
    if write_db:
        from sqlalchemy import text

        from .config import load_settings
        from .db import db_engine
        rows = aggregate_h3(result)
        prov = json.dumps(result["provenance"], default=str)
        with db_engine(load_settings()) as engine, engine.begin() as conn:
            conn.execute(text(WAREHOUSE_SCHEMA))
            conn.execute(text("DELETE FROM geo.warehouse_h3 WHERE year_before=:b AND year_after=:a"),
                         {"b": year_before, "a": year_after})
            for row in rows:
                conn.execute(text("""INSERT INTO geo.warehouse_h3 (h3_id, year_before, year_after, footprint_count,
                    footprint_area_m2, new_count, new_area_m2, max_confidence, alert, provenance)
                    VALUES (:h3_id, :b, :a, :footprint_count, :footprint_area_m2, :new_count, :new_area_m2,
                    :max_confidence, :alert, CAST(:p AS JSONB))"""), {**row, "b": year_before, "a": year_after, "p": prov})
    return result["summary"]
