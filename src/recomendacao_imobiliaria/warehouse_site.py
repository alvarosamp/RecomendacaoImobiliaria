"""Avaliacao de terreno para construtor: plano diretor, risco oficial, acesso e demanda.

Vale para qualquer obra (residencial, comercial, misto ou galpao/industria) e
responde, em linguagem simples e com fonte em cada item:
* "O plano diretor permite este uso aqui?" (zoneamento do PDPA, Lei 6.476/2021)
* "Quanto posso construir?" (taxa de ocupacao e coeficiente de aproveitamento)
* "O terreno ajuda?" (carta SGB/CPRM, declividade do DEM)
* "A localizacao faz sentido?" (acesso a via principal; para galpao, demanda logistica)

Nada aqui substitui consulta previa na prefeitura nem projeto: e triagem.
"""
from __future__ import annotations

import json
from pathlib import Path

from .plan_director import evaluate_plan_compatibility, normalize_zone

USES = {
    "residencial": "residencial",
    "comercial": "comercial",
    "misto": "uso misto",
    "industrial": "galpão/indústria",
}
PORTE_ZONES = {"ZEP", "ZEEP"}
ROAD_GOOD_M, ROAD_FAR_M = 2_000, 6_000
DEMAND_RADIUS_M = 3_000

SOURCES = {
    "zoneamento": "Prefeitura de Pouso Alegre - PDPA, Lei 6.476/2021, Mapa 4 (KML oficial) e Anexos 6, 8 e 9",
    "risco": "SGB/CPRM - Cartas de suscetibilidade a movimentos gravitacionais de massa e inundação",
    "relevo": "Copernicus DEM GLO-30 (Planetary Computer); é modelo de superfície e superestima a declividade sob prédios e árvores",
    "rodovias": "OpenStreetMap (highway=motorway|trunk|primary)",
    "galpoes": "Microsoft Global ML Building Footprints + OSM + Sentinel-2 + CNPJ da Receita (detecção Urbia)",
}


def _range(params: dict, key: str):
    value = params.get(key) if params.get(key) is not None else params.get(f"{key}_range")
    if value is None:
        return None
    return (value, value) if isinstance(value, (int, float)) else tuple(value)


def zoning_verdict(zone: str | None, use: str = "industrial") -> dict:
    """Semáforo do uso pretendido para a zona do PDPA."""
    label = USES.get(use, use)
    key = normalize_zone(zone) if zone else None
    if not key:
        return {"status": "verificar", "zone": None, "label": "Fora das zonas urbanas mapeadas",
                "text": "O ponto não cai em nenhuma zona do Mapa 4. Pode ser área rural ou de expansão: confirme na prefeitura.",
                "source": SOURCES["zoneamento"], "confidence": "media", "parameters": {}}
    decision = evaluate_plan_compatibility(key, use)
    if decision.status == "blocked":
        status, text = "nao", f"{decision.label}: o PDPA não admite {label} nesta zona."
    elif use == "industrial" and key in PORTE_ZONES:
        status, text = "sim", (f"{decision.label}: zona feita para empreendimentos de porte. "
                               "Ainda exige licença, classe de incomodidade (Anexo 9) e, em ZEEP, estudo de impacto.")
    elif decision.status == "allowed":
        status, text = "sim", f"{decision.label}: {label} é permitido nesta zona, respeitando os parâmetros do Anexo 6."
    else:
        status, text = "condicionado", (f"{decision.label}: {label} é possível conforme a atividade "
                                        "(Quadros 4B/4C) e a incomodidade (Anexo 9). Consulta prévia recomendada.")
    return {"status": status, "zone": key, "label": decision.label, "use": use, "text": text,
            "articles": decision.articles, "parameters": decision.parameters, "source": SOURCES["zoneamento"],
            "confidence": "media" if status == "condicionado" else "alta"}


