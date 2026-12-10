"""Confirmacao na amostra 2 do ES (pontos novos, leitura cega por 2 agentes). Regra FIXADA antes: radar forte = vv_salto > 0.85 dB;
combinado = pipeline alta+media OU radar forte. Rotulos SIMULADOS por IA."""
import csv, math, numpy as np
from sklearn.metrics import roc_auc_score
CITIES = ['vitoria', 'vila-velha', 'serra', 'cariacica', 'guarapari', 'viana']; CUT = 0.85
rd = lambda p: list(csv.DictReader(open(p, encoding='utf-8-sig'), delimiter=';'))
import pathlib; ROOT = pathlib.Path('data/field')
def wil(k, n, z=1.645):
    if n == 0: return 'n/a'
    p = k/n; d = 1+z*z/n; c = (p+z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return f'{100*p:.0f}% ({100*max(0,c-h):.0f}-{100*min(1,c+h):.0f}) n={n}'
S1 = {(r['cidade'], r['ponto']): r for r in rd(ROOT/'es2_s1_series.csv')}
rows = []
for c in CITIES:
    d = ROOT/f'{c}_es2'; g = {r['ponto']: r for r in rd(d/'gabarito.csv')}
    A = {r['ponto']: r['resposta'] for r in rd(d/'leitura_A.csv')}; B = {r['ponto']: r['resposta'] for r in rd(d/'leitura_B.csv')}
    for p, r in g.items():
        a, b = A.get(p, '?'), B.get(p, '?'); cons = a if a == b else '?'
        s = S1.get((c, p))
        rows.append(dict(c=c, p=p, a=a, b=b, cons=cons, tipo=r['tipo'], conf=r['confianca'], vv=float(s['vv_salto']) if s else np.nan, vvd=float(s['vv_delta']) if s else np.nan))
print(f"{len(rows)} pontos; '?' {sum(r['cons']=='?' for r in rows)}; acordo A=B {100*np.mean([r['a']==r['b'] for r in rows]):.0f}%")
dec = [r for r in rows if r['cons'] in ('S', 'N') and not np.isnan(r['vv'])]
y = np.array([r['cons'] == 'S' for r in dec]); vv = np.array([r['vv'] for r in dec]); vvd = np.array([r['vvd'] for r in dec])
pipe = np.array([r['conf'] in ('alta', 'media') for r in dec]); rad = vv > CUT; comb = pipe | rad
print(f'decididos {len(y)}, com obra {y.sum()}')
def line(n, m): print(f'{n:28} sens {wil(int(m[y].sum()), int(y.sum()))} | espec {wil(int((~m)[~y].sum()), int((~y).sum()))}')
line('pipeline alta+media', pipe); line('radar forte (corte fixo)', rad); line('combinado (corte fixo)', comb)
print(f'AUC vv_salto {roc_auc_score(y, vv):.2f} | vv_delta {roc_auc_score(y, vvd):.2f}')
nm = np.array([r['tipo'] == 'nao_sinalizada' for r in dec])
if nm.sum() and y[nm].sum() and (~y[nm]).sum(): print(f'nao sinalizados: n={nm.sum()}, obras={y[nm].sum()}, AUC vv_salto {roc_auc_score(y[nm], vv[nm]):.2f}; radar forte pega {wil(int(rad[nm & y].sum()), int((nm & y).sum()))}')
