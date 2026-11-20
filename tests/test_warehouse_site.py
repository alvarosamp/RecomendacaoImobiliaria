from recomendacao_imobiliaria.warehouse_site import (
    buildable_area, logistics_verdict, overall, risk_verdict, site_check_from_row, zoning_verdict,
)


def test_zoning_porte_residential_and_outside():
    assert zoning_verdict("ZEP")["status"] == "sim"
    assert zoning_verdict("ZER")["status"] == "nao"
    assert zoning_verdict("ZEPAM1")["status"] == "nao"
    assert zoning_verdict("ZM2")["status"] == "condicionado"
    assert zoning_verdict(None)["status"] == "verificar"


def test_buildable_uses_occupation_range():
    b = buildable_area(10_000, zoning_verdict("ZEP")["parameters"])
    assert (b["min_m2"], b["max_m2"]) == (7500, 8500)
    assert buildable_area(None, {}) is None


def test_risk_and_logistics():
    assert risk_verdict("Alta", None, 5)["status"] == "nao"
    assert risk_verdict("Baixa", "Média", 10)["status"] == "condicionado"
    assert risk_verdict(None, None, 40)["status"] == "condicionado"
    assert logistics_verdict(800, "BR-381", 2, 5000)["status"] == "sim"
    assert logistics_verdict(9000, None, 0, 0)["status"] == "nao"


def test_overall_worst_wins():
    assert overall({"status": "sim"}, {"status": "condicionado"})["status"] == "condicionado"
    assert overall({"status": "sim"}, {"status": "nao"})["status"] == "nao"
    r = site_check_from_row({"zone": "ZEP", "flood": "Baixa", "slide": "Baixa", "slope_p90": 8,
                             "road_m": 500, "road_name": "BR-381", "new_nearby": 3, "new_nearby_m2": 9000}, 20000)
    assert r["overall"]["status"] == "sim" and r["buildable"]["max_m2"] == 17000
    assert all(r[k]["source"] for k in ("zoning", "risk", "logistics"))


def test_residential_use_and_built_area():
    z = zoning_verdict("ZER", "residencial")
    assert z["status"] in ("sim", "condicionado")
    assert zoning_verdict("ZEPAM1", "residencial")["status"] == "nao"
    b = buildable_area(1000, zoning_verdict("ZEIS1", "residencial")["parameters"], "residencial")
    assert b["area_basica_m2"] == 2500 and b["area_maxima_m2"] == 3000
    r = site_check_from_row({"zone": "ZM2", "road_m": 9000}, 500, "residencial")
    assert r["logistics"]["status"] == "sim"  # rodovia longe nao penaliza moradia


def test_custo_de_obra_usa_cub_e_nao_inventa_para_uso_sem_referencia():
    from recomendacao_imobiliaria.warehouse_site import buildable_area, construction_cost, trust_label
    b = buildable_area(1000, {"taxa_ocupacao_max": 0.6, "ca_basico": 1.0}, "residencial")
    cost = construction_cost(b, "residencial")
    assert cost["available"] and cost["area_m2"] == 1000 and cost["total_brl"] == round(1000 * cost["brl_m2"])
    assert construction_cost(b, "comercial")["available"] is False
    assert construction_cost(None, "residencial")["available"] is False
    assert construction_cost(buildable_area(1000, {"taxa_ocupacao_max": 0.6}, "industrial"), "industrial")["stale"] is True
    assert [trust_label(c) for c in ("alta", "media", "baixa", None)] == ["confirmado", "provável", "precisa de visita", "precisa de visita"]


from recomendacao_imobiliaria import warehouse_site as _ws
from recomendacao_imobiliaria.warehouse_site import viability


def test_viability_margem_conhecida():
    v = viability("industrial", 1000, 500_000, 6000, 2500, sellable_share=0.85, other_costs_share=0.12)
    assert v["available"] is True
    assert v["revenue_brl"] == 5_100_000 and v["cost_brl"] == 3_300_000 and v["margin_brl"] == 1_800_000
    assert abs(v["margin_pct"] - 1_800_000 / 5_100_000) < 1e-6
    assert v["status"] == "sim"
    assert v["assumptions"]["validated"] is False


def test_viability_sem_preco_nao_divide_por_zero():
    for sale in (None, 0):
        v = viability("residencial", 1000, 0, sale, 2500)
        assert v == {"available": False, "text": "Informe a área construída e o preço de venda do m² para ver a margem."}
    assert viability("residencial", None, 0, 6000, 2500)["available"] is False


def test_viability_semaforo_limites():
    def st(pct):
        # built 1, receita 1000, terreno = 1000*(1-pct)
        return viability("misto", 1, 1000 * (1 - pct), 1000, 0, sellable_share=1.0, other_costs_share=0.0)["status"]
    assert st(0.2001) == "sim"
    assert st(0.20) == "condicionado"
    assert st(0.10) == "condicionado"
    assert st(0.0999) == "nao"


def test_viability_margem_negativa():
    v = viability("residencial", 1000, 5_000_000, 3000, 2500)
    assert v["margin_brl"] < 0 and v["margin_pct"] < 0 and v["status"] == "nao"


def test_viability_queda_de_10():
    v = viability("industrial", 1000, 500_000, 6000, 2500, sellable_share=0.85, other_costs_share=0.12)
    receita = 5_100_000 * 0.9
    assert abs(v["margin_pct_if_price_drops_10"] - (receita - 3_300_000) / receita) < 1e-6


