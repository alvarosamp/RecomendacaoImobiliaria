"""Radar mensal de obras novas de grande porte: compara a leitura atual com a anterior."""
from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path

from shapely.geometry import shape


def mark_new_since_last(previous: list[dict], current: list[dict], overlap: float = 0.3) -> list[dict]:
    """Marca como nova a pegada atual que nao sobrepoe nenhuma anterior em mais de `overlap` da sua area.

    Sem leitura anterior, nada e marcado como novo.
    """
    out = []
    for cur in current:
        g = cur["geometry"]
        if (cur.get("properties") or {}).get("status", "novo") != "novo":
            new = False
        elif not previous:
            new = False
        else:
            new = not any(g.area > 0 and g.intersects(p["geometry"]) and
                          g.intersection(p["geometry"]).area / g.area > overlap for p in previous)
        out.append({**cur, "new_since_last": new})
    return out


def write_reading(conn, features: list[dict], year_before: int, year_after: int, today: date) -> int:
    """Substitui a leitura do mesmo par de anos (rodar de novo no mesmo dia nao duplica)."""
    from sqlalchemy import text
    from shapely.geometry import mapping

    conn.execute(text("DELETE FROM geo.warehouse_footprints WHERE year_before=:b AND year_after=:a"),
                 {"b": year_before, "a": year_after})
    for f in features:
        p = f["properties"]
        conn.execute(text("""INSERT INTO geo.warehouse_footprints
            (year_before, year_after, status, confidence, area_m2, sources, evidence, geom, observed_at, new_since_last)
            VALUES (:b, :a, :status, :confidence, :area, :sources, CAST(:ev AS JSONB),
                    ST_SetSRID(ST_GeomFromGeoJSON(:g), 4326), :obs, :new)"""),
                     {"b": year_before, "a": year_after, "status": p["status"], "confidence": p["confidence"],
                      "area": p["area_m2"], "sources": p["sources"], "ev": json.dumps(p.get("evidence", [])),
                      "g": json.dumps(mapping(f["geometry"])), "obs": today, "new": bool(f["new_since_last"])})
    return len(features)


def run_radar(before: int, after: int, settings=None) -> dict:
    from sqlalchemy import text

    from .config import load_settings
    from .db import db_engine
    from .warehouse_detection import run_for_city
    from .warehouse_site import SCHEMA

    settings = settings or load_settings()
    today = date.today()
    with db_engine(settings) as engine:
        with engine.begin() as conn:
            conn.execute(text(SCHEMA))
            rows = [dict(r._mapping) for r in conn.execute(text(
                "SELECT ST_AsGeoJSON(geom) AS g, observed_at, new_since_last FROM geo.warehouse_footprints"))]
        older = [{"geometry": shape(json.loads(r["g"]))} for r in rows if r["observed_at"] < today]
        same_day = [r for r in rows if r["observed_at"] >= today]
        # releitura no mesmo dia: a base de comparacao e a leitura ja gravada hoje, sem perder as marcas
        previous = older or [{"geometry": shape(json.loads(r["g"]))} for r in same_day]
        flagged_today = [shape(json.loads(r["g"])) for r in same_day if r["new_since_last"]] if not older else []

        with tempfile.TemporaryDirectory() as tmp:
            summary = run_for_city(before, after, output_dir=tmp)
            data = json.loads(Path(summary["outputs"]["geojson"]).read_text())
        current = [{"geometry": shape(f["geometry"]), "properties": f["properties"]} for f in data["features"]]
        marked = mark_new_since_last(previous, current)
        for f in marked:
            if not f["new_since_last"] and any(f["geometry"].intersects(g) and g.area > 0 and
                                               f["geometry"].intersection(g).area / f["geometry"].area > 0.3
                                               for g in flagged_today):
                f["new_since_last"] = True
        with engine.begin() as conn:
            n = write_reading(conn, marked, before, after, today)
    new = [f for f in marked if f["new_since_last"]]
    return {"observed_at": today.isoformat(), "footprints": n, "previous_footprints": len(previous),
            "new_since_last_count": len(new),
            "message": "Rode confirm-warehouses para reaplicar a confirmação por CNPJ.",
            "new_since_last_area_m2": round(sum(f["properties"]["area_m2"] for f in new))}