def buildable_area(lot_m2: float | None, parameters: dict, use: str = "industrial") -> dict | None:
    """Projeção máxima (taxa de ocupação) e, fora do galpão térreo, área construída (coeficiente)."""
    if not lot_m2:
        return None
    to, perm = _range(parameters, "taxa_ocupacao_max"), _range(parameters, "taxa_permeabilidade_min")
    if to is None:
        return {"text": "A zona não tem taxa de ocupação cadastrada: consulte o Anexo 6.", "source": SOURCES["zoneamento"]}
    lo, hi = to
    if perm is not None:
        # Ocupação e permeabilidade somam no máximo 100% do lote.
        hi = min(hi, 1 - perm[1])
        lo = min(lo, hi)
    fmt = lambda v: f"{round(v):,}".replace(",", ".")
    out = {"min_m2": round(lot_m2 * lo), "max_m2": round(lot_m2 * hi), "taxa_ocupacao": [lo, hi],
           "source": "PDPA Anexo 6 - Quadro 2 (faixa; o valor exato depende da macroárea)"}
    if use == "industrial":
        out["text"] = f"Galpão térreo de {fmt(lot_m2*lo)} a {fmt(lot_m2*hi)} m² (taxa de ocupação {lo:.0%}-{hi:.0%})."
    else:
        out["text"] = f"Projeção no térreo de {fmt(lot_m2*lo)} a {fmt(lot_m2*hi)} m² (taxa de ocupação {lo:.0%}-{hi:.0%})."
        ca_basic, ca_max = _range(parameters, "ca_basico"), _range(parameters, "ca_maximo")
        if ca_basic:
            out["area_basica_m2"] = round(lot_m2 * ca_basic[1])
            out["text"] += f" Área construída até {fmt(lot_m2*ca_basic[1])} m² sem contrapartida (CA básico {ca_basic[1]:g})"
            if ca_max:
                out["area_maxima_m2"] = round(lot_m2 * ca_max[1])
                out["text"] += f", até {fmt(lot_m2*ca_max[1])} m² com outorga onerosa (CA máximo {ca_max[1]:g})"
            out["text"] += "."
    if perm is not None:
        out["text"] += f" Deixe ao menos {perm[1]:.0%} do lote permeável."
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
            items.append(f"Relevo acidentado (declividade de até {slope_p90:.0f}% na maior parte do terreno): terraplenagem e contenções encarecem a obra.")
            worst = "condicionado" if worst == "sim" else worst
        else:
            items.append(f"Relevo {'plano' if slope_p90 <= 15 else 'moderado'} (declividade de até {slope_p90:.0f}% na maior parte do terreno).")
    return {"status": worst, "items": items, "source": f"{SOURCES['risco']}; {SOURCES['relevo']}",
            "confidence": "alta" if flood_class or slide_class else "media"}


def logistics_verdict(road_m: float | None, road_name: str | None, new_nearby: int, new_nearby_m2: float,
                      use: str = "industrial") -> dict:
    items = []
    status = "sim"
    if road_m is None:
        items.append("Distância à via principal indisponível.")
        status = "condicionado"
    else:
        items.append(f"{road_m/1000:.1f} km até {road_name or 'via principal'}.")
        # Rodovia perto pesa para galpão; para moradia e comércio é só informação.
        if use == "industrial":
            if road_m > ROAD_FAR_M:
                status = "nao"
            elif road_m > ROAD_GOOD_M:
                status = "condicionado"
    if use == "industrial":
        if new_nearby:
            items.append(f"{new_nearby} galpões novos num raio de {DEMAND_RADIUS_M/1000:.0f} km "
                         f"({new_nearby_m2:,.0f} m² desde 2019): há demanda por perto.".replace(",", "."))
        else:
            items.append(f"Nenhum galpão novo detectado num raio de {DEMAND_RADIUS_M/1000:.0f} km desde 2019.")
    return {"status": status, "items": items,
            "source": SOURCES["rodovias"] + (f"; {SOURCES['galpoes']}" if use == "industrial" else ""),
            "confidence": "media"}


COST_CONFIG = Path(__file__).resolve().parents[2] / "config" / "construction_cost.json"
TRUST = {"alta": "confirmado", "media": "provável", "baixa": "precisa de visita"}


def trust_label(confidence: str | None) -> str:
    """Confiança em linguagem de obra: confirmado, provável ou precisa de visita."""
    return TRUST.get(confidence or "", "precisa de visita")


def construction_cost(buildable: dict | None, use: str) -> dict:
    """Custo de obra de referência (CUB) sobre a área que o plano diretor permite construir."""
    ref = (json.loads(COST_CONFIG.read_text(encoding="utf-8")).get("references") or {}).get(use)
    if not ref:
        return {"available": False, "text": "Sem custo de referência verificado para este uso. Peça orçamento."}
    area = None
    if buildable:
        area = buildable.get("area_basica_m2") or buildable.get("max_m2")
    if not area:
        return {"available": False, "text": "Informe a área do lote para estimar o custo de obra."}
    total = round(area * ref["brl_m2"])
    fmt = lambda v: f"{round(v):,}".replace(",", ".")
    text = (f"Obra de {fmt(area)} m² a R$ {fmt(ref['brl_m2'])}/m² ({ref['label']}, {ref['month']}): "
            f"cerca de R$ {fmt(total)}. Não inclui terreno, projetos, taxas nem lucro.")
    if ref.get("stale"):
        text += " Valor desatualizado: confira o CUB do mês."
    return {"available": True, "area_m2": area, "brl_m2": ref["brl_m2"], "total_brl": total, "month": ref["month"],
            "label": ref["label"], "source": ref["source"], "stale": bool(ref.get("stale")), "text": text}


