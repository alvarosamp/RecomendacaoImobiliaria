"""Etapa 1 · calibração dos limiares do satélite contra pontos verificados.

Usa data/growth-stats/<cidade>.npz (contagem de pixels com mudança persistente por par de limiares, guardada em TODAS as
células) e as respostas S/N/? dos pontos de campo. Para cada estrato (denso/esparso), cada par (NDBI, NDVI) e cada mínimo
de pixels, mede quantos pontos "com construção nova" o corte pega (sensibilidade) e quantos "sem obra" ele deixa passar
limpos (especificidade), e compara com o corte atual.

    python calibrate_thresholds.py --city vitoria nova-iguacu [--answers leitura_ia.csv] [--top 5]

Cuidado: com poucas dezenas de pontos o melhor corte é frágil. Os números servem de primeira aproximação e de
direção (relaxar ou apertar), não de calibração final. Pontos "?" ficam fora.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

import growth_core as core

ROOT = Path(__file__).resolve().parent
MIN_PX = (4, 6, 8, 12, 16, 24)
VERDICT_MIN = .70


def _read(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter=';'))


def load_points(cities, answers='leitura_ia.csv', field=ROOT / 'data/field', stats=ROOT / 'data/growth-stats'):
    """Um registro por ponto verificado com S/N: estrato, rótulo (1 = construção nova) e estatística da célula."""
    out, missing = [], 0
    for city in cities:
        z = np.load(Path(stats) / f'{city}.npz')
        index = {(int(a), int(b)): i for i, (a, b) in enumerate(zip(z['ix'], z['iy']))}
        ans = {r['ponto']: r.get('resposta') or r.get('construcao_nova_2021_2026') for r in _read(Path(field) / city / answers)}
        for g in _read(Path(field) / city / 'gabarito.csv'):
            resp = (ans.get(g['ponto']) or '').strip().upper()
            if resp not in ('S', 'N'):
                continue
            i = index.get((int(g['ix']), int(g['iy'])))
            if i is None:
                missing += 1
                continue
            out.append({'cidade': city, 'ponto': g['ponto'], 'tipo': g['tipo'], 'estrato': 'denso' if z['dense'][i] else 'esparso',
                        'y': 1 if resp == 'S' else 0, 'px': int(z['px'][i]), 'valid': int(z['valid'][i]),
                        'counts': z['counts'][i], 'cal_ndbi': z['cal_ndbi'], 'cal_ndvi': z['cal_ndvi']})
    return out, missing


def confusion(points, a, b, min_px, min_valid=core.MIN_VALID):
    tp = fp = fn = tn = 0
    for p in points:
        usable = p['px'] > 0 and p['valid'] / p['px'] >= min_valid
        pred = usable and p['counts'][a, b] >= min_px
        if p['y'] and pred:
            tp += 1
        elif p['y']:
            fn += 1
        elif pred:
            fp += 1
        else:
            tn += 1
    return tp, fp, fn, tn


def metrics(tp, fp, fn, tn):
    sens = tp / (tp + fn) if tp + fn else float('nan')
    spec = tn / (tn + fp) if tn + fp else float('nan')
    prec = tp / (tp + fp) if tp + fp else float('nan')
    return sens, spec, prec


def sweep(points, estrato):
    pts = [p for p in points if p['estrato'] == estrato]
    rows = []
    for a in range(len(core.CAL_NDBI)):
        for b in range(len(core.CAL_NDVI)):
            for m in MIN_PX:
                tp, fp, fn, tn = confusion(pts, a, b, m)
                sens, spec, prec = metrics(tp, fp, fn, tn)
                youden = (0 if np.isnan(sens) else sens) + (0 if np.isnan(spec) else spec) - 1
                rows.append({'ndbi': core.CAL_NDBI[a], 'ndvi': core.CAL_NDVI[b], 'min_px': m, 'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
                             'sens': sens, 'spec': spec, 'prec': prec, 'youden': youden})
    return pts, rows


def current_cut(estrato):
    s = core.STRATA[estrato]
    return s['d_ndbi'], s['d_ndvi'], core.MIN_CHANGED_PX


def fmt(x):
    return '  n/a' if x != x else f'{x:4.0%}'


def report(points, top=5):
    lines = []
    for estrato in ('denso', 'esparso'):
        pts, rows = sweep(points, estrato)
        pos = sum(p['y'] for p in pts)
        lines.append(f"\nEstrato {estrato}: {len(pts)} pontos verificados ({pos} com obra, {len(pts) - pos} sem obra)")
        if len(pts) < 8 or pos < 3 or len(pts) - pos < 3:
            lines.append('  amostra pequena demais para calibrar este estrato (precisa de ao menos 3 com obra e 3 sem obra)')
            continue
        cur = current_cut(estrato)
        base = next((r for r in rows if (r['ndbi'], r['ndvi'], r['min_px']) == cur), None)
        if base:
            lines.append(f"  corte atual (NDBI >= {cur[0]}, NDVI <= {cur[1]}, >= {cur[2]} px): sens {fmt(base['sens'])}, espec {fmt(base['spec'])}, "
                         f"prec {fmt(base['prec'])} (TP {base['tp']} FP {base['fp']} FN {base['fn']} TN {base['tn']})")
        ranked = sorted(rows, key=lambda r: (-r['youden'], r['fp'], -r['min_px']))[:top]
        lines.append(f"  melhores {top} por Youden (sens + espec - 1):")
        for r in ranked:
            ok = '  <= atende 70%/70%' if r['sens'] >= VERDICT_MIN and r['spec'] >= VERDICT_MIN else ''
            lines.append(f"    NDBI >= {r['ndbi']:.2f}, NDVI <= {r['ndvi']:+.2f}, >= {r['min_px']:2d} px: sens {fmt(r['sens'])}, espec {fmt(r['spec'])}, "
                         f"prec {fmt(r['prec'])} (TP {r['tp']} FP {r['fp']} FN {r['fn']} TN {r['tn']}){ok}")
        meets = [r for r in rows if r['sens'] >= VERDICT_MIN and r['spec'] >= VERDICT_MIN]
        lines.append(f"  cortes que atendem 70% de sensibilidade e de especificidade: {len(meets)} de {len(rows)}")
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', nargs='+', required=True)
    parser.add_argument('--answers', default='leitura_ia.csv', help='arquivo em data/field/<cidade>/ (coluna resposta ou construcao_nova_2021_2026)')
    parser.add_argument('--top', type=int, default=5)
    args = parser.parse_args()
    points, missing = load_points(args.city, args.answers)
    print(f'{len(points)} pontos com resposta S/N encontrados nas estatísticas ({missing} fora das células com satélite).')
    print(report(points, args.top))


if __name__ == '__main__':
    main()
