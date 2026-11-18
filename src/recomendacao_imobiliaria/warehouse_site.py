"""Leitura de galpoes para construtor: plano diretor, risco oficial, acesso e demanda.

Responde, em linguagem simples e com fonte em cada item:
* "Pode construir galpão aqui?" (zoneamento do PDPA, Lei 6.476/2021)
* "O terreno ajuda?" (carta SGB/CPRM, declividade do DEM)
* "Faz sentido logistico?" (distancia a rodovia, galpoes novos por perto)

Nada aqui substitui consulta prévia na prefeitura nem projeto: e triagem.
"""
from __future__ import annotations

import json
from pathlib import Path

from .plan_director import evaluate_plan_compatibility, normalize_zone

PORTE_ZONES = {"ZEP", "ZEEP"}
ROAD_GOOD_M, ROAD_FAR_M = 2_000, 6_000
DEMAND_RADIUS_M = 3_000

SOURCES = {
    "zoneamento": "Prefeitura de Pouso Alegre - PDPA, Lei 6.476/2021, Mapa 4 (KML oficial) e Anexos 6, 8 e 9",
    "risco": "SGB/CPRM - Cartas de suscetibilidade a movimentos gravitacionais de massa e inundacao",
    "relevo": "Copernicus DEM GLO-30 (Planetary Computer); e DSM, superestima declividade sob predios e arvores",
    "rodovias": "OpenStreetMap (highway=motorway|trunk|primary)",
    "galpoes": "Microsoft Global ML Building Footprints + OSM + Sentinel-2 (deteccao Urbia)",
}


def zoning_verdict(zone: str | None) -> dict:
    """Semaforo de uso industrial/galpão para a zona do PDPA."""
    key = normalize_zone(zone) if zone else None
    if not key:
        return {"status": "verificar", "zone": None, "label": "Fora das zonas urbanas mapeadas",
                "text": "O ponto não cai em nenhuma zona do Mapa 4. Pode ser área rural ou de expansão: confirme na prefeitura.",
                "source": SOURCES["zoneamento"], "confidence": "media", "parameters": {}}
    decision = evaluate_plan_compatibility(key, "industrial")
    params = decision.parameters
    if decision.status == "blocked":
        status, text = "nao", f"{decision.label}: o PDPA não admite uso industrial/galpão nesta zona."
    elif key in PORTE_ZONES:
        status, text = "sim", (f"{decision.label}: zona feita para empreendimentos de porte. "
                               "Ainda exige licenca, classe de incomodidade (Anexo 9) e, em ZEEP, estudo de impacto.")
    else:
        status, text = "condicionado", (f"{decision.label}: galpão e possível conforme a atividade "
                                        "(Quadros 4B/4C) e a incomodidade (Anexo 9). Consulta previa recomendada.")
    return {"status": status, "zone": key, "label": decision.label, "text": text, "articles": decision.articles,
            "parameters": params, "source": SOURCES["zoneamento"], "confidence": "alta" if decision.status != "conditioned" or key in PORTE_ZONES else "media"}


def buildable_area(lot_m2: float | None, parameters: dict) -> dict | None:
    """Área maxima de galpão térreo pela taxa de ocupacao (faixa do Anexo 6)."""
    if not lot_m2:
        return None
    to = parameters.get("taxa_ocupacao_max") or parameters.get("taxa_ocupacao_max_range")
    perm = parameters.get("taxa_permeabilidade_min") or parameters.get("taxa_permeabilidade_min_range")
    if to is None:
        return {"text": "A zona não tem taxa de ocupacao cadastrada: consulte o Anexo 6.", "source": SOURCES["zoneamento"]}
    lo, hi = (to, to) if isinstance(to, (int, float)) else to
    if perm is not None:
        # Ocupacao e permeabilidade somam no maximo 100% do lote (galpão térreo).
        perm_hi = perm if isinstance(perm, (int, float)) else perm[1]
        hi = min(hi, 1 - perm_hi)
        lo = min(lo, hi)
    out = {"min_m2": round(lot_m2 * lo), "max_m2": round(lot_m2 * hi), "taxa_ocupacao": [lo, hi],
           "text": f"Galpão térreo de {round(lot_m2*lo):,} a {round(lot_m2*hi):,} m² (taxa de ocupacao {lo:.0%}-{hi:.0%}).".replace(",", "."),
           "source": "PDPA Anexo 6 - Quadro 2 (faixa; o valor exato depende da macroárea)"}
    if perm is not None:
        p = perm if isinstance(perm, (int, float)) else perm[1]
        out["text"] += f" Deixe ao menos {p:.0%} do lote permeável."
    return out


