"""Modelo calibrado no Rio (verdade oficial HISRIO) e testado nos 240 pontos do ES (rotulos SIMULADOS por IA).
Features = estatisticas espectrais da celula de 200 m a partir dos compostos Sentinel-2 em cache. Validacao: blocos espaciais de ~5 km."""
import csv, sys, pathlib, warnings
import numpy as np
sys.path.insert(0, 'validation_sources'); sys.path.insert(0, '.')
import cache_signals as cs, common
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score
warnings.filterwarnings('ignore')
ROOT = pathlib.Path('.'); F = ['dNDVI_mean','dNDBI_mean','dNDVI_p10','dNDBI_p90','dNDVI_med','dNDBI_med','frac_veg_loss_10','frac_veg_loss_15','frac_veg_loss_20','frac_urb_.05_.10','frac_urb_.03_.05','frac_persist_loose','base_ndvi']
rd = lambda p: list(csv.DictReader(open(p, encoding='utf-8-sig'), delimiter=';'))

_ctx = {}
def ctx(city, lat, lng):
    if city not in _ctx:
        z = np.load(ROOT / f'data/growth-stats/{city}.npz')
        _ctx[city] = (common.grid_for(city), {(int(a), int(b)): (int(c), int(d), bool(e)) for a, b, c, d, e in zip(z['ix'], z['iy'], z['bldg'], z['census'], z['dense'])})
    grid, tab = _ctx[city]
    ix, iy = grid.index(lat, lng)
    b, c, d = tab.get((int(ix), int(iy)), (0, 0, False))
    return [np.log1p(b), np.log1p(c), float(d), float(b == 0)]

CTX = ['log_edif', 'log_censo', 'denso', 'sem_pegadas']
def feats(city, lat, lng):
    f = cs.cell_features(city, lat, lng)
    return None if f is None else [f[k] for k in F] + ctx(city, lat, lng)

# --- treino: Rio
X, y, g = [], [], []
for r in rd(ROOT / 'data/field/verdade_publica.csv'):
    if r['cidade'] != 'rio-de-janeiro': continue
    f = feats('rio-de-janeiro', float(r['lat']), float(r['lng']))
    if f is None: continue
    X.append(f); y.append(int(r['tipo'].startswith('obra'))); g.append((round(float(r['lat']) / 0.045), round(float(r['lng']) / 0.045)))
X, y = np.array(X), np.array(y); gid = np.array([hash(t) % 10**6 for t in g])
print(f'treino Rio: {len(y)} pontos, {y.sum()} com obra, {len(set(g))} blocos ~5 km')

# --- teste: ES (consenso IA, so decididos)
cons = {(r['cidade'], r['ponto']): r for r in rd(ROOT / 'data/field/es_consenso.csv')}
Xt, yt, meta = [], [], []
for c in ['vitoria','vila-velha','serra','cariacica','guarapari','viana']:
    for r in rd(ROOT / f'data/field/{c}_es/roteiro.csv'):
        k = cons.get((c, r['ponto']))
        if not k or k['consenso'] not in 'SN': continue
        f = feats(c, float(r['lat']), float(r['lng']))
        if f is None: continue
        Xt.append(f); yt.append(int(k['consenso'] == 'S')); meta.append((c, k['tipo'], k['confianca_pipeline']))
Xt, yt = np.array(Xt), np.array(yt)
print(f'teste ES: {len(yt)} pontos decididos, {yt.sum()} com obra')

models = {'logistica': lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.3, class_weight='balanced', max_iter=2000)),
          'gbm': lambda: GradientBoostingClassifier(n_estimators=150, max_depth=2, learning_rate=.05, subsample=.8, random_state=0),
          'so_queda_veg10': None}
def sens_at(score, yy, spec_target):
    thr = np.quantile(score[yy == 0], spec_target); return float((score[yy == 1] > thr).mean()), thr

pipe_pred = np.array([m[2] in ('alta','media') for m in meta])
print(f"\npipeline atual (alta+media) no ES: sens {pipe_pred[yt==1].mean():.0%} espec {(~pipe_pred)[yt==0].mean():.0%}")
for name, mk in models.items():
    if mk is None:
        cv = X[:, F.index('frac_veg_loss_10')]; te = Xt[:, F.index('frac_veg_loss_10')]
    else:
        cv = np.zeros(len(y))
        for tr, va in GroupKFold(5).split(X, y, gid):
            m = mk().fit(X[tr], y[tr]); cv[va] = m.predict_proba(X[va])[:, 1]
        te = mk().fit(X, y).predict_proba(Xt)[:, 1]
    a_cv = roc_auc_score(y, cv); a_te = roc_auc_score(yt, te)
    # corte fixado no RIO (espec 82% = igual ao pipeline), aplicado sem reajuste ao ES
    s, thr = sens_at(cv, y, .82)
    es_sens = float((te[yt == 1] > thr).mean()); es_spec = float((te[yt == 0] <= thr).mean())
    # corte que iguala a especificidade do pipeline no proprio ES (comparacao justa)
    s2, _ = sens_at(te, yt, (~pipe_pred)[yt == 0].mean())
    print(f"{name:15} AUC Rio(blocos) {a_cv:.2f} | AUC ES {a_te:.2f} | corte do Rio(espec82%): ES sens {es_sens:.0%} espec {es_spec:.0%} | ES sens com espec igual ao pipeline {s2:.0%}")
    if name == 'logistica':
        m = mk().fit(X, y); print('   coeficientes:', {k: round(v, 2) for k, v in zip(F, m[-1].coef_[0])})
        best = te
nm = np.array([m[1] == 'nao_sinalizada' for m in meta])
print('\nlogistica nos nao sinalizados do pipeline (onde ha perdas): AUC ES', round(roc_auc_score(yt[nm], best[nm]), 2) if len(set(yt[nm])) > 1 else 'n/a', f'(n={nm.sum()}, obras={yt[nm].sum()})')
