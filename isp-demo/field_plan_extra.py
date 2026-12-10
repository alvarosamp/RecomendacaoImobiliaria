"""Etapa 1 · segundo conjunto de pontos de campo (data/field/<cidade>_extra/), sem repetir células do primeiro.

Metade vem de células que o método antigo (v1, antes da regra que exige satélite) marcava, onde há mais chance de obra;
metade de células construídas aleatórias não marcadas. Serve para medir sinais novos (radar) com mais pontos.
Escreve só roteiro.csv (cego) e gabarito.csv. Use field_sheets.py com --city <cidade>_extra para gerar as folhas.

    ISP_CACHE_DIR=D:/isp-data python field_plan_extra.py --city vitoria nova-iguacu --n 60 --seed 7
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

import field_plan as fp
import growth_collect as gc
import growth_core as core

ROOT = Path(__file__).resolve().parent


def rd(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter=';'))


def plan(city_id, n, seed):
    cfg = gc.load_config()
    cities = {c['id']: c for c in (cfg['cities'] if 'cities' in cfg else cfg)}
    grid = core.CellGrid(*gc.city_center(cities[city_id]))
    z = np.load(ROOT / 'data/growth-stats' / f'{city_id}.npz')
    used = {(int(r['ix']), int(r['iy'])) for r in rd(ROOT / 'data/field' / city_id / 'gabarito.csv')}
    old = [dict(c, tipo='positivo') for c in json.loads((ROOT / 'data/growth_v1_antes_regra' / f'{city_id}.json').read_text(encoding='utf-8'))['cells']]
    old_keys = {(c['ix'], c['iy']) for c in old}
    A = [dict(c, tipo='v1') for c in old if (c['ix'], c['iy']) not in used]
    B = []
    for i in range(len(z['ix'])):
        ix, iy = int(z['ix'][i]), int(z['iy'][i])
        if (ix, iy) in used or (ix, iy) in old_keys or z['px'][i] == 0 or z['valid'][i] / z['px'][i] < core.MIN_VALID or z['bldg'][i] < 10:
            continue
        lat, lng = grid.center(ix, iy)
        B.append({'ix': ix, 'iy': iy, 'lat': round(lat, 6), 'lng': round(lng, 6), 'tipo': 'aleatorio',
                  'estrato': 'denso' if z['dense'][i] else 'esparso', 'edificacoes': int(z['bldg'][i]), 'changed_ha': 0.0})
    rng = np.random.default_rng(seed)
    fixed = [{'lat': float(r['lat']), 'lng': float(r['lng'])} for r in rd(ROOT / 'data/field' / city_id / 'roteiro.csv')]
    chosen = fp._pick(A, n // 2, fixed, rng)
    chosen += fp._pick(B, n - len(chosen), fixed + chosen, rng)
    ordered = fp._route(chosen)
    for i, p in enumerate(ordered, 1):
        p['ponto'] = f'{city_id[:3].upper()}X-{i:02d}'
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', nargs='+', required=True)
    parser.add_argument('--n', type=int, default=60)
    parser.add_argument('--seed', type=int, default=7)
    args = parser.parse_args()
    for city in args.city:
        pts = plan(city, args.n, args.seed)
        out = ROOT / 'data/field' / f'{city}_extra'
        out.mkdir(parents=True, exist_ok=True)
        with open(out / 'roteiro.csv', 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['ponto', 'lat', 'lng', 'mapa', 'earth_historico', 'construcao_nova_2021_2026', 'tipo_construcao', 'unidades_aprox',
                        'foto_arquivo', 'verificador', 'data_visita', 'observacao'])
            for p in pts:
                w.writerow([p['ponto'], p['lat'], p['lng'], f"https://www.google.com/maps?q={p['lat']},{p['lng']}&t=k", '', '', '', '', '', '', '', ''])
        with open(out / 'gabarito.csv', 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['ponto', 'origem', 'estrato', 'ix', 'iy'])
            for p in pts:
                w.writerow([p['ponto'], p['tipo'], p.get('estrato', ''), p['ix'], p['iy']])
        print(f'{city}: {len(pts)} pontos extras em {out} ({sum(p["tipo"] == "v1" for p in pts)} de células v1)')


if __name__ == '__main__':
    main()