def risk_verdict(flood_class: str | None, slide_class: str | None, slope_p90: float | None) -> dict:
    items = []
    worst = "sim"
    for name, cls in (("Inundação", flood_class), ("Deslizamento", slide_class)):
        if cls == "Alta":
            items.append(f"{name}: suscetibilidade ALTA na carta oficial.")
            worst = "nao"
        elif cls == "Média":
            items.append(f"{name}: suscetibilidade média na carta oficial.")
            worst = "condicionado" if worst == "sim" else worst
        else:
            items.append(f"{name}: baixa ou não mapeada.")
    if slope_p90 is not None:
        if slope_p90 > 30:
            items.append(f"Relevo acidentado (p90 {slope_p90:.0f}%): terraplenagem cara para laje de galpão.")
            worst = "condicionado" if worst == "sim" else worst
        else:
            items.append(f"Relevo {'plano' if slope_p90 <= 15 else 'moderado'} (p90 {slope_p90:.0f}%).")
    return {"status": worst, "items": items, "source": f"{SOURCES['risco']}; {SOURCES['relevo']}",
            "confidence": "alta" if flood_class or slide_class else "media"}


def logistics_verdict(road_m: float | None, road_name: str | None, new_nearby: int, new_nearby_m2: float) -> dict:
    items = []
    status = "sim"
    if road_m is None:
        items.append("Distância à rodovia indisponível.")
        status = "condicionado"
    else:
        items.append(f"{road_m/1000:.1f} km até {road_name or 'rodovia/via principal'}.")
        if road_m > ROAD_FAR_M:
            status = "nao"
        elif road_m > ROAD_GOOD_M:
            status = "condicionado"
    if new_nearby:
        items.append(f"{new_nearby} galpões novo(s) num raio de {DEMAND_RADIUS_M/1000:.0f} km "
                     f"({new_nearby_m2:,.0f} m² desde 2019): há demanda por perto.".replace(",", "."))
    else:
        items.append(f"Nenhum galpão novo detectado num raio de {DEMAND_RADIUS_M/1000:.0f} km desde 2019.")
    return {"status": status, "items": items, "source": f"{SOURCES['rodovias']}; {SOURCES['galpoes']}",
            "confidence": "media"}


def overall(*verdicts: dict) -> dict:
    statuses = [v["status"] for v in verdicts]
    if "nao" in statuses:
        s, t = "nao", "Não recomendado sem resolver os pontos em vermelho."
    elif "condicionado" in statuses or "verificar" in statuses:
        s, t = "condicionado", "Possível, com as condicoes indicadas. Faça consulta prévia na prefeitura."
    else:
        s, t = "sim", "Bom candidato para galpão. Confirme com consulta prévia e sondagem."
    return {"status": s, "text": t}


