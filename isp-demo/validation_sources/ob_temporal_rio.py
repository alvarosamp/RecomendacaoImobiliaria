"""Open Buildings Temporal no Rio (HISRIO): novo = contratado 2021-09..2022-12 (obra concluida/avancada ate jun/2023, ultima epoca do produto)
x antigo = contratado ate 2018. Janela de 200 m no ponto representativo do poligono. d_pres = presenca 2023 - 2021."""
import csv
import datetime
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import common
import ob_temporal as ob
from rio_hisrio_test import RAW, year_of
from pyproj import Transformer
from shapely.geometry import shape

D = lambda y, m, d: datetime.datetime(y, m, d, tzinfo=datetime.timezone.utc)


def main():
    pts = []
    for f in json.load(open(RAW, encoding='utf-8'))['features']:
        p = f['properties']; d = year_of(p['data_contratacao'])
        if not d or p['status_contratacao'] != 'Contratada' or not f.get('geometry'):
            continue
        grp = 'novo' if D(2021, 9, 1) <= d <= D(2022, 12, 31) else ('antigo' if d.year <= 2018 else None)
        if grp:
            c = shape(f['geometry']).representative_point()
            pts.append({'grupo': grp, 'lat': c.y, 'lng': c.x, 'projeto': p['titulo_projeto_cont']})
    tr = Transformer.from_crs(4326, 32723, always_xy=True)
    mf = {yr: ob.manifests(32723, yr) for yr in ob.YEARS}
    jobs = []
    for p in pts:
        p['x'], p['y'] = tr.transform(p['lng'], p['lat'])
        for yr in (2021, 2023):
            jobs.append((p, yr, ob.find_tile(mf[yr], p['x'], p['y'])[0]))

    def run(j):
        p, yr, url = j
        if not url:
            return None
        try:
            a, n, desc = ob.read_cell(url, p['x'], p['y'])
        except Exception:
            return None
        d = dict(zip(desc, a))
        return float(d['building_presence'].mean()), float(d['building_fractional_count'].sum())
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(run, jobs))
    by = {}
    for (p, yr, _), r in zip(jobs, res):
        by.setdefault(id(p), {})[yr] = r
    rows = []
    for p in pts:
        r = by[id(p)]
        if r.get(2021) and r.get(2023):
            rows.append({'grupo': p['grupo'], 'projeto': p['projeto'], 'd_pres': r[2023][0] - r[2021][0], 'd_cnt': r[2023][1] - r[2021][1]})
    with open(common.OUT / 'ob_temporal_rio.csv', 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    y = [int(r['grupo'] == 'novo') for r in rows]
    print(sum(y), 'novo,', len(y) - sum(y), 'antigo')
    for k in ('d_pres', 'd_cnt'):
        a, lo, hi, n = common.auc_ci(y, [r[k] for r in rows])
        print(f'{k} AUC {a:.2f} IC90 {lo:.2f}-{hi:.2f}')


if __name__ == '__main__':
    main()
