"""Linha de base: desempenho do pipeline atual (growth-stats) nos 131 pontos rotulados por IA.
Escore continuo = pixels com mudanca persistente no limiar do estrato (counts[a,b]); decisao = regra atual (>= 12 px, >= 80% validos).
Saida: data/validation/pipeline_scores.csv (usado pelos outros scripts) e numeros no stdout.
"""
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import common
import growth_core as core

IDX = {'esparso': (core.CAL_NDBI.index(.10), core.CAL_NDVI.index(-.12)), 'denso': (core.CAL_NDBI.index(.06), core.CAL_NDVI.index(-.06))}


def cell_lookup(city):
    z = np.load(common.ROOT / 'data' / 'growth-stats' / f'{city}.npz')
    return z, {(int(a), int(b)): i for i, (a, b) in enumerate(zip(z['ix'], z['iy']))}


def score_points(pts):
    cache, rows = {}, []
    for p in pts:
        if p['cidade'] not in cache:
            cache[p['cidade']] = cell_lookup(p['cidade'])
        z, ix = cache[p['cidade']]
        i = ix.get((p['ix'], p['iy']))
        if i is None:
            continue
        st = 'denso' if z['dense'][i] else 'esparso'
        a, b = IDX[st]
        valid = z['valid'][i] / max(z['px'][i], 1)
        rows.append({**p, 'estrato_atual': st, 'px': int(z['px'][i]), 'valid_pct': round(float(valid), 3), 'changed_px': int(z['counts'][i][a, b]),
                     'sat_loose': int(z['counts'][i][1, 1]), 'bldg': int(z['bldg'][i]), 'census': int(z['census'][i]),
                     'pred': int(valid >= core.MIN_VALID and z['counts'][i][a, b] >= core.MIN_CHANGED_PX)})
    return rows


def main():
    rows = score_points(common.load_points())
    out = common.OUT / 'pipeline_scores.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    y = np.array([r['y'] for r in rows]); pred = np.array([r['pred'] for r in rows])
    print(f'n={len(rows)} (S={y.sum()}, N={(1 - y).sum()})')
    k = int(((pred == 1) & (y == 1)).sum()); n = int((y == 1).sum())
    print('sensibilidade %.2f (IC90 %.2f-%.2f) k=%d/%d' % (*common.wilson(k, n), k, n))
    k = int(((pred == 0) & (y == 0)).sum()); n = int((y == 0).sum())
    print('especificidade %.2f (IC90 %.2f-%.2f) k=%d/%d' % (*common.wilson(k, n), k, n))
    k = int(((pred == 1) & (y == 1)).sum()); n = int((pred == 1).sum())
    print('precisao %.2f (IC90 %.2f-%.2f) k=%d/%d' % (*common.wilson(k, n), k, n) if n else 'precisao: nenhum positivo previsto')
    for key in ('changed_px', 'sat_loose', 'bldg'):
        a, lo, hi, nn = common.auc_ci(y, [r[key] for r in rows])
        print(f'AUC {key:11s} {a:.2f} IC90 {lo:.2f}-{hi:.2f} n={nn}')
    for st in ('denso', 'esparso'):
        s = [r for r in rows if r['estrato_atual'] == st]
        a, lo, hi, nn = common.auc_ci([r['y'] for r in s], [r['changed_px'] for r in s])
        print(f'  estrato {st}: n={nn}, S={sum(r["y"] for r in s)}, AUC changed_px {a:.2f} ({lo:.2f}-{hi:.2f})')


if __name__ == '__main__':
    main()
