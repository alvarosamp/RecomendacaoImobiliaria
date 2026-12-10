"""Etapa 1 · regrava a fila do radar de cada cidade com o corte transferido (data/radar/cut_transfer.json), sem rede.
Lê data/radar/<cidade>_series.npz e data/growth/<cidade>.json (para excluir alta/média). Rode depois de radar_cut_transfer.py."""
import json
from pathlib import Path
import numpy as np
import radar_core as rc
from validation_sources import common
ROOT = Path(__file__).resolve().parent
cuts = json.load(open(ROOT/'data/radar/cut_transfer.json'))
for city, c in cuts.items():
    z = np.load(ROOT/f'data/radar/{city}_series.npz'); grid = common.grid_for(city)
    g = json.load(open(ROOT/f'data/growth/{city}.json', encoding='utf-8'))
    tier = {(x['ix'], x['iy']): x['confianca'] for x in g['cells']}
    cells = []
    for ix, iy, sa, de in zip(z['ix'].tolist(), z['iy'].tolist(), z['salto'], z['delta']):
        lat, lng = grid.center(ix, iy)
        cells.append(dict(ix=ix, iy=iy, lat=round(float(lat), 6), lng=round(float(lng), 6), optico=tier.get((ix, iy)),
                          vv=None if not np.isfinite(sa) else dict(salto=float(sa), delta=float(de))))
    q = rc.review_queue(cells, c['cut_db']); n = sum(1 for x in cells if x['vv'])
    p = ROOT/f'data/radar/{city}.json'; d = json.load(open(p, encoding='utf-8'))
    d['meta'].update(rule=f"vv_salto_célula > {c['cut_db']} dB (corte do piloto 0,85 dB transferido por ajuste linear, sem rótulos)", cut_db=c['cut_db'], cells_with_series=n)
    d['summary'] = dict(fila=len(q), com_serie=n, fracao_fila=round(len(q)/max(1, n), 4)); d['fila'] = q
    json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"{city}: corte {c['cut_db']} dB, fila {len(q)} de {n} ({100*len(q)/n:.1f}%)")
