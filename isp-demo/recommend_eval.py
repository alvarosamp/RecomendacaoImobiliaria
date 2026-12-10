"""Etapa 2 · taxa de obra (rótulo simulado por IA) por prioridade, nos pontos das amostras 1 e 2 do ES. Não é campo."""
import json, math
from collections import defaultdict
from pathlib import Path
from validation_sources import common
from radar_cut_transfer import load_labels, wil, CITIES
ROOT = Path(__file__).resolve().parent
cnt = defaultdict(lambda: [0, 0])
for suf in ('es', 'es2'):
    for city in CITIES:
        grid = common.grid_for(city)
        rec = {(c['ix'], c['iy']): c['prioridade'] for c in json.load(open(ROOT/f'data/recommend/{city}.json', encoding='utf-8'))['celulas']}
        gab, cons = load_labels(city, suf)
        for r in common.rd(ROOT/f'data/field/{city}_{suf}/roteiro.csv'):
            y = cons.get(r['ponto'])
            if y not in ('S', 'N'): continue
            k = tuple(int(i) for i in grid.index(float(r['lat']), float(r['lng'])))
            t = rec.get(k, 'fora')
            cnt[(suf, t)][0] += y == 'S'; cnt[(suf, t)][1] += 1
for suf in ('es', 'es2'):
    print(f'amostra {suf}:')
    for t in ('P1', 'P2', 'P3', 'fora'):
        k, n = cnt[(suf, t)]
        print(f'  {t:5} com obra {wil(k, n)}')
