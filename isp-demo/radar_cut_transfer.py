"""Etapa 1 · transfere o corte do radar do piloto (janela por ponto, mediana sobre ~40 pontos) para a grade do município (mediana sobre
todas as células). SEM usar rótulos para ajustar: por cidade, ajusta salto_célula = a * salto_ponto + b nos pontos das amostras 1 e 2
e leva o corte 0,85 dB para o espaço da célula. Os rótulos (consenso de IA) só entram na AVALIAÇÃO, e a amostra 2 é reportada à parte.

    python radar_cut_transfer.py            -> data/radar/cut_transfer.json
"""
import csv
import json
import math
from pathlib import Path

import numpy as np

from validation_sources import common
import radar_core as rc

ROOT = Path(__file__).resolve().parent
CITIES = ['vitoria', 'vila-velha', 'serra', 'cariacica', 'guarapari', 'viana']
rd = common.rd


def wil(k, n, z=1.645):
    if n == 0:
        return 'n/a'
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return f'{100 * p:.0f}% ({100 * max(0, c - h):.0f}-{100 * min(1, c + h):.0f}) n={n}'


def load_labels(city, suf):
    d = ROOT / 'data' / 'field' / f'{city}_{suf}'
    gab = {r['ponto']: r for r in rd(d / 'gabarito.csv')}
    if suf == 'es':
        cons = {r['ponto']: r['consenso'] for r in rd(ROOT / 'data/field/es_consenso.csv') if r['cidade'] == city}
    else:
        A = {r['ponto']: r['resposta'] for r in rd(d / 'leitura_A.csv')}
        B = {r['ponto']: r['resposta'] for r in rd(d / 'leitura_B.csv')}
        cons = {p: (A.get(p, '?') if A.get(p, '?') == B.get(p, '?') else '?') for p in gab}
    return gab, cons


def main():
    out, ev = {}, {'es': [], 'es2': []}
    for city in CITIES:
        z = np.load(ROOT / 'data' / 'radar' / f'{city}_series.npz')
        cell = {(int(a), int(b)): v for a, b, v in zip(z['ix'], z['iy'], z['salto'])}
        grid = common.grid_for(city)
        rows = []
        for suf, f in (('es', 'es_s1_series.csv'), ('es2', 'es2_s1_series.csv')):
            S = {r['ponto']: r for r in rd(ROOT / 'data/field' / f) if r['cidade'] == city}
            gab, cons = load_labels(city, suf)
            for r in rd(ROOT / 'data/field' / f'{city}_{suf}' / 'roteiro.csv'):
                s = S.get(r['ponto'])
                k = tuple(int(i) for i in grid.index(float(r['lat']), float(r['lng'])))
                if s and np.isfinite(cell.get(k, np.nan)):
                    rows.append(dict(suf=suf, x=float(s['vv_salto']), y=float(cell[k]), cons=cons.get(r['ponto'], '?'),
                                     pipe=gab[r['ponto']]['confianca'] in ('alta', 'media')))
        x = np.array([r['x'] for r in rows]); y = np.array([r['y'] for r in rows])
        a, b = np.polyfit(x, y, 1)
        cut = float(a * rc.RADAR_CUT + b)
        out[city] = dict(a=round(float(a), 3), b=round(float(b), 3), n=len(rows), corr=round(float(np.corrcoef(x, y)[0, 1]), 3), cut_db=round(cut, 3))
        for r in rows:
            r['rad'] = r['y'] > cut
            ev[r['suf']].append(r)
        print(f'{city}: n={len(rows)} corr {out[city]["corr"]} y = {a:.2f} x + {b:.2f} -> corte da célula {cut:.2f} dB')
    for suf in ('es', 'es2'):
        d = [r for r in ev[suf] if r['cons'] in ('S', 'N')]
        yv = np.array([r['cons'] == 'S' for r in d]); pipe = np.array([r['pipe'] for r in d]); rad = np.array([r['rad'] for r in d])
        print(f'\namostra {suf} (cortes por cidade transferidos, nível célula): decididos {len(d)}, obras {yv.sum()}')
        for name, m in (('pipeline alta+media', pipe), ('radar forte (célula)', rad), ('combinado', pipe | rad)):
            print(f'  {name:22} sens {wil(int(m[yv].sum()), int(yv.sum()))} | espec {wil(int((~m)[~yv].sum()), int((~yv).sum()))}')
    (ROOT / 'data' / 'radar' / 'cut_transfer.json').write_text(json.dumps(out, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
