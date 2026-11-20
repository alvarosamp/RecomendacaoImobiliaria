from datetime import date

from shapely.geometry import box

from recomendacao_imobiliaria.warehouse_radar import mark_new_since_last, write_reading


def _f(x0, x1):
    return {"geometry": box(x0, 0, x1, 1)}


def test_mark_new_since_last_sem_leitura_anterior():
    out = mark_new_since_last([], [_f(0, 1), _f(2, 3)])
    assert [f["new_since_last"] for f in out] == [False, False]


def test_mark_new_since_last_detecta_nova():
    out = mark_new_since_last([_f(0, 1)], [_f(0, 1), _f(5, 6)])
    assert [f["new_since_last"] for f in out] == [False, True]


def test_mark_new_since_last_ignora_mesma_pegada():
    out = mark_new_since_last([_f(0, 1)], [_f(0.1, 1.1)])  # 90% sobreposta
    assert out[0]["new_since_last"] is False


def test_mark_new_since_last_so_marca_status_novo():
    cur = [{"geometry": box(5, 0, 6, 1), "properties": {"status": "existente"}},
           {"geometry": box(7, 0, 8, 1), "properties": {"status": "novo"}}]
    out = mark_new_since_last([_f(0, 1)], cur)
    assert [f["new_since_last"] for f in out] == [False, True]


def test_write_reading_preserva_outro_par_de_anos():
    conn = FakeConn()
    conn.rows = [{"b": 2018, "a": 2020}]
    write_reading(conn, [], 2019, 2026, date(2026, 11, 19))
    assert conn.rows == [{"b": 2018, "a": 2020}]


class FakeConn:
    def __init__(self):
        self.rows, self.sql = [], []

    def execute(self, stmt, params=None):
        s = str(stmt)
        self.sql.append(s)
        if s.lstrip().upper().startswith("DELETE"):
            self.rows = [r for r in self.rows if (r["b"], r["a"]) != (params["b"], params["a"])]
        elif s.lstrip().upper().startswith("INSERT"):
            self.rows.append(params)


def test_radar_nao_duplica_no_mesmo_dia():
    feats = [{"geometry": box(0, 0, 1, 1), "properties": {"status": "novo", "confidence": "alta", "area_m2": 1500.0,
                                                          "sources": ["osm"], "evidence": []}, "new_since_last": True}]
    conn = FakeConn()
    for _ in range(2):
        write_reading(conn, feats, 2019, 2026, date(2026, 11, 19))
    assert len(conn.rows) == 1
    assert conn.rows[0]["new"] is True and conn.rows[0]["obs"] == date(2026, 11, 19)
