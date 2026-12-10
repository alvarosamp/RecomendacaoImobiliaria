import csv, numpy as np
from sklearn.metrics import roc_auc_score
rd = lambda p: list(csv.DictReader(open(p, encoding='utf-8-sig'), delimiter=';'))
cons = {(r['cidade'], r['ponto']): r for r in rd('data/field/es_consenso.csv')}
rows = []
for r in rd('data/field/es_s1_series.csv'):
    k = cons[(r['cidade'], r['ponto'])]
    if k['consenso'] in ('S', 'N'):
        rows.append(dict(r, y=int(k['consenso'] == 'S'), tipo=k['tipo'], conf=k['confianca_pipeline']))
y = np.array([r['y'] for r in rows]); print(len(y), 'decididos,', y.sum(), 'com obra')
feats = [k for k in rows[0] if k.startswith(('vv_', 'vh_'))]
def boot(yy, s, n=1000, seed=0):
    rg = np.random.default_rng(seed); a = []
    for _ in range(n):
        i = rg.integers(0, len(yy), len(yy))
        if 0 < yy[i].sum() < len(i): a.append(roc_auc_score(yy[i], s[i]))
    return np.quantile(a, [.05, .95])
def table(mask, title):
    yy = y[mask]
    print(f'\n{title}: n={mask.sum()}, obras={yy.sum()}')
    for f in feats:
        s = np.array([float(r[f]) for r in rows])[mask]; a = roc_auc_score(yy, s); a = a if a >= .5 else 1 - a
        sign = '+' if roc_auc_score(yy, s) >= .5 else '-'
        lo, hi = boot(yy, s if sign == '+' else -s); print(f'  {f:12} AUC {a:.2f} ({lo:.2f}-{hi:.2f}) sinal {sign}')
table(np.ones(len(y), bool), 'TODOS')
table(np.array([r['tipo'] == 'nao_sinalizada' for r in rows]), 'NAO SINALIZADOS (onde o pipeline perde)')
# complemento: pipeline alta+media OU radar forte, sensibilidade/especificidade
pipe = np.array([r['conf'] in ('alta', 'media') for r in rows])
s = np.array([float(r['vv_salto']) for r in rows]); sg = 1 if roc_auc_score(y, s) >= .5 else -1; s = sg * s
print('\ncombinado pipeline OR radar(vv_salto) com limiar por quantil da especificidade entre os negativos:')
for q in (.95, .90, .85, .80):
    thr = np.quantile(s[y == 0], q); comb = pipe | (s > thr)
    print(f'  radar espec {q:.0%}: combinado sens {comb[y==1].mean():.0%} espec {(~comb)[y==0].mean():.0%} (pipeline sozinho {pipe[y==1].mean():.0%}/{(~pipe)[y==0].mean():.0%}); radar sozinho sens {(s>thr)[y==1].mean():.0%}')
