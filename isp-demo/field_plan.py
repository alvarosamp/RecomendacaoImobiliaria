"""Etapa 1 · roteiro de campo para calibrar os limiares do satélite.

Sorteia pontos de verificação em um município já coletado e grava, em data/field/<cidade>/:
  roteiro.csv   planilha CEGA para o verificador (sem o que o satélite previu), em ordem de visita
  gabarito.csv  o que o satélite previu em cada ponto (NÃO entregar a quem vai a campo)
  pontos.geojson  os mesmos pontos, para abrir no QGIS/Felt/Google Earth

Amostra: positivos (células marcadas pelo método, em faixas de área alterada) + negativos (células
construídas que o método NÃO marcou). Sem negativos não se mede falso negativo nem se calibra limiar.

    ISP_CACHE_DIR=D:/isp-data python field_plan.py --city vitoria [--n 40] [--seed 1]
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

import growth_collect as gc
import growth_core as core

ROOT = Path(__file__).resolve().parent
MIN_SEP_M = 500          # pontos a pelo menos 500 m um do outro (evita amostra agrupada)
MIN_BLDG_NEG = 20        # negativo = célula já construída (≥ 20 edificações) sem mudança detectada


def _dist_m(a, b):
    dy = (a['lat'] - b['lat']) * 111_320
    dx = (a['lng'] - b['lng']) * 111_320 * math.cos(math.radians(a['lat']))
    return math.hypot(dx, dy)


def _pick(pool, k, chosen, rng):
    """Sorteio com distância mínima em relação aos já escolhidos. Pode devolver menos que k."""
    out = []
    for i in rng.permutation(len(pool)):
        if len(out) >= k:
            break
        c = pool[i]
        if all(_dist_m(c, o) >= MIN_SEP_M for o in chosen + out):
            out.append(c)
    return out


def _route(points):
    """Ordem de visita por vizinho mais próximo, saindo do ponto mais a noroeste."""
    left = sorted(points, key=lambda p: (-p['lat'], p['lng']))
    path = [left.pop(0)]
    while left:
        nxt = min(left, key=lambda p: _dist_m(path[-1], p))
        left.remove(nxt)
        path.append(nxt)
    return path


def plan(city_id, n=40, seed=1):
    from shapely.geometry import Point
    cities = {c['id']: c for c in gc.load_config()['cities']} if 'cities' in gc.load_config() else {c['id']: c for c in gc.load_config()}
    city = cities[city_id]
    growth = json.loads((ROOT / f'data/growth/{city_id}.json').read_text(encoding='utf-8'))
    cells = growth['cells']
    flagged = {(c['ix'], c['iy']) for c in cells}
    lat0, lng0 = gc.city_center(city)
    grid = core.CellGrid(lat0, lng0)
    epsg = growth['meta']['satellite']['utm_epsg']
    boundary = gc.ibge_boundary(city)
    bld = gc.buildings_table(gc.GROWTH_CACHE / city_id / 'buildings.parquet', grid, epsg)

    rng = np.random.default_rng(seed)
    n_pos, n_neg = round(n * .6), n - round(n * .6)

    # ---- positivos: 'baixa' (só satélite: testa falso positivo) + 'media' em faixas de área alterada
    # metade em cada estrato (denso/esparso): o critério de aceite é por estrato
    chosen = []
    for estrato, share in (('denso', n_pos // 2), ('esparso', n_pos - n_pos // 2)):
        low = [dict(c, tipo='positivo') for c in cells if c['confianca'] == 'baixa' and c['estrato'] == estrato]
        mid = sorted((dict(c, tipo='positivo') for c in cells if c['confianca'] != 'baixa' and c['estrato'] == estrato),
                     key=lambda c: c['changed_ha'])
        part = _pick(low, min(len(low), max(1, share // 6)), chosen, rng)
        bands = np.array_split(np.arange(len(mid)), 4)        # quartis de changed_ha: mede dose-resposta
        per = (share - len(part)) // 4
        for b in bands:
            part += _pick([mid[i] for i in b], per, chosen + part, rng)
        part += _pick(mid, share - len(part), chosen + part, rng)   # completa o que faltou
        chosen += part
    chosen += _pick([dict(c, tipo='positivo') for c in cells], n_pos - len(chosen), chosen, rng)   # se um estrato for pequeno

    # ---- negativos: construídos e não marcados, metade em área densa e metade em esparsa
    neg = []
    for key, v in bld.items():
        ix, iy = core.cell_unkey(key)
        if (ix, iy) in flagged or v['n'] < MIN_BLDG_NEG:
            continue
        lat, lng = grid.center(ix, iy)
        if not boundary.contains(Point(lng, lat)):
            continue
        neg.append({'ix': int(ix), 'iy': int(iy), 'lat': round(lat, 6), 'lng': round(lng, 6), 'tipo': 'negativo',
                    'confianca': None, 'changed_ha': 0.0, 'edificacoes': int(v['n']),
                    'estrato': 'denso' if v['n'] / 4 >= 20 else 'esparso'})   # 4 ha por célula de 200 m
    dense = [c for c in neg if c['estrato'] == 'denso']
    sparse = [c for c in neg if c['estrato'] == 'esparso']
    negs = _pick(dense, n_neg // 2, chosen, rng)
    negs += _pick(sparse, n_neg - len(negs), chosen + negs, rng)
    negs += _pick(neg, n_neg - len(negs), chosen + negs, rng)

    ordered = _route(chosen + negs)
    for i, p in enumerate(ordered, 1):
        p['ponto'] = f'{city_id[:3].upper()}-{i:02d}'
    return growth, ordered


def write(city_id, growth, points):
    out = ROOT / 'data/field' / city_id
    out.mkdir(parents=True, exist_ok=True)
    head = ['ponto', 'lat', 'lng', 'mapa', 'earth_historico', 'construcao_nova_2021_2026', 'tipo_construcao', 'unidades_aprox', 'foto_arquivo',
            'verificador', 'data_visita', 'observacao']
    with open(out / 'roteiro.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';')
        w.writerow(head)
        for p in points:
            w.writerow([p['ponto'], p['lat'], p['lng'], f"https://www.google.com/maps?q={p['lat']},{p['lng']}&t=k",
                        f"https://earth.google.com/web/@{p['lat']},{p['lng']},0a,600d,35y,0h,0t,0r",
                        '', '', '', '', '', '', ''])
    with open(out / 'gabarito.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f, delimiter=';')
        w.writerow(['ponto', 'tipo', 'confianca', 'estrato', 'changed_ha', 'edificacoes', 'valid_pct', 'ix', 'iy'])
        for p in points:
            w.writerow([p['ponto'], p['tipo'], p.get('confianca') or '', p.get('estrato') or '', p.get('changed_ha', 0),
                        p.get('edificacoes', ''), p.get('valid_pct', ''), p['ix'], p['iy']])
    feats = [{'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [p['lng'], p['lat']]},
              'properties': {'ponto': p['ponto']}} for p in points]
    (out / 'pontos.geojson').write_text(json.dumps({'type': 'FeatureCollection', 'features': feats}, ensure_ascii=False), encoding='utf-8')
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', required=True)
    parser.add_argument('--n', type=int, default=40)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    growth, points = plan(args.city, args.n, args.seed)
    out = write(args.city, growth, points)
    pos = sum(p['tipo'] == 'positivo' for p in points)
    print(f'{args.city}: {len(points)} pontos ({pos} positivos, {len(points) - pos} negativos) em {out}')


if __name__ == '__main__':
    main()
