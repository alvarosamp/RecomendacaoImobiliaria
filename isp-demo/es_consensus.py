"""Consenso dos leitores IA nos pontos do ES e comparação com o que o pipeline sinalizou.
Rótulos SIMULADOS (IA lendo imagem de satélite), não verdade de campo.
Pontos cujo ANTES veio em resolução menor usam leitura_A2/B2 no lugar de A/B."""
import csv, math, pathlib, collections
ROOT = pathlib.Path(__file__).parent / 'data/field'
CITIES = ['vitoria', 'vila-velha', 'serra', 'cariacica', 'guarapari', 'viana']
OVERRIDE = {'VITE-40': 'N'}          # lido por mim: ANTES com nuvem, DEPOIS costão sem construção


def rd(p):
    if not p.exists(): return {}
    return {r['ponto']: r for r in csv.DictReader(open(p, encoding='utf-8-sig'), delimiter=';')}


def wilson(k, n, z=1.645):
    if n == 0: return (float('nan'),) * 2
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def pct(k, n):
    if n == 0: return '  n/a'
    lo, hi = wilson(k, n)
    return f'{100*k/n:3.0f}% ({100*lo:.0f}-{100*hi:.0f}) n={n}'


rows = []
for c in CITIES:
    d = ROOT / f'{c}_es'
    g = rd(d / 'gabarito.csv')
    deg = set((d / 'folhas/degradadas.txt').read_text().split()) if (d / 'folhas/degradadas.txt').exists() else set()
    A, B, A2, B2 = rd(d / 'leitura_A.csv'), rd(d / 'leitura_B.csv'), rd(d / 'leitura_A2.csv'), rd(d / 'leitura_B2.csv')
    for p, r in g.items():
        a = (A2.get(p) if p in deg and p in A2 else A.get(p, {})).get('resposta', '?')
        b = (B2.get(p) if p in deg and p in B2 else B.get(p, {})).get('resposta', '?')
        cons = OVERRIDE.get(p) or (a if a == b else '?')
        rows.append(dict(cidade=c, ponto=p, a=a, b=b, cons=cons, deg=p in deg,
                         flag=r['tipo'] != 'nao_sinalizada',
                         tipo=r['tipo'], conf=r['confianca'], estrato=r['estrato']))


def block(title, rs):
    dec = [r for r in rs if r['cons'] in 'SN']
    S = [r for r in dec if r['cons'] == 'S']; N = [r for r in dec if r['cons'] == 'N']
    tp = sum(r['flag'] for r in S); tn = sum(not r['flag'] for r in N)
    prec_flag = [r for r in dec if r['flag']]
    ag = sum(r['a'] == r['b'] for r in rs)
    print(f"{title:26} n={len(rs):3} decididos={len(dec):3} '?'={len(rs)-len(dec):2} | obra(S)={len(S):2} "
          f"| sens {pct(tp, len(S))} | espec {pct(tn, len(N))} | precisao do alerta {pct(sum(r['cons']=='S' for r in prec_flag), len(prec_flag))} | acordo A=B {100*ag/len(rs):.0f}%")


print('=== Rótulos SIMULADOS por IA (2 leitores independentes, consenso; discordância = ?) ===')
block('ES TOTAL', rows)
for c in CITIES: block(c, [r for r in rows if r['cidade'] == c])
print('--- por tipo de sinalização ---')
for t in ('persistente', 'vegetacao_com_pegadas', 'vegetacao_sem_pegadas', 'nao_sinalizada'):
    rs = [r for r in rows if r['tipo'] == t]; dec = [r for r in rs if r['cons'] in 'SN']
    print(f"{t:24} n={len(rs):3} decididos={len(dec):3} com obra (S): {pct(sum(r['cons']=='S' for r in dec), len(dec))}")
print('--- por confiança do pipeline (somente sinalizadas) ---')
for cf in ('alta', 'media', 'baixa'):
    rs = [r for r in rows if r['flag'] and r['conf'] == cf]; dec = [r for r in rs if r['cons'] in 'SN']
    print(f"{cf:8} n={len(rs):3} decididos={len(dec):3} com obra (S): {pct(sum(r['cons']=='S' for r in dec), len(dec))}")
print('--- alerta alta+media apenas ---')
am = [r for r in rows if r['conf'] in ('alta', 'media')]; rest = [r for r in rows if r['conf'] not in ('alta', 'media')]
for r_ in (am, rest):
    pass
dec = [r for r in rows if r['cons'] in 'SN']
S = [r for r in dec if r['cons'] == 'S']; N = [r for r in dec if r['cons'] == 'N']
print('sens alta+media:', pct(sum(r['conf'] in ('alta', 'media') for r in S), len(S)), '| espec:', pct(sum(r['conf'] not in ('alta', 'media') for r in N), len(N)))
csv.writer(open(ROOT / 'es_consenso.csv', 'w', encoding='utf-8-sig', newline=''), delimiter=';').writerows(
    [['cidade', 'ponto', 'tipo', 'confianca_pipeline', 'leitor_A', 'leitor_B', 'consenso', 'ANTES_resolucao_menor']] +
    [[r['cidade'], r['ponto'], r['tipo'], r['conf'], r['a'], r['b'], r['cons'], int(r['deg'])] for r in rows])
