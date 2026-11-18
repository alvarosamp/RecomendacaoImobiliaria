from recomendacao_imobiliaria.cnes_collector import POUSO_ALEGRE_MUN_CODE, parse_open_data


def test_municipality_is_pouso_alegre():
    assert POUSO_ALEGRE_MUN_CODE == "315250"


def test_parse_open_data_classifies_and_filters():
    base = {"nome_fantasia": "X", "latitude_estabelecimento_decimo_grau": -22.2, "longitude_estabelecimento_decimo_grau": -45.9}
    rows = parse_open_data([{**base, "codigo_tipo_unidade": 5}, {**base, "codigo_tipo_unidade": 43}, {**base, "codigo_tipo_unidade": 2},
                            {**base, "codigo_tipo_unidade": 22}, {"codigo_tipo_unidade": 5, "nome_fantasia": "sem coordenada"}])
    assert [r["subcategory"] for r in rows] == ["hospital", "pharmacy", "clinic"]
