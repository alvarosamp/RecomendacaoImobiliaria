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
