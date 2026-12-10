"""Google Open Buildings 2.5D Temporal (2016-2023, GCS publico, sem conta) vs rotulos.

Para cada ponto le a janela de 200 m dos GeoTIFFs de 2021, 2022 e 2023 (0,5 m; bandas: presenca, contagem, altura)
e mede a mudanca. O produto de 2021 e a linha de base mais proxima de ago/2021; 2023 e a ultima epoca disponivel
(so cobre 2021->2023, nao ate 2026). Saida: data/validation/ob_temporal.csv
"""
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import common

B = 'https://storage.googleapis.com/open-buildings-temporal-data/v1'
LIST = 'https://storage.googleapis.com/storage/v1/b/open-buildings-temporal-data/o?prefix=v1/manifests/&maxResults=1000'
YEARS = (2021, 2022, 2023)


def jget(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.load(r)


def manifests(epsg, year):
    names = [o['name'] for o in jget(LIST)['items'] if f'_EPSG_{epsg}_{year}_06_30' in o['name']]
    return [jget(f'https://storage.googleapis.com/open-buildings-temporal-data/{n}') for n in names]


def find_tile(mfs, x, y):
    for m in mfs:
        prefix = m['uriPrefix'].replace('gs://open-buildings-temporal-data/', 'https://storage.googleapis.com/open-buildings-temporal-data/')
        for ts in m['tilesets']:
            for s in ts['sources']:
                t, d = s['affineTransform'], s['dimensions']
                x0, y0 = t['translateX'], t['translateY']
                if x0 <= x < x0 + d['width'] * t['scaleX'] and y0 + d['height'] * t['scaleY'] <= y <= y0:
                    return prefix + ts['id'][0:0] + s['uris'][0], t
    return None, None


def read_cell(url, x, y, half=100):
    import rasterio
    from rasterio.windows import from_bounds
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_HTTP_MAX_RETRY='3'):
        with rasterio.open(url) as src:
            win = from_bounds(x - half, y - half, x + half, y + half, src.transform)
            a = src.read(window=win, boundless=False).astype('float32')
            return a, src.count, src.descriptions


def main():
    import csv
    from concurrent.futures import ThreadPoolExecutor
    from pyproj import Transformer
    pts = common.load_points()
    mfs = {}
    jobs = []
    for p in pts:
        epsg = 32700 + int((p['lng'] + 180) // 6) + 1
        x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(p['lng'], p['lat'])
        p['epsg'], p['x'], p['y_m'] = epsg, x, y
        for yr in YEARS:
            if (epsg, yr) not in mfs:
                mfs[(epsg, yr)] = manifests(epsg, yr)
            url, _ = find_tile(mfs[(epsg, yr)], x, y)
            jobs.append((p, yr, url))

    def run(j):
        p, yr, url = j
        if not url:
            return None
        try:
            a, n, desc = read_cell(url, p['x'], p['y_m'])
        except Exception as e:
            return ('erro', str(e)[:80])
        d = dict(zip(desc, a))
        return {'cnt': float(d['building_fractional_count'].sum()), 'pres': float(d['building_presence'].mean()),
                'h': float((d['building_height'] * d['building_presence']).sum() / max(d['building_presence'].sum(), 1))}
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(run, jobs))
    by = {}
    for (p, yr, url), r in zip(jobs, res):
        by.setdefault(p['ponto'], {})[yr] = r
    rows = []
    for p in pts:
        r = by[p['ponto']]
        if not all(isinstance(r.get(y), dict) for y in YEARS):
            print('sem dado', p['ponto'], r)
            continue
        rows.append({'cidade': p['cidade'], 'ponto': p['ponto'], 'y': p['y'], 'estrato': p['estrato'],
                     **{f'{k}_{yr}': round(r[yr][k], 4) for yr in YEARS for k in ('cnt', 'pres', 'h')},
                     'd_cnt_21_23': r[2023]['cnt'] - r[2021]['cnt'], 'd_pres_21_23': r[2023]['pres'] - r[2021]['pres'],
                     'd_cnt_21_22': r[2022]['cnt'] - r[2021]['cnt'],
                     'd_cnt_max': max(r[2022]['cnt'], r[2023]['cnt']) - r[2021]['cnt'],
                     'rel_cnt_21_23': (r[2023]['cnt'] - r[2021]['cnt']) / max(r[2021]['cnt'], 1.0)})
    out = common.OUT / 'ob_temporal.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    y = [r['y'] for r in rows]
    print(len(rows), 'pontos;', sum(y), 'com obra')
    for k in ('d_cnt_21_23', 'd_pres_21_23', 'd_cnt_21_22', 'd_cnt_max', 'rel_cnt_21_23'):
        a, lo, hi, n = common.auc_ci(y, [r[k] for r in rows])
        print(f'{k:14s} AUC {a:.2f} IC90 {lo:.2f}-{hi:.2f} n={n}')
    for c in ('vitoria', 'nova-iguacu'):
        sub = [r for r in rows if r['cidade'] == c]
        a, lo, hi, n = common.auc_ci([r['y'] for r in sub], [r['d_cnt_21_23'] for r in sub])
        print(f'  {c}: d_cnt_21_23 AUC {a:.2f} IC90 {lo:.2f}-{hi:.2f} n={n}')


if __name__ == '__main__':
    main()
