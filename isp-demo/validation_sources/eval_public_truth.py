"""Avalia (1) a regra atual do pipeline e (2) um sinal alternativo do cache Sentinel-2 nos pontos de verdade publica
(data/field/verdade_publica.csv) e faz o TESTE DE TRANSFERENCIA: corte ajustado no Rio (fonte oficial) aplicado aos 131 pontos
rotulados por IA em Vitoria/Nova Iguacu (outra fonte, outra cidade) e o inverso.
Unidade de avaliacao do Rio = poligono (pixels de 20 m dentro dele); demais = celula de 200 m ao redor do ponto.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import cache_signals as cs
import common
import growth_core as core

KEYS = ('frac_veg_loss_10', 'frac_persist_loose', 'dNDVI_p10', 'frac_urb_.03_.05')


def rule_stats(y, s, cut, sign=1):
    y, s = np.asarray(y), sign * np.asarray(s, float)
    pred = s >= sign * cut if sign == 1 else s >= -cut * 1.0
    return pred


def main():
    # Rio: reaproveita o CSV de rio_signals_test (poligono)
    rio = list(csv.DictReader(open(common.OUT / 'rio_signals_test.csv', encoding='utf-8-sig'), delimiter=';'))
    yr = np.array([int(r['grupo'] == 'novo') for r in rio])
    pts = list(csv.DictReader(open(common.OUT / 'cache_signals_points.csv', encoding='utf-8-sig'), delimiter=';'))
    yp = np.array([int(r['y']) for r in pts])
    print(f'Rio: {yr.sum()} novo / {(1 - yr).sum()} antigo (poligonos)   |   pontos IA: {yp.sum()} S / {(1 - yp).sum()} N\n')
    res = []
    for k in KEYS:
        sg = -1 if k.startswith('dNDVI') else 1
        sr = np.array([sg * float(r[k]) for r in rio]); sp = np.array([sg * float(r[k]) for r in pts])
        cut, se, sp_ = common.best_cut(yr, sr)               # ajusta no Rio
        pred = sp >= cut
        kS = int((pred & (yp == 1)).sum()); kN = int((~pred & (yp == 0)).sum())
        a1 = common.wilson(kS, int(yp.sum())); a2 = common.wilson(kN, int((1 - yp).sum()))
        cut2, se2, sp2 = common.best_cut(yp, sp)             # ajusta nos pontos IA
        pred2 = sr >= cut2
        kS2 = int((pred2 & (yr == 1)).sum()); kN2 = int((~pred2 & (yr == 0)).sum())
        b1 = common.wilson(kS2, int(yr.sum())); b2 = common.wilson(kN2, int((1 - yr).sum()))
        print(f'{k}: corte do Rio={sg * cut:.3f} (no Rio: sens {se:.2f} espec {sp_:.2f}) -> nos 131 pontos IA: sens {a1[0]:.2f} [{a1[1]:.2f}-{a1[2]:.2f}] ({kS}/{int(yp.sum())}), '
              f'espec {a2[0]:.2f} [{a2[1]:.2f}-{a2[2]:.2f}] ({kN}/{int((1 - yp).sum())})')
        print(f'{" " * len(k)}  corte dos pontos IA={sg * cut2:.3f} (neles: sens {se2:.2f} espec {sp2:.2f}, otimista) -> no Rio: sens {b1[0]:.2f} [{b1[1]:.2f}-{b1[2]:.2f}], espec {b2[0]:.2f} [{b2[1]:.2f}-{b2[2]:.2f}]')
        res.append({'sinal': k, 'corte_rio': sg * cut, 'rio_sens': se, 'rio_espec': sp_, 'ia_sens_transfer': a1[0], 'ia_espec_transfer': a2[0],
                    'corte_ia': sg * cut2, 'ia_sens_otimista': se2, 'ia_espec_otimista': sp2, 'rio_sens_transfer': b1[0], 'rio_espec_transfer': b2[0]})
    with open(common.OUT / 'transfer_test.csv', 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(res[0]), delimiter=';')
        w.writeheader(); w.writerows(res)

    # Niteroi: poligonos 'andamento'
    from pyproj import Transformer
    import shapely
    from shapely.geometry import shape
    from shapely.ops import transform as tfm
    city = 'niteroi'
    tr = Transformer.from_crs(4326, cs.city_epsg(city), always_xy=True)
    print('\nNiteroi (MCMV com obra em andamento, SIGeo):')
    from pipeline_baseline import IDX, cell_lookup
    z, ix = cell_lookup(city)
    grid = common.grid_for(city)
    from rio_hisrio_test import poly_cells
    for f in json.load(open('D:/isp-data/validation/niteroi_mcmv.geojson', encoding='utf-8'))['features']:
        p = f['properties']; st = p.get('tx_status') or ''
        if not f.get('geometry') or 'Andamento' not in st and not st.startswith('99') and 'Poço' not in (p.get('tx_nome') or ''):
            continue
        if 'Aguardando' in st or 'Parali' in st:
            continue
        g = shape(f['geometry'])
        gu = tfm(tr.transform, g)
        minx, miny, maxx, maxy = gu.bounds
        xs, ys = np.meshgrid(np.arange(minx, maxx, 20) + 10, np.arange(miny, maxy, 20) + 10)
        m = shapely.contains_xy(gu, xs.ravel(), ys.ravel())
        ft = cs.features(cs.sample(city, xs.ravel()[m], ys.ravel()[m])) if m.sum() >= 4 else None
        best = 0
        for k, w in poly_cells(g, grid).items():
            i = ix.get(k)
            if i is not None and z['valid'][i] / max(z['px'][i], 1) >= core.MIN_VALID:
                a, b = IDX['denso' if z['dense'][i] else 'esparso']
                best = max(best, int(z['counts'][i][a, b]))
        print(f"  {p['tx_nome']} [{st}] area={gu.area:.0f} m2: pipeline max_changed_px={best} (regra >=12: {'SIM' if best >= 12 else 'nao'});",
              f"frac_veg_loss_10={ft['frac_veg_loss_10']:.2f} dNDVI_p10={ft['dNDVI_p10']:.2f}" if ft else 'sem dado S2 suficiente')


if __name__ == '__main__':
    main()
