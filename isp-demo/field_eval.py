"""Etapa 1 · confere o roteiro de campo preenchido contra a previsão do método.

Lê data/field/<cidade>/roteiro.csv (respostas) e gabarito.csv (previsão), junta as cidades e calcula,
POR ESTRATO (denso/esparso):
  precisão dos positivos  = pontos marcados pelo método com construção nova confirmada (S)
  acerto dos negativos    = pontos não marcados sem construção nova (N)
  taxa de '?'             = respostas inconclusivas (ficam fora da conta; > 15% pede nova checagem)
Compara com o critério de aceite (70%) e mostra o intervalo de confiança de Wilson (n é pequeno).
Também mostra o acerto dos positivos por faixa de área alterada (dose-resposta).

    python field_eval.py --city vitoria nova-iguacu [--min 0.70]
"""
import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
YES, NO, UNSURE = {'s', 'sim', 'y', '1'}, {'n', 'nao', 'não', '0'}, {'?', 'duvida', 'dúvida'}


def wilson(k, n, z=1.96):
    """Intervalo de confiança de Wilson para uma proporção."""
    if n == 0:
        return (float('nan'), float('nan'))
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def _read(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f, delimiter=';'))


def load(cities, root=ROOT / 'data/field'):
    """Junta roteiro (resposta) e gabarito (previsão) por ponto. Devolve lista de dicts."""
    rows = []
    for city in cities:
        answers = {r['ponto']: r for r in _read(Path(root) / city / 'roteiro.csv')}
        for g in _read(Path(root) / city / 'gabarito.csv'):
            a = (answers.get(g['ponto'], {}).get('construcao_nova_2021_2026') or '').strip().lower()
            if a in YES:
                resp = 'S'
            elif a in NO:
                resp = 'N'
            elif a in UNSURE:
                resp = '?'
            else:
                resp = None                       # ainda não preenchido (ou valor inválido)
            rows.append({'cidade': city, 'ponto': g['ponto'], 'tipo': g['tipo'], 'estrato': g['estrato'] or 'indef',
                         'confianca': g['confianca'], 'changed_ha': float(g['changed_ha'] or 0), 'resp': resp,
                         'bruto': a})
    return rows


def evaluate(rows, minimum=0.70, max_unsure=0.15):
    pending = [r for r in rows if r['resp'] is None]
    out = {'pendentes': len(pending), 'invalidos': [r['ponto'] for r in pending if r['bruto']], 'estratos': {}}
    for estrato in sorted({r['estrato'] for r in rows}):
        sub = [r for r in rows if r['estrato'] == estrato and r['resp'] is not None]
        e = {}
        for tipo, hit in (('positivo', 'S'), ('negativo', 'N')):
            part = [r for r in sub if r['tipo'] == tipo]
            valid = [r for r in part if r['resp'] != '?']
            k = sum(r['resp'] == hit for r in valid)
            lo, hi = wilson(k, len(valid))
            rate = k / len(valid) if valid else float('nan')
            e[tipo] = {'n_valido': len(valid), 'acertos': k, 'taxa': rate, 'ic95': (lo, hi),
                       'inconclusivos': len(part) - len(valid),
                       'pct_inconclusivo': (len(part) - len(valid)) / len(part) if part else 0.0,
                       'passa': bool(valid) and rate >= minimum,
                       'passa_ic': bool(valid) and lo >= minimum,
                       'rechecar': bool(part) and (len(part) - len(valid)) / len(part) > max_unsure}
        out['estratos'][estrato] = e
    # dose-resposta: positivos em faixas de area alterada
    pos = sorted((r for r in rows if r['tipo'] == 'positivo' and r['resp'] in ('S', 'N')), key=lambda r: r['changed_ha'])
    bands = []
    if len(pos) >= 4:
        q = len(pos) // 4
        for i in range(4):
            part = pos[i * q:(i + 1) * q if i < 3 else len(pos)]
            bands.append({'ha': (part[0]['changed_ha'], part[-1]['changed_ha']), 'n': len(part),
                          'taxa': sum(r['resp'] == 'S' for r in part) / len(part)})
    out['faixas_changed_ha'] = bands
    return out


def report(result, minimum):
    lines = []
    if result['pendentes']:
        lines.append(f"ATENÇÃO: {result['pendentes']} ponto(s) sem resposta válida (use S, N ou ?). "
                     + (f"Valores não reconhecidos: {', '.join(result['invalidos'])}" if result['invalidos'] else ''))
    for estrato, e in result['estratos'].items():
        lines.append(f'\nEstrato {estrato}')
        for tipo, r in e.items():
            if r['n_valido'] == 0 and not r['inconclusivos']:
                lines.append(f'  {tipo}: sem respostas')
                continue
            ic = f"{r['ic95'][0]:.0%}–{r['ic95'][1]:.0%}" if r['n_valido'] else 'n/a'
            veredito = 'PASSA' if r['passa_ic'] else ('passa no valor, mas o IC inclui < %d%%' % round(minimum * 100) if r['passa'] else 'REPROVA')
            lines.append(f"  {tipo}: {r['acertos']}/{r['n_valido']} = {r['taxa']:.0%} (IC95 {ic}) · {veredito}"
                         + (f" · {r['inconclusivos']} '?' ({r['pct_inconclusivo']:.0%})" if r['inconclusivos'] else '')
                         + (' · RECHECAR (> 15% de ?)' if r['rechecar'] else ''))
    if result['faixas_changed_ha']:
        lines.append('\nPositivos confirmados por faixa de área alterada (dose-resposta):')
        for b in result['faixas_changed_ha']:
            lines.append(f"  {b['ha'][0]:.3f}–{b['ha'][1]:.3f} ha: {b['taxa']:.0%} (n={b['n']})")
    verdicts = [r['passa'] for e in result['estratos'].values() for r in e.values() if r['n_valido']]
    if verdicts:
        lines.append('\nCritério da fase (valor observado ≥ %d%% em todos os estratos e tipos): %s'
                     % (round(minimum * 100), 'ATENDIDO (provisório)' if all(verdicts) and not result['pendentes'] else 'NÃO atendido ou incompleto'))
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', nargs='+', required=True)
    parser.add_argument('--min', type=float, default=0.70)
    args = parser.parse_args()
    print(report(evaluate(load(args.city), args.min), args.min))


if __name__ == '__main__':
    main()
