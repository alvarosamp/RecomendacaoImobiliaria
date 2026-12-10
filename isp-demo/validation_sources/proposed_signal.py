"""PROPOSTA (nao altera growth_core.py): sinal 'fracao de pixels com queda de NDVI >= 0,10' (recente 2025-26 vs base 2021/23/24), SEM exigir
persistencia por pixel nem 12 px, calculado sobre os compostos ja em cache. Para varios cortes mostra sensibilidade/especificidade nos
pontos rotulados por IA (Vitoria + Nova Iguacu), nos poligonos do Rio (oficial) e a taxa de celulas sinalizadas na cidade inteira
(proxy do volume de visitas/falsos alertas). Saida: data/validation/proposed_signal.csv
"""
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import cache_signals as cs
import common
import growth_core as core
from pyproj import Transformer

CUTS = (.03, .05, .08, .10, .15, .20, .30)


def city_scores(city):
    z = np.load(common.ROOT / 'data' / 'growth-stats' / f'{city}.npz')
    grid = common.grid_for(city)
    tr = Transformer.from_crs(4326, cs.city_epsg(city), always_xy=True)
    vals = []
    for ix, iy in zip(z['ix'].tolist(), z['iy'].tolist()):
        lat, lng = grid.center(ix, iy)
        x, y = tr.transform(lng, lat)
        f = cs.features(cs.sample(city, *cs.window_xy(x, y)))
        vals.append(f['frac_veg_loss_10'] if f else np.nan)
    return np.array(vals)


def main():
    pts = list(csv.DictReader(open(common.OUT / 'cache_signals_points.csv', encoding='utf-8-sig'), delimiter=';'))
    y = np.array([int(r['y']) for r in pts]); s = np.array([float(r['frac_veg_loss_10']) for r in pts])
    rio = list(csv.DictReader(open(common.OUT / 'rio_signals_test.csv', encoding='utf-8-sig'), delimiter=';'))
    yr = np.array([int(r['grupo'] == 'novo') for r in rio]); sr = np.array([float(r['frac_veg_loss_10']) for r in rio])
    city_vals = {c: city_scores(c) for c in ('vitoria', 'nova-iguacu')}
    rows = []
    print('corte | pontos IA: sens (k/n) espec (k/n) | Rio: sens espec | % celulas sinalizadas Vitoria / Nova Iguacu')
    for c in CUTS:
        p, pr = s >= c, sr >= c
        a = common.wilson(int((p & (y == 1)).sum()), int(y.sum())); b = common.wilson(int((~p & (y == 0)).sum()), int((y == 0).sum()))
        fl = {k: float(np.nanmean(v >= c)) for k, v in city_vals.items()}
        row = {'corte': c, 'ia_sens': a[0], 'ia_espec': b[0], 'rio_sens': float(pr[yr == 1].mean()), 'rio_espec': float((~pr)[yr == 0].mean()),
               'sinalizadas_vitoria': fl['vitoria'], 'sinalizadas_nova_iguacu': fl['nova-iguacu']}
        rows.append(row)
        print(f"{c:.2f} | {a[0]:.2f} [{a[1]:.2f}-{a[2]:.2f}] {b[0]:.2f} [{b[1]:.2f}-{b[2]:.2f}] | {row['rio_sens']:.2f} {row['rio_espec']:.2f} | {fl['vitoria']:.1%} / {fl['nova-iguacu']:.1%}")
    with open(common.OUT / 'proposed_signal.csv', 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    for city, v in city_vals.items():
        print(city, 'celulas', len(v), 'sem dado', int(np.isnan(v).sum()))


if __name__ == '__main__':
    main()