VIABILITY_CONFIG = Path(__file__).resolve().parents[2] / "config" / "viability.json"


def viability(use: str, built_m2: float | None, land_brl: float | None, sale_brl_m2: float | None,
              cost_brl_m2: float | None, *, sellable_share: float | None = None,
              other_costs_share: float | None = None) -> dict:
    """Margem estimada da obra: receita de venda menos obra (com outros custos) e terreno."""
    if not sale_brl_m2 or not built_m2:
        return {"available": False, "text": "Informe a área construída e o preço de venda do m² para ver a margem."}
    if cost_brl_m2 is None:
        return {"available": False, "text": "Informe o custo da obra por m² (o CUB já vem preenchido na ficha)."}
    try:
        cfg = json.loads(VIABILITY_CONFIG.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            raise ValueError("config invalida")
    except (OSError, ValueError):
        return {"available": False, "text": "Parâmetros de viabilidade indisponíveis no momento (arquivo de configuração ausente ou inválido)."}
    p = (cfg.get("uses") or {}).get(use) or {}
    share = sellable_share if sellable_share is not None else p.get("sellable_share", 0.85)
    other = other_costs_share if other_costs_share is not None else p.get("other_costs_share", 0.12)
    validated = bool(p.get("validated", False))
    if share <= 0:
        return {"available": False, "text": "Parâmetro inválido: a parcela vendável da área construída deve ser maior que zero."}
    land = land_brl or 0
    cost_m2 = cost_brl_m2
    cost = built_m2 * cost_m2 * (1 + other) + land
    revenue = built_m2 * share * sale_brl_m2
    margin = revenue - cost
    pct = round(margin / revenue, 6) if revenue else 0.0
    revenue_low = revenue * 0.9
    pct_low = round((revenue_low - cost) / revenue_low, 6) if revenue_low else 0.0
    if pct > cfg.get("green_above", 0.20):
        status = "sim"
    elif pct >= cfg.get("yellow_from", 0.10):
        status = "condicionado"
    else:
        status = "nao"
    fmt = lambda v: f"{round(v):,}".replace(",", ".")
    text = (f"Receita estimada de R$ {fmt(revenue)} contra custo de R$ {fmt(cost)}: margem de {pct * 100:.1f}%"
            f" (R$ {fmt(margin)}). Se o preço cair 10%, a margem vai a {pct_low * 100:.1f}%. É uma estimativa, não garantia de lucro.")
    if not validated:
        text += " Parâmetros ainda não validados para este uso."
    return {"available": True, "text": text, "revenue_brl": round(revenue), "cost_brl": round(cost),
            "margin_brl": round(margin), "margin_pct": pct, "status": status,
            "margin_pct_if_price_drops_10": pct_low,
            "assumptions": {"sellable_share": share, "other_costs_share": other, "validated": validated}}


def overall(*verdicts: dict) -> dict:
    statuses = [v["status"] for v in verdicts]
    if "nao" in statuses:
        s, t = "nao", "Não recomendado sem resolver os pontos em vermelho."
    elif "condicionado" in statuses or "verificar" in statuses:
        s, t = "condicionado", "Possível, com as condições indicadas. Faça consulta prévia na prefeitura."
    else:
        s, t = "sim", "Bom candidato para a obra. Confirme com consulta prévia e sondagem."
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
ALTER TABLE geo.warehouse_footprints ADD COLUMN IF NOT EXISTS observed_at DATE NOT NULL DEFAULT CURRENT_DATE;
ALTER TABLE geo.warehouse_footprints ADD COLUMN IF NOT EXISTS new_since_last BOOLEAN NOT NULL DEFAULT FALSE;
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


def site_check_from_row(row: dict, lot_m2: float | None = None, use: str = "industrial") -> dict:
    zoning = zoning_verdict(row.get("zone"), use)
    risk = risk_verdict(row.get("flood"), row.get("slide"), row.get("slope_p90"))
    logistics = logistics_verdict(row.get("road_m"), row.get("road_name"), int(row.get("new_nearby") or 0),
                                  float(row.get("new_nearby_m2") or 0), use)
    buildable = buildable_area(lot_m2, zoning.get("parameters", {}), use)
    for v in (zoning, risk, logistics):
        v["trust"] = trust_label(v.get("confidence"))
    return {"overall": overall(zoning, risk, logistics), "zoning": zoning, "risk": risk, "logistics": logistics,
            "use": use, "buildable": buildable, "cost": construction_cost(buildable, use),
            "disclaimer": "Triagem automática. Não substitui consulta prévia, certidão de uso do solo, sondagem nem projeto."}
