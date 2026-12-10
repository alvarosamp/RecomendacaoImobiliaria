"""Rio (HISRIO): sinais alternativos do cache Sentinel-2 em poligonos 'novo' (contratados 2021-09..2025-06) x 'antigo' (<=2018).
Pixels de 20 m DENTRO do poligono (nao da celula de 200 m). Reporta AUC com IC90 (bootstrap)."""
import csv
import datetime
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import cache_signals as cs
import common
from rio_hisrio_test import RAW, year_of
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform as sh_transform
import shapely

city = 'rio-de-janeiro'


def main():
    tr = Transformer.from_crs(4326, cs.city_epsg(city), always_xy=True)
    feats = json.load(open(RAW, encoding='utf-8'))['features']
    rows = []
    D = lambda y, m, d: datetime.datetime(y, m, d, tzinfo=datetime.timezone.utc)
    for f in feats:
        p = f['properties']; d = year_of(p['data_contratacao'])
        if not d or p['status_contratacao'] != 'Contratada' or not f.get('geometry'):
            continue
        grp = 'novo' if D(2021, 9, 1) <= d <= D(2025, 6, 30) else ('antigo' if d.year <= 2018 else None)
        if not grp:
            continue
        g = sh_transform(tr.transform, shape(f['geometry']))
        if g.area < 400:
            continue
        minx, miny, maxx, maxy = g.bounds
        xs, ys = np.meshgrid(np.arange(minx, maxx, 20) + 10, np.arange(miny, maxy, 20) + 10)
        xs, ys = xs.ravel(), ys.ravel()
        m = shapely.contains_xy(g, xs, ys)
        if m.sum() < 4:
            continue
        ft = cs.features(cs.sample(city, xs[m], ys[m]))
        if ft:
            rows.append({'grupo': grp, 'projeto': p['titulo_projeto_cont'], 'area_m2': int(g.area), **ft})
    out = common.OUT / 'rio_signals_test.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    y = [int(r['grupo'] == 'novo') for r in rows]
    print(f'{sum(y)} novo, {len(y) - sum(y)} antigo')
    for k in [k for k in rows[0] if k not in ('grupo', 'projeto', 'n_px')]:
        sign = -1 if k in ('dNDVI_mean', 'dNDVI_p10', 'dNDVI_med') else 1
        a, lo, hi, n = common.auc_ci(y, [sign * r[k] for r in rows], n_boot=500)
        print(f'{k:20s} AUC {a:.2f} IC90 {lo:.2f}-{hi:.2f}')


if __name__ == '__main__':
    main()
