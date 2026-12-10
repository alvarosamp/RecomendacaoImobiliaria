"""Sinais alternativos calculados OFFLINE a partir dos compostos anuais de Sentinel-2 ja em cache
(D:/isp-data/growth-cache/<cidade>/<ano>/<xmin>_<ymin>.npz; NDVI e NDBI a 20 m, jun-set, mediana de ate 6 cenas).
Nada novo e baixado. Permite testar outras estatisticas alem do 'pixels com mudanca persistente' do pipeline.
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import common
import growth_core as core

CACHE = Path(os.environ.get('ISP_CACHE_DIR', 'D:/isp-data')) / 'growth-cache'
BASE, REC = (2021, 2023, 2024), (2025, 2026)
_blocks = {}


def city_epsg(city):
    meta = json.load(open(common.ROOT / 'data' / 'growth' / f'{city}.json', encoding='utf-8'))['meta']
    return int(meta['satellite']['utm_epsg'])


def block(city, year, xmin, ymin):
    k = (city, year, xmin, ymin)
    if k not in _blocks:
        f = CACHE / city / str(year) / f'{xmin}_{ymin}.npz'
        if f.exists():
            z = np.load(f)
            _blocks[k] = (z['ndvi'], z['ndbi']) if bool(z['ok']) and z['ndvi'].size else None
        else:
            _blocks[k] = None
    return _blocks[k]


def sample(city, x, y, years=BASE + REC):
    """NDVI/NDBI nos pixels (x, y em UTM, vetores). Devolve {ano: (ndvi, ndbi)} com NaN fora do cache."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    bx, by = (np.floor(x / core.BLOCK_M) * core.BLOCK_M).astype(int), (np.floor(y / core.BLOCK_M) * core.BLOCK_M).astype(int)
    out = {yr: (np.full(x.shape, np.nan, 'float32'), np.full(x.shape, np.nan, 'float32')) for yr in years}
    for kx, ky in set(zip(bx.tolist(), by.tolist())):
        m = (bx == kx) & (by == ky)
        col = np.clip(((x[m] - kx) // core.RES).astype(int), 0, 249)
        row = np.clip(((ky + core.BLOCK_M - y[m]) // core.RES).astype(int), 0, 249)
        for yr in years:
            b = block(city, yr, kx, ky)
            if b is not None:
                out[yr][0][m] = b[0][row, col]
                out[yr][1][m] = b[1][row, col]
    return out


def window_xy(x0, y0, half=100):
    g = np.arange(-half + core.RES / 2, half, core.RES)
    gx, gy = np.meshgrid(g, g)
    return (x0 + gx).ravel(), (y0 + gy).ravel()


def features(s):
    """Estatisticas de mudanca (recente - base) de um conjunto de pixels amostrados por sample()."""
    def stack(i, yrs):
        return np.stack([s[y][i] for y in yrs])
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        bv, bb = np.nanmean(stack(0, BASE), 0), np.nanmean(stack(1, BASE), 0)
        r = {}
        dv_y = {y: s[y][0] - bv for y in REC}
        db_y = {y: s[y][1] - bb for y in REC}
        dv, db = np.nanmean([dv_y[y] for y in REC], 0), np.nanmean([db_y[y] for y in REC], 0)
        ok = np.isfinite(dv) & np.isfinite(db)
        n = int(ok.sum())
        if n < 0.5 * len(dv) or n < 4:
            return None
        dv, db = dv[ok], db[ok]
        r['dNDVI_mean'] = float(dv.mean()); r['dNDBI_mean'] = float(db.mean())
        r['dNDVI_p10'] = float(np.quantile(dv, .10)); r['dNDBI_p90'] = float(np.quantile(db, .90))
        r['dNDVI_med'] = float(np.median(dv)); r['dNDBI_med'] = float(np.median(db))
        for t in (.10, .15, .20):
            r[f'frac_veg_loss_{int(t*100)}'] = float((dv <= -t).mean())
        r['frac_urb_.05_.10'] = float(((db >= .05) & (dv <= -.10)).mean())
        r['frac_urb_.03_.05'] = float(((db >= .03) & (dv <= -.05)).mean())
        # persistente nos dois anos recentes, limiar frouxo
        both = np.ones(len(ok), bool)
        for y in REC:
            both &= (db_y[y] >= .03) & (dv_y[y] <= -.05)
        r['frac_persist_loose'] = float(both[ok].mean())
        r['base_ndvi'] = float(np.nanmean(bv[ok]))
        # dispersao interanual da base (instabilidade)
        r['n_px'] = n
    return r


def cell_features(city, lat, lng):
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, city_epsg(city), always_xy=True).transform(lng, lat)
    px, py = window_xy(x, y)
    return features(sample(city, px, py))


def run_points():
    import csv
    pts = common.load_points()
    rows = []
    for p in pts:
        f = cell_features(p['cidade'], p['lat'], p['lng'])
        if f:
            rows.append({'cidade': p['cidade'], 'ponto': p['ponto'], 'y': p['y'], 'estrato': p['estrato'], **f})
    out = common.OUT / 'cache_signals_points.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    y = [r['y'] for r in rows]
    print(f'{len(rows)} pontos ({sum(y)} com obra)')
    for k in [k for k in rows[0] if k not in ('cidade', 'ponto', 'y', 'estrato', 'n_px')]:
        s = [r[k] for r in rows]
        sign = -1 if k in ('dNDVI_mean', 'dNDVI_p10', 'dNDVI_med') else 1
        a, lo, hi, n = common.auc_ci(y, [sign * v for v in s])
        print(f'{k:20s} AUC {a:.2f} IC90 {lo:.2f}-{hi:.2f}')


if __name__ == '__main__':
    run_points()