def test_viability_parametros_por_uso(tmp_path, monkeypatch):
    import json
    cfg = json.loads(_ws.VIABILITY_CONFIG.read_text(encoding="utf-8"))
    cfg["uses"]["industrial"].update(sellable_share=0.9, other_costs_share=0.2)
    p = tmp_path / "v.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(_ws, "VIABILITY_CONFIG", p)
    r = viability("residencial", 1000, 0, 6000, 2500)
    i = viability("industrial", 1000, 0, 6000, 2500)
    assert r["assumptions"]["sellable_share"] == 0.85 and i["assumptions"]["sellable_share"] == 0.9
    assert i["assumptions"]["other_costs_share"] == 0.2
    assert r["assumptions"]["validated"] is False and i["assumptions"]["validated"] is False


def _viability_client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.routes import warehouses
    app = FastAPI()
    app.include_router(warehouses.router, prefix="/api")
    return TestClient(app)


def test_viability_endpoint_retorna_margem():
    r = _viability_client().get("/api/warehouses/viability", params={
        "use": "industrial", "built_m2": 1000, "land_brl": 500000, "sale_brl_m2": 6000, "cost_brl_m2": 2500})
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True and body["margin_brl"] == 1_800_000 and body["status"] == "sim"


def test_viability_endpoint_rejeita_negativo():
    c = _viability_client()
    assert c.get("/api/warehouses/viability", params={"built_m2": -1}).status_code == 422
    assert c.get("/api/warehouses/viability", params={"use": "xyz"}).status_code == 422


def test_viability_sem_custo_nao_assume_zero():
    v = viability("residencial", 1000, 0, 6000, None)
    assert v == {"available": False, "text": "Informe o custo da obra por m² (o CUB já vem preenchido na ficha)."}


def test_viability_sellable_share_invalido():
    for s in (0, -0.5):
        v = viability("residencial", 1000, 0, 6000, 2500, sellable_share=s)
        assert v["available"] is False and "inválid" in v["text"]


def test_viability_semaforo_exato():
    # built 1, share 1, outros 0: receita 1000, custo = terreno
    def st(land):
        return viability("misto", 1, land, 1000, 0, sellable_share=1.0, other_costs_share=0.0)
    assert st(800)["margin_pct"] == 0.2 and st(800)["status"] == "condicionado"
    assert st(900)["margin_pct"] == 0.1 and st(900)["status"] == "condicionado"
    assert st(799)["status"] == "sim"
    assert st(901)["status"] == "nao"


def test_viability_endpoint_valida_limites():
    c = _viability_client()
    for params in ({"sellable_share": 1.5}, {"sellable_share": 0}, {"other_costs_share": 1.5},
                   {"land_brl": -1}, {"sale_brl_m2": -1}):
        assert c.get("/api/warehouses/viability", params=params).status_code == 422, params


def _row(**kw):
    base = {"id": 1, "status": "novo", "confidence": "alta", "area_m2": 2000.0, "sources": ["osm"], "evidence": [],
            "year_before": 2019, "year_after": 2026, "geometry": '{"type":"Point","coordinates":[-45.9,-22.2]}',
            "lat": -22.2, "lon": -45.9, "zone": "ZEP", "road_m": 500.0}
    return {**base, **kw}


def test_summary_radar_sem_leitura(monkeypatch):
    from api.routes import warehouses
    from datetime import date
    monkeypatch.setattr(warehouses, "_query", lambda sql, params=None: [
        _row(observed_at=date(2026, 11, 19), new_since_last=False)])
    s = _viability_client().get("/api/warehouses").json()["summary"]["radar"]
    assert s == {"observed_at": "2026-11-19", "new_since_last_count": 0, "new_since_last_area_m2": 0}


def test_summary_radar_com_marcadas_e_banco_antigo(monkeypatch):
    from api.routes import warehouses
    from datetime import date
    monkeypatch.setattr(warehouses, "_query", lambda sql, params=None: [
        _row(observed_at=date(2026, 11, 19), new_since_last=True)])
    body = _viability_client().get("/api/warehouses").json()
    assert body["summary"]["radar"]["new_since_last_count"] == 1
    assert body["features"][0]["properties"]["new_since_last"] is True

    def old(sql, params=None):
        if "new_since_last" in sql:
            from sqlalchemy.exc import ProgrammingError
            raise ProgrammingError("s", {}, Exception("column does not exist"))
        return [_row()]
    monkeypatch.setattr(warehouses, "_query", old)
    r = _viability_client().get("/api/warehouses")
    assert r.status_code == 200
    assert r.json()["summary"]["radar"]["observed_at"] is None


def test_viability_sem_config_nao_quebra(monkeypatch, tmp_path):
    from recomendacao_imobiliaria import warehouse_site as _ws
    monkeypatch.setattr(_ws, "VIABILITY_CONFIG", tmp_path / "nao_existe.json")
    r = viability("residencial", 1000, 0, 6000, 2500)
    assert r["available"] is False and "indisponíveis" in r["text"]
    (tmp_path / "ruim.json").write_text("{nao json")
    monkeypatch.setattr(_ws, "VIABILITY_CONFIG", tmp_path / "ruim.json")
    assert viability("residencial", 1000, 0, 6000, 2500)["available"] is False
