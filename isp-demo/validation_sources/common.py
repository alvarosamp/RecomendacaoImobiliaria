"""Utilidades comuns da validação de fontes (pontos rotulados, AUC com IC, caminhos)."""
import csv
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data' / 'validation'
OUT.mkdir(parents=True, exist_ok=True)
SETS = [('vitoria', 'vitoria'), ('vitoria', 'vitoria_extra'), ('nova-iguacu', 'nova-iguacu'), ('nova-iguacu', 'nova-iguacu_extra')]


def rd(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter=';'))


def load_points():
    """Os pontos rotulados por IA (S/N), com cidade, conjunto e ix,iy. '?' fica de fora."""
    out = []
    for city, d in SETS:
        base = ROOT / 'data' / 'field' / d
        lab = {r['ponto']: r['resposta'] for r in rd(base / 'leitura_ia.csv')}
        gab = {r['ponto']: r for r in rd(base / 'gabarito.csv')}
        for r in rd(base / 'roteiro.csv'):
            y = lab.get(r['ponto'])
            if y in ('S', 'N'):
                g = gab[r['ponto']]
                out.append({'cidade': city, 'conjunto': d, 'ponto': r['ponto'], 'lat': float(r['lat']), 'lng': float(r['lng']),
                            'y': int(y == 'S'), 'ix': int(g['ix']), 'iy': int(g['iy']), 'estrato': g.get('estrato', '')})
    return out


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return float('nan')
    d = pos[:, None] - neg[None, :]
    return float(((d > 0) + .5 * (d == 0)).mean())


def auc_ci(y, score, n_boot=2000, seed=0, level=.90):
    """AUC e IC (bootstrap estratificado) do escore contra y (0/1)."""
    y, s = np.asarray(y, int), np.asarray(score, float)
    ok = np.isfinite(s)
    y, s = y[ok], s[ok]
    P, N = s[y == 1], s[y == 0]
    if len(P) < 2 or len(N) < 2:
        return float('nan'), float('nan'), float('nan'), len(y)
    rng = np.random.default_rng(seed)
    bs = [auc(rng.choice(P, len(P)), rng.choice(N, len(N))) for _ in range(n_boot)]
    a = (1 - level) / 2
    return auc(P, N), float(np.quantile(bs, a)), float(np.quantile(bs, 1 - a)), len(y)


def wilson(k, n, z=1.645):
    if n == 0:
        return float('nan'), float('nan'), float('nan')
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, c - h, c + h


def best_cut(y, s):
    """Corte de Youden: devolve (corte, sens, espec). Otimista (ajustado nos mesmos dados)."""
    y, s = np.asarray(y, int), np.asarray(s, float)
    best = None
    for c in np.unique(s):
        pred = s >= c
        se, sp = pred[y == 1].mean(), (~pred)[y == 0].mean()
        if best is None or se + sp > best[1] + best[2]:
            best = (float(c), float(se), float(sp))
    return best


def grid_for(city):
    """CellGrid identica a do pipeline: centro via growth_collect.city_center (mesma regra da coleta)."""
    import json
    import growth_collect as gc
    import growth_core as core
    cities = json.load(open(ROOT / 'data' / 'sintercom_cities.json', encoding='utf-8'))['cities']
    lat0, lng0 = gc.city_center(next(c for c in cities if c['id'] == city))
    return core.CellGrid(lat0, lng0)
