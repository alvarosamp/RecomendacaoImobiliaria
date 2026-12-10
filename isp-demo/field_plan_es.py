"""Etapa 1 · amostra de verificação para o Espírito Santo (6 municípios), em data/field/<cidade>_es/.

Estratos (por município, 40 pontos): critério persistente (8), queda de vegetação com pegadas (10), queda de vegetação sem pegadas (6)
e células construídas (>= 20 edificações) não sinalizadas (16, metade densa e metade esparsa). Exclui células já usadas nos conjuntos
anteriores. Escreve roteiro.csv (cego) e gabarito.csv. Depois: field_sheets.py --city <cidade>_es.

    ISP_CACHE_DIR=D:/isp-data python field_plan_es.py [--n 40] [--seed 11]
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

import field_plan as fp

ROOT = Path(__file__).resolve().parent
ES = ('vitoria', 'vila-velha', 'serra', 'cariacica', 'guarapari', 'viana')


def used_cells(city):
    out = set()
    for folder in (city, f'{city}_extra', f'{city}_es', f'{city}_es2'):
        g = ROOT / 'data/field' / folder / 'gabarito.csv'
        if g.exists():
            with open(g, encoding='utf-8-sig', newline='') as f:
                out |= {(int(r['ix']), int(r['iy'])) for r in csv.DictReader(f, delimiter=';')}
    return out


def plan(city, n, seed, tag='E'):
    import sys
    sys.path.insert(0, str(ROOT / 'validation_sources'))
    import common
    grid = common.grid_for(city)
    growth = json.loads((ROOT / f'data/growth/{city}.json').read_text(encoding='utf-8'))
    z = np.load(ROOT / 'data/growth-stats' / f'{city}.npz')
    used = used_cells(city)
    flagged = {(c['ix'], c['iy']) for c in growth['cells']}
    cells = [c for c in growth['cells'] if (c['ix'], c['iy']) not in used]
    A = [dict(c, tipo='persistente') for c in cells if c['criterio'] == 'persistente']
    B = [dict(c, tipo='vegetacao_com_pegadas') for c in cells if c['criterio'] == 'queda_vegetacao' and c['confianca'] in ('alta', 'media')]
    C = [dict(c, tipo='vegetacao_sem_pegadas') for c in cells if c['criterio'] == 'queda_vegetacao' and c['confianca'] == 'baixa']
    neg = []
    for i in range(len(z['ix'])):
        k = (int(z['ix'][i]), int(z['iy'][i]))
        if k in flagged or k in used or z['bldg'][i] < fp.MIN_BLDG_NEG or z['px'][i] == 0:
            continue
        lat, lng = grid.center(*k)
        neg.append({'ix': k[0], 'iy': k[1], 'lat': round(lat, 6), 'lng': round(lng, 6), 'tipo': 'nao_sinalizada', 'confianca': None,
                    'changed_ha': 0.0, 'edificacoes': int(z['bldg'][i]), 'estrato': 'denso' if z['dense'][i] else 'esparso'})
    rng = np.random.default_rng(seed)
    q = {'A': round(n * .2), 'B': round(n * .25), 'C': round(n * .15)}
    chosen = fp._pick(A, q['A'], [], rng)
    chosen += fp._pick(B, q['B'], chosen, rng)
    chosen += fp._pick(C, q['C'], chosen, rng)
    rest = n - len(chosen)
    dn = [c for c in neg if c['estrato'] == 'denso']
    sp = [c for c in neg if c['estrato'] == 'esparso']
    chosen += fp._pick(dn, rest // 2, chosen, rng)
    chosen += fp._pick(sp, rest - rest // 2, chosen, rng)
    chosen += fp._pick(neg, n - len(chosen), chosen, rng)      # completa se um grupo for pequeno
    ordered = fp._route(chosen)
    for i, p in enumerate(ordered, 1):
        p['ponto'] = f'{city[:3].upper()}{tag}-{i:02d}'
    return ordered


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--n', type=int, default=40)
    ap.add_argument('--seed', type=int, default=11)
    ap.add_argument('--suffix', default='es', help="'es' (amostra 1) ou 'es2' (amostra 2, pontos 'F')")
    ap.add_argument('--city', nargs='*', default=list(ES))
    a = ap.parse_args()
    for city in a.city:
        pts = plan(city, a.n, a.seed, 'F' if a.suffix == 'es2' else 'E')
        out = ROOT / 'data/field' / f'{city}_{a.suffix}'
        out.mkdir(parents=True, exist_ok=True)
        with open(out / 'roteiro.csv', 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['ponto', 'lat', 'lng', 'mapa', 'earth_historico', 'construcao_nova_2021_2026', 'tipo_construcao', 'unidades_aprox',
                        'foto_arquivo', 'verificador', 'data_visita', 'observacao'])
            for p in pts:
                w.writerow([p['ponto'], p['lat'], p['lng'], f"https://www.google.com/maps?q={p['lat']},{p['lng']}&t=k", '', '', '', '', '', '', '', ''])
        with open(out / 'gabarito.csv', 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['ponto', 'tipo', 'confianca', 'estrato', 'queda_vegetacao_pct', 'edificacoes', 'ix', 'iy'])
            for p in pts:
                w.writerow([p['ponto'], p['tipo'], p.get('confianca') or '', p.get('estrato') or '', p.get('queda_vegetacao_pct', ''), p.get('edificacoes', ''), p['ix'], p['iy']])
        from collections import Counter
        print(city, len(pts), dict(Counter(p['tipo'] for p in pts)))


if __name__ == '__main__':
    main()
