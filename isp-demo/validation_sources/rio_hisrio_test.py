"""Rio: o pipeline enxerga os empreendimentos MCMV/habitacao de interesse social contratados em 2021-09..2025-06?

Verdade oficial (parcial): Prefeitura do Rio, HISRIO/Data.Rio, camada 'contratacoes' (data de contratacao CAIXA) com poligono.
 - POSITIVOS: contratados 2021-09-01..2025-06-30, status Contratada (obra iniciada depois; ~70-95% terao obra visivel; nao e certeza).
 - CONTROLE: contratados ate 2018 (obra deve ter acabado antes de 2021; nao deve gerar mudanca).
Para cada poligono: pontos em malha de 40 m -> celulas de 200 m (mesma grade do pipeline) -> maximo de pixels com mudanca persistente.
"""
import csv
import datetime
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import common
import growth_core as core
from pipeline_baseline import IDX, cell_lookup
from shapely.geometry import Point, shape

RAW = Path('D:/isp-data/validation/hisrio_contratacoes_rio.geojson')


def year_of(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc) if ms else None


def poly_cells(geom, grid, step=40):
    xs, ys = grid.xy([geom.bounds[1], geom.bounds[3]], [geom.bounds[0], geom.bounds[2]])
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    cells = {}
    from pyproj import Transformer  # noqa (mantido simples: usa a propria grade)
    import math
    kx = grid._kx
    for x in np.arange(minx, maxx + step, step):
        for y in np.arange(miny, maxy + step, step):
            lat = grid.lat0 + math.degrees(y / core.R_EARTH)
            lng = grid.lng0 + math.degrees(x / kx)
            if geom.contains(Point(lng, lat)):
                k = (int(math.floor(x / grid.size)), int(math.floor(y / grid.size)))
                cells[k] = cells.get(k, 0) + 1
    if not cells:
        c = geom.representative_point()
        ix, iy = grid.index(c.y, c.x)
        cells[(int(ix), int(iy))] = 1
    return cells


def main():
    grid = common.grid_for('rio-de-janeiro')
    z, ix = cell_lookup('rio-de-janeiro')
    feats = json.load(open(RAW, encoding='utf-8'))['features']
    rows = []
    for f in feats:
        p = f['properties']
        d = year_of(p['data_contratacao'])
        if not d or p['status_contratacao'] != 'Contratada' or not f.get('geometry'):
            continue
        if datetime.datetime(2021, 9, 1, tzinfo=datetime.timezone.utc) <= d <= datetime.datetime(2025, 6, 30, tzinfo=datetime.timezone.utc):
            grp = 'novo'
        elif d.year <= 2018:
            grp = 'antigo'
        else:
            continue
        g = shape(f['geometry'])
        cells = poly_cells(g, grid)
        best, tot, ncell = 0, 0, 0
        dense_any = False
        for k, w in cells.items():
            i = ix.get(k)
            if i is None:
                continue
            valid = z['valid'][i] / max(z['px'][i], 1)
            st = 'denso' if z['dense'][i] else 'esparso'
            a, b = IDX[st]
            if valid >= core.MIN_VALID:
                best = max(best, int(z['counts'][i][a, b]))
            tot += int(z['counts'][i][a, b]); ncell += 1
        if ncell:
            rows.append({'grupo': grp, 'projeto': p['titulo_projeto_cont'], 'bairro': p['bairro_cont'], 'data_contratacao': d.date().isoformat(),
                         'uh': p['qtde_uhs_contratadas_cont'], 'n_celulas': ncell, 'max_changed_px': best, 'soma_changed_px': tot,
                         'lat': round(g.representative_point().y, 6), 'lng': round(g.representative_point().x, 6)})
    out = common.OUT / 'rio_hisrio_test.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter=';')
        w.writeheader(); w.writerows(rows)
    N = [r for r in rows if r['grupo'] == 'novo']
    O = [r for r in rows if r['grupo'] == 'antigo']
    print(f'novo n={len(N)}  antigo n={len(O)}')
    for nm, key in (('max_changed_px', 'max_changed_px'), ('soma_changed_px', 'soma_changed_px')):
        a, lo, hi, n = common.auc_ci([1] * len(N) + [0] * len(O), [r[key] for r in N + O])
        print(f'AUC novo x antigo ({nm}) {a:.2f} IC90 {lo:.2f}-{hi:.2f} n={n}')
    for lim in (12, 4):
        kn = sum(r['max_changed_px'] >= lim for r in N); ko = sum(r['max_changed_px'] >= lim for r in O)
        print(f'limiar {lim} px: detecta {kn}/{len(N)} = %.2f (IC90 %.2f-%.2f); antigos marcados {ko}/{len(O)} = %.2f' % (*common.wilson(kn, len(N)), ko / len(O)))
    pr = np.mean([r['max_changed_px'] for r in N]); print('media max_changed_px novo %.1f antigo %.1f' % (pr, np.mean([r['max_changed_px'] for r in O])))


if __name__ == '__main__':
    main()
