"""Etapa 1 · piloto: o radar Sentinel-1 (RTC, Planetary Computer) separa célula com obra de célula sem obra?

Para cada ponto verificado (S/N) lê a janela da célula de 200 m em cenas de 2021 (linha de base) e de 2025-2026
(recente), SEMPRE da mesma órbita (descendente, relativa 82), e mede a mudança do retroespalhamento em dB (VV, VH, VV-VH).
Como a linha de base é Sentinel-1B e a recente é 1A/1C, subtrai-se a mediana de mudança dos pontos da cidade (offset do sensor).
Resultado: AUC por variável contra os rótulos. É experimento, não parte do pipeline.

    python s1_pilot.py --city vitoria nova-iguacu [--scenes 10]
"""
import argparse
import csv
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

import growth_core as core

ROOT = Path(__file__).resolve().parent
STAC = 'https://planetarycomputer.microsoft.com/api/stac/v1/search'
TOKEN = 'https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel1euwestrtc/sentinel1-grd-rtc'
ORBIT = ('descending', 82)
BASE, RECENT = '2021-01-01/2021-12-31', '2025-01-01/2026-12-31'
CELL = core.CELL_M if hasattr(core, 'CELL_M') else 200


def rd(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter=';'))


def search(bbox, period):
    r = requests.post(STAC, json={'collections': ['sentinel-1-rtc'], 'bbox': bbox, 'datetime': period, 'limit': 500}, timeout=90)
    r.raise_for_status()
    return sorted(r.json()['features'], key=lambda f: f['properties']['datetime'])


def orbit_of(f):
    return f['properties'].get('sat:orbit_state'), f['properties'].get('sat:relative_orbit')


def common_orbit(base, rec):
    """Órbita (sentido, relativa) presente nas duas épocas com mais cenas no mínimo: mesma geometria de visada."""
    from collections import Counter
    cb, cr = Counter(map(orbit_of, base)), Counter(map(orbit_of, rec))
    both = [(min(cb[o], cr[o]), o) for o in cb if o in cr]
    return max(both)[1] if both else None


def pick(feats, n):
    if len(feats) <= n:
        return feats
    return [feats[int(i)] for i in np.linspace(0, len(feats) - 1, n)]


def cell_db(href, lat, lng, token):
    """Média linear da janela da célula (200 m) em dB; None se fora/sem dados."""
    import rasterio
    from pyproj import Transformer
    from rasterio.windows import from_bounds
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR'):
        with rasterio.open(f'{href}?{token}') as src:
            x, y = Transformer.from_crs(4326, src.crs, always_xy=True).transform(lng, lat)
            h = CELL / 2
            win = from_bounds(x - h, y - h, x + h, y + h, src.transform)
            a = src.read(1, window=win, boundless=False, masked=True)
            if a.size < 100 or a.mask.mean() > .3:
                return None
            v = a.compressed().astype(float)
            v = v[v > 0]
            return None if len(v) < 100 else 10 * math.log10(v.mean())


def measure(point, scenes, token):
    out = {}
    for band in ('vv', 'vh'):
        vals = []
        for f in scenes:
            try:
                val = cell_db(f['assets'][band]['href'], point['lat'], point['lng'], token)
            except Exception:
                val = None
            if val is not None:
                vals.append(val)
        out[band] = float(np.median(vals)) if len(vals) >= 3 else None
    return out


def auc(pos, neg):
    pos, neg = np.array(pos, float), np.array(neg, float)
    if not len(pos) or not len(neg):
        return float('nan')
    return float(np.mean([(p > n) + .5 * (p == n) for p in pos for n in neg]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', nargs='+', required=True)
    parser.add_argument('--scenes', type=int, default=10)
    args = parser.parse_args()
    token = requests.get(TOKEN, timeout=60).json()['token']
    rows = []
    for city in args.city:
        lab = {r['ponto']: r['resposta'] for r in rd(ROOT / f'data/field/{city}/leitura_ia.csv')}
        pts = [dict(r, y=lab[r['ponto']]) for r in rd(ROOT / f'data/field/{city}/roteiro.csv') if lab.get(r['ponto']) in ('S', 'N')]
        for p in pts:
            p['lat'], p['lng'] = float(p['lat']), float(p['lng'])
        lats, lngs = [p['lat'] for p in pts], [p['lng'] for p in pts]
        bbox = [min(lngs), min(lats), max(lngs), max(lats)]
        base_all, rec_all = search(bbox, BASE), search(bbox, RECENT)
        orbit = common_orbit(base_all, rec_all)
        base = pick([f for f in base_all if orbit_of(f) == orbit], args.scenes)
        rec = pick([f for f in rec_all if orbit_of(f) == orbit], args.scenes)
        print(f'{city}: {len(pts)} pontos, órbita {orbit}, {len(base)} cenas base (2021), {len(rec)} cenas recentes', flush=True)

        def one(p):
            return p, measure(p, base, token), measure(p, rec, token)
        with ThreadPoolExecutor(8) as ex:
            res = list(ex.map(one, pts))
        d = []
        for p, b, r in res:
            if None in (b['vv'], b['vh'], r['vv'], r['vh']):
                continue
            d.append({'cidade': city, 'ponto': p['ponto'], 'y': p['y'] == 'S', 'dVV': r['vv'] - b['vv'], 'dVH': r['vh'] - b['vh'],
                      'dRatio': (r['vv'] - r['vh']) - (b['vv'] - b['vh'])})
        for k in ('dVV', 'dVH', 'dRatio'):                     # tira o offset do sensor (1B -> 1A/1C) pela mediana da cidade
            med = np.median([x[k] for x in d])
            for x in d:
                x[k] -= med
        rows += d
        print(f'  {len(d)} pontos com medida válida', flush=True)
    out = ROOT / 'data/field/s1_pilot.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, ['cidade', 'ponto', 'y', 'dVV', 'dVH', 'dRatio'], delimiter=';')
        w.writeheader()
        w.writerows(rows)
    P = [r for r in rows if r['y']]
    N = [r for r in rows if not r['y']]
    print(f'\n{len(P)} com obra, {len(N)} sem obra')
    for k in ('dVV', 'dVH', 'dRatio'):
        print(f"{k:7s} AUC {auc([r[k] for r in P], [r[k] for r in N]):.2f}  mediana S {np.median([r[k] for r in P]):+.2f} dB  mediana N {np.median([r[k] for r in N]):+.2f} dB")
    print(json.dumps({'arquivo': str(out)}))


if __name__ == '__main__':
    main()
