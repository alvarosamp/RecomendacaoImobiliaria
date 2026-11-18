from recomendacao_imobiliaria.cnpj_collector import filter_rows


def _row(mun="5049", sit="02", cnae="5211701"):
    r = [""] * 30
    r[0], r[1], r[2], r[5], r[11], r[13], r[14], r[20] = "12345678", "0001", "90", sit, cnae, "RUA", "DAS FLORES", mun
    return r


def test_filters_city_active_and_cnae():
    rows = list(filter_rows([_row(), _row(mun="1234"), _row(sit="08"), _row(cnae="4711302"), _row(cnae="2512800")]))
    assert [r["tipo"] for r in rows] == ["logistica", "industria"]
    assert rows[0]["cnpj"] == "12345678000190" and rows[0]["logradouro"] == "RUA DAS FLORES"


def test_match_streets_by_normalized_name():
    from recomendacao_imobiliaria.cnpj_collector import match_streets
    rows = [{"cnpj": "1", "logradouro": "AVENIDA PREFEITO OLAVO GOMES DE OLIVEIRA"}, {"cnpj": "2", "logradouro": "RUA INEXISTENTE"}]
    streets = [{"name": "Avenida Prefeito Olavo Gomes de Oliveira", "coords": [(0, 0), (1, 1)]}]
    out = match_streets(rows, streets)
    assert [r["cnpj"] for r in out] == ["1"] and out[0]["lines"] == [[(0, 0), (1, 1)]]


def test_autonomous_trucker_does_not_confirm_warehouse():
    from recomendacao_imobiliaria.cnpj_collector import confirms_warehouse
    assert not confirms_warehouse("4930202") and confirms_warehouse("5211701") and confirms_warehouse("2512800")
