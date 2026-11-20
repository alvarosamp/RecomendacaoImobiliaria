"""Galpoes: mapa de galpoes novos e avaliacao de terreno para construtor."""
import json

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from recomendacao_imobiliaria.config import load_settings
from recomendacao_imobiliaria.db import make_engine
from typing import Literal

from recomendacao_imobiliaria.warehouse_site import DEMAND_RADIUS_M, SITE_SQL, SOURCES, site_check_from_row, viability, zoning_verdict

router = APIRouter()


def _query(sql, params=None):
    engine = make_engine(load_settings())
    try:
        with engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(text(sql), params or {})]
    finally:
        engine.dispose()


_LIST_SQL = """
            SELECT w.id,{radar} w.status, w.confidence, w.area_m2, w.sources, w.evidence, w.year_before, w.year_after,
                   ST_AsGeoJSON(w.geom, 6) AS geometry,
                   ST_Y(ST_Centroid(w.geom)) AS lat, ST_X(ST_Centroid(w.geom)) AS lon,
                   (SELECT zona FROM geo.zoning z WHERE ST_Intersects(z.geom, ST_Centroid(w.geom)) LIMIT 1) AS zone,
                   (SELECT ST_Distance(r.geom::geography, ST_Centroid(w.geom)::geography) FROM geo.main_roads r
                     ORDER BY r.geom <-> ST_Centroid(w.geom) LIMIT 1) AS road_m
            FROM geo.warehouse_footprints w
            WHERE w.status IN ('novo', 'existente')"""


def _radar_summary(rows):
    if not rows or "observed_at" not in rows[0]:
        return None
    marked = [r for r in rows if r.get("new_since_last")]
    observed = max(r["observed_at"] for r in rows)
    return {"observed_at": observed.isoformat() if observed else None, "new_since_last_count": len(marked),
            "new_since_last_area_m2": round(sum(r["area_m2"] for r in marked))}


@router.get("/warehouses")
def list_warehouses():
    try:
        try:
            rows = _query(_LIST_SQL.format(radar=" w.observed_at, w.new_since_last,"))
        except ProgrammingError:  # banco antigo, sem as colunas do radar: comportamento anterior
            rows = _query(_LIST_SQL.format(radar=""))
    except Exception as exc:  # tabela ausente: pipeline nao rodou
        raise HTTPException(503, f"Galpoes ainda nao importados: rode detect-warehouses e import-warehouses ({exc.__class__.__name__}).")
    features, by_zone = [], {}
    for r in rows:
        z = zoning_verdict(r["zone"])
        props = {k: r[k] for k in ("id", "status", "confidence", "area_m2", "sources", "evidence", "lat", "lon", "zone")}
        props["new_since_last"] = bool(r.get("new_since_last"))
        props.update(zoning_status=z["status"], zoning_label=z["label"],
                     road_km=round(r["road_m"] / 1000, 1) if r["road_m"] is not None else None)
        features.append({"type": "Feature", "geometry": json.loads(r["geometry"]), "properties": props})
        if r["status"] == "novo":
            b = by_zone.setdefault(z["status"], {"count": 0, "area_m2": 0.0})
            b["count"] += 1
            b["area_m2"] += r["area_m2"]
    new = [f["properties"] for f in features if f["properties"]["status"] == "novo"]
    years = (rows[0]["year_before"], rows[0]["year_after"]) if rows else (None, None)
    return {
        "type": "FeatureCollection", "features": features,
        "summary": {
            "period": years, "new_count": len(new), "new_area_m2": round(sum(p["area_m2"] for p in new)),
            "existing_count": sum(1 for f in features if f["properties"]["status"] == "existente"),
            "by_confidence": {c: round(sum(p["area_m2"] for p in new if p["confidence"] == c)) for c in ("alta", "media", "baixa")},
            "new_by_zoning": by_zone,
            "radar": _radar_summary(rows) or {"observed_at": None, "new_since_last_count": 0, "new_since_last_area_m2": 0},
        },
        "sources": SOURCES,
        "method": ("Galpao novo = pegada >= 1.000 m2 cujo telhado claro aparece no Sentinel-2 depois e nao antes. "
                   "Confianca media: duas bases de pegadas concordam; baixa: uma so. Confirme na imagem antes de usar."),
    }


@router.get("/warehouses/site-check")
def site_check(lat: float = Query(..., ge=-23.0, le=-21.5), lon: float = Query(..., ge=-46.6, le=-45.4),
               lot_m2: float | None = Query(None, gt=0, le=5_000_000),
               use: Literal["residencial", "comercial", "misto", "industrial"] = "residencial"):
    try:
        rows = _query(SITE_SQL, {"lat": lat, "lon": lon, "radius": DEMAND_RADIUS_M})
    except Exception as exc:
        raise HTTPException(503, f"Camadas territoriais indisponiveis ({exc.__class__.__name__}).")
    return {"lat": lat, "lon": lon, "lot_m2": lot_m2, **site_check_from_row(rows[0], lot_m2, use)}


@router.get("/warehouses/viability")
def site_viability(use: Literal["residencial", "comercial", "misto", "industrial"] = "residencial",
                   built_m2: float | None = Query(None, ge=0, le=10_000_000),
                   land_brl: float | None = Query(None, ge=0, le=10_000_000),
                   sale_brl_m2: float | None = Query(None, ge=0, le=10_000_000),
                   cost_brl_m2: float | None = Query(None, ge=0, le=10_000_000),
                   sellable_share: float | None = Query(None, gt=0, le=1),
                   other_costs_share: float | None = Query(None, ge=0, le=1)):
    return viability(use, built_m2, land_brl, sale_brl_m2, cost_brl_m2,
                     sellable_share=sellable_share, other_costs_share=other_costs_share)
