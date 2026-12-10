"""Monta data/field/verdade_publica.csv (ponto;lat;lng;cidade;tipo;fonte_url;data_fonte;confianca) so com fontes publicas oficiais.
  - Rio (HISRIO/Data.Rio, camada contratacoes): 'obra_nova_2021_2026' = contratado 2021-09-01..2025-06-30 (status Contratada);
    'sem_obra_nova_esperada' = contratado ate 2018 (controle). confianca media: data de contrato nao e data de obra.
  - Niteroi (SIGeo, camada MCMV): status 'Andamento' = obra em curso. confianca alta para obra nova (status oficial), mas sem data de inicio.
Cada linha traz tambem area_m2 do poligono no arquivo auxiliar data/validation/verdade_publica_poligonos.csv (nao usado no CSV principal).
"""
import csv
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common
from rio_hisrio_test import RAW as RIO_RAW, year_of
from shapely.geometry import shape

OUT = common.ROOT / 'data' / 'field' / 'verdade_publica.csv'
RIO_URL = 'https://pgeo3.rio.rj.gov.br/arcgis/rest/services/Hosted/BD_HISRIO_CFPH_v2_PUBLICO/FeatureServer/1'
NIT_URL = 'https://sig.niteroi.rj.gov.br/server/rest/services/Hosted/NGP_SMHRF_GESTAO_A_MCMV_PUBLICO/FeatureServer/0'


def build():
    rows = []
    D = lambda y, m, d: datetime.datetime(y, m, d, tzinfo=datetime.timezone.utc)
    n = {'rio': 0, 'nit': 0}
    for f in json.load(open(RIO_RAW, encoding='utf-8'))['features']:
        p = f['properties']; d = year_of(p['data_contratacao'])
        if not d or p['status_contratacao'] != 'Contratada' or not f.get('geometry'):
            continue
        if D(2021, 9, 1) <= d <= D(2025, 6, 30):
            tipo = 'obra_nova_2021_2026'
        elif d.year <= 2018:
            tipo = 'sem_obra_nova_esperada'
        else:
            continue
        g = shape(f['geometry']); c = g.representative_point()
        n['rio'] += 1
        rows.append({'ponto': f'RIO-{n["rio"]:03d}', 'lat': round(c.y, 6), 'lng': round(c.x, 6), 'cidade': 'rio-de-janeiro', 'tipo': tipo,
                     'fonte_url': RIO_URL, 'data_fonte': d.date().isoformat(), 'confianca': 'media'})
    for f in json.load(open('D:/isp-data/validation/niteroi_mcmv.geojson', encoding='utf-8'))['features']:
        p = f['properties']
        if not f.get('geometry') or not (p.get('tx_status') or '').startswith(('Andamento', '99', 'Poço')) and 'Andamento' not in (p.get('tx_status') or ''):
            continue
        if 'Aguardando' in (p.get('tx_status') or ''):
            continue
        if 'Parali' in (p.get('tx_status') or '') or 'Paraliz' in (p.get('tx_status') or ''):
            continue
        c = shape(f['geometry']).representative_point(); n['nit'] += 1
        rows.append({'ponto': f'NIT-{n["nit"]:03d}', 'lat': round(c.y, 6), 'lng': round(c.x, 6), 'cidade': 'niteroi', 'tipo': 'obra_nova_2021_2026',
                     'fonte_url': NIT_URL, 'data_fonte': '2026-12-09 (consulta)', 'confianca': 'alta'})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, ['ponto', 'lat', 'lng', 'cidade', 'tipo', 'fonte_url', 'data_fonte', 'confianca'], delimiter=';')
        w.writeheader(); w.writerows(rows)
    return rows


if __name__ == '__main__':
    r = build()
    import collections
    print(len(r), 'linhas', collections.Counter((x['cidade'], x['tipo']) for x in r), '->', OUT)