# ---------------------------------------------------------------------------
# Banco
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS geo.warehouse_footprints (
    id SERIAL PRIMARY KEY,
    year_before INTEGER NOT NULL,
    year_after INTEGER NOT NULL,
    status TEXT NOT NULL,
    confidence TEXT NOT NULL,
    area_m2 DOUBLE PRECISION NOT NULL,
    sources TEXT[] NOT NULL,
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    geom geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warehouse_footprints_gist ON geo.warehouse_footprints USING gist (geom);
CREATE TABLE IF NOT EXISTS geo.main_roads (
    id BIGINT PRIMARY KEY,
    name TEXT,
    ref TEXT,
    highway TEXT,
    geom geometry(LineString, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_main_roads_gist ON geo.main_roads USING gist (geom);
"""


def import_footprints(geojson_path: str | Path, settings=None) -> int:
    from sqlalchemy import text

    from .config import load_settings
    from .db import db_engine

    data = json.loads(Path(geojson_path).read_text())
    years = Path(geojson_path).stem.split("_")[1:3]
    with db_engine(settings or load_settings()) as engine, engine.begin() as conn:
        conn.execute(text(SCHEMA))
        conn.execute(text("DELETE FROM geo.warehouse_footprints WHERE year_before=:b AND year_after=:a"),
                     {"b": int(years[0]), "a": int(years[1])})
        for f in data["features"]:
            p = f["properties"]
            conn.execute(text("""INSERT INTO geo.warehouse_footprints
                (year_before, year_after, status, confidence, area_m2, sources, evidence, geom)
                VALUES (:b, :a, :status, :confidence, :area, :sources, CAST(:ev AS JSONB),
                        ST_SetSRID(ST_GeomFromGeoJSON(:g), 4326))"""),
                         {"b": int(years[0]), "a": int(years[1]), "status": p["status"], "confidence": p["confidence"],
                          "area": p["area_m2"], "sources": p["sources"], "ev": json.dumps(p.get("evidence", [])),
                          "g": json.dumps(f["geometry"])})
    return len(data["features"])


def import_main_roads(settings=None) -> int:
    from sqlalchemy import text

    from .cep_neighborhoods import _overpass
    from .config import load_settings
    from .db import db_engine

    settings = settings or load_settings()
    with db_engine(settings) as engine:
        with engine.connect() as conn:
            w, s, e, n = conn.execute(text(
                "SELECT ST_XMin(b), ST_YMin(b), ST_XMax(b), ST_YMax(b) FROM (SELECT ST_Extent(geom) b FROM geo.city_boundary) x")).one()
        data = _overpass(f'[out:json][timeout:180];way["highway"~"^(motorway|trunk|primary)$"]({s},{w},{n},{e});out geom tags;')
        with engine.begin() as conn:
            conn.execute(text(SCHEMA))
            conn.execute(text("TRUNCATE geo.main_roads"))
            count = 0
            for el in data.get("elements", []):
                pts = el.get("geometry") or []
                if len(pts) < 2:
                    continue
                wkt = "LINESTRING(" + ",".join(f"{p['lon']} {p['lat']}" for p in pts) + ")"
                tags = el.get("tags", {})
                conn.execute(text("INSERT INTO geo.main_roads VALUES (:id, :name, :ref, :hw, ST_GeomFromText(:wkt, 4326))"),
                             {"id": el["id"], "name": tags.get("name"), "ref": tags.get("ref"), "hw": tags.get("highway"), "wkt": wkt})
                count += 1
    return count


SITE_SQL = """
WITH p AS (SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) g)
SELECT
  (SELECT zona FROM geo.zoning z, p WHERE ST_Intersects(z.geom, p.g) LIMIT 1) AS zone,
  (SELECT susceptibility_class FROM geo.official_susceptibility o, p WHERE o.process_type='Inundação'
     AND ST_Intersects(o.geom, p.g) ORDER BY CASE susceptibility_class WHEN 'Alta' THEN 0 WHEN 'Média' THEN 1 ELSE 2 END LIMIT 1) AS flood,
  (SELECT susceptibility_class FROM geo.official_susceptibility o, p WHERE o.process_type='Deslizamento'
     AND ST_Intersects(o.geom, p.g) ORDER BY CASE susceptibility_class WHEN 'Alta' THEN 0 WHEN 'Média' THEN 1 ELSE 2 END LIMIT 1) AS slide,
  (SELECT i.slope_p90_pct FROM geo.grid_h3 h JOIN geo.risk_inputs i USING (h3_id), p WHERE ST_Intersects(h.geom, p.g) LIMIT 1) AS slope_p90,
  (SELECT ST_Distance(r.geom::geography, p.g::geography) FROM geo.main_roads r, p ORDER BY r.geom <-> p.g LIMIT 1) AS road_m,
  (SELECT COALESCE(r.ref, r.name) FROM geo.main_roads r, p ORDER BY r.geom <-> p.g LIMIT 1) AS road_name,
  (SELECT count(*) FROM geo.warehouse_footprints w, p WHERE w.status='novo'
     AND ST_DWithin(w.geom::geography, p.g::geography, :radius)) AS new_nearby,
  (SELECT COALESCE(sum(area_m2), 0) FROM geo.warehouse_footprints w, p WHERE w.status='novo'
     AND ST_DWithin(w.geom::geography, p.g::geography, :radius)) AS new_nearby_m2
"""


def site_check_from_row(row: dict, lot_m2: float | None = None) -> dict:
    zoning = zoning_verdict(row.get("zone"))
    risk = risk_verdict(row.get("flood"), row.get("slide"), row.get("slope_p90"))
    logistics = logistics_verdict(row.get("road_m"), row.get("road_name"), int(row.get("new_nearby") or 0),
                                  float(row.get("new_nearby_m2") or 0))
    return {"overall": overall(zoning, risk, logistics), "zoning": zoning, "risk": risk, "logistics": logistics,
            "buildable": buildable_area(lot_m2, zoning.get("parameters", {})),
            "disclaimer": "Triagem automática. Não substitui consulta prévia, certidão de uso do solo, sondagem nem projeto."}
