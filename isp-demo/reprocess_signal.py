"""Etapa 1 · reprocessa os 25 municípios com o sinal contínuo de queda de vegetação, SEM baixar nada.

Uma célula tem evidência de satélite se (a) passa o critério antigo de mudança persistente (limiares por estrato, lidos de
data/growth-stats/<cidade>.npz) OU (b) a fração de pixels com ΔNDVI <= -0,10 (recente 2025-26 contra base 2021/23/24, calculada dos
compostos anuais já em cache) é >= --cut (padrão 0,10). Pegadas e Censo entram como antes (growth_core.triangulate).
Motivo: validation_sources / docs/etapa1-validacao-fontes.md (Rio: AUC 0,90; corte 0,10 = sens. 76% / espec. 98,5% contra o HISRIO).
Faz cópia de data/growth em data/growth_v2_regra_persistente antes de gravar.

    ISP_CACHE_DIR=D:/isp-data python reprocess_signal.py [--cut 0.10] [--city vitoria ...] [--dry]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'validation_sources'))
import cache_signals as cs  # noqa: E402
import common  # noqa: E402
import growth_collect as gc  # noqa: E402
import growth_core as core  # noqa: E402
from pyproj import Transformer  # noqa: E402


def veg_loss(city, ix, iy):
    grid = common.grid_for(city)
    tr = Transformer.from_crs(4326, cs.city_epsg(city), always_xy=True)
    out = np.full(len(ix), np.nan)
    for i, (a, b) in enumerate(zip(ix.tolist(), iy.tolist())):
        lat, lng = grid.center(a, b)
        x, y = tr.transform(lng, lat)
        f = cs.features(cs.sample(city, *cs.window_xy(x, y)))
        if f:
            out[i] = f['frac_veg_loss_10']
        if i % 4000 == 0:
            cs._blocks.clear()          # evita crescer sem limite em cidades grandes
    cs._blocks.clear()
    return out


def persistent_px(z):
    """Pixels persistentes no limiar do estrato de cada célula (igual ao pipeline antigo)."""
    na, nb = list(z['cal_ndbi']), list(z['cal_ndvi'])
    pick = {k: (na.index(min(na, key=lambda v: abs(v - s['d_ndbi']))), nb.index(min(nb, key=lambda v: abs(v - s['d_ndvi']))))
            for k, s in core.STRATA.items()}
    c = z['counts']
    dense = z['dense']
    return np.where(dense, c[:, pick['denso'][0], pick['denso'][1]], c[:, pick['esparso'][0], pick['esparso'][1]])


def reprocess(city, cut):
    path = ROOT / 'data' / 'growth_v2_regra_persistente' / f'{city}.json'      # sempre parte da versão anterior (sem acumular)
    old = json.loads(path.read_text(encoding='utf-8'))
    z = np.load(ROOT / 'data' / 'growth-stats' / f'{city}.npz')
    grid = common.grid_for(city)
    factor = (old['meta'].get('census') or {}).get('coverage_factor') or 1.0
    persist = persistent_px(z)
    vl = veg_loss(city, z['ix'], z['iy'])
    cells = []
    for i in range(len(z['ix'])):
        px, valid, bldg = int(z['px'][i]), int(z['valid'][i]), int(z['bldg'][i])
        census = int(z['census'][i]) or None
        changed = float(persist[i])
        veg_ok = bool(np.isfinite(vl[i]) and vl[i] >= cut and px > 0)   # validade própria: >=50% dos pixels com NDVI nos compostos
        eff = changed if changed >= core.MIN_CHANGED_PX else (core.MIN_CHANGED_PX if veg_ok else changed)
        valid_eff = px if (veg_ok and changed < core.MIN_CHANGED_PX) else valid       # triangulate também confere a validade do critério antigo
        tier, ev = core.triangulate(eff, valid_eff, px, bldg, census, factor)
        if not tier:
            continue
        if veg_ok and changed < core.MIN_CHANGED_PX:       # troca a frase do critério antigo pela do novo
            ev = [e for e in ev if not e.startswith('Satélite:')]
            ev.insert(0, f'Satélite: {vl[i] * 100:.0f}% dos pixels de 20 m com queda de vegetação (ΔNDVI ≤ -0,10)')
        ix, iy = int(z['ix'][i]), int(z['iy'][i])
        lat, lng = grid.center(ix, iy)
        changed_ha = changed * core.RES ** 2 / 1e4 if changed >= core.MIN_CHANGED_PX else vl[i] * px * core.RES ** 2 / 1e4
        cells.append({'ix': ix, 'iy': iy, 'lat': round(lat, 6), 'lng': round(lng, 6), 'confianca': tier, 'changed_ha': round(float(changed_ha), 2),
                      'valid_pct': round(100 * valid / px, 1) if px else None, 'edificacoes': bldg,
                      'queda_vegetacao_pct': None if not np.isfinite(vl[i]) else round(float(vl[i]) * 100, 1),
                      'censo_2022': census, 'estrato': 'denso' if z['dense'][i] else 'esparso', 'evidencias': ev,
                      'criterio': 'persistente' if changed >= core.MIN_CHANGED_PX else 'queda_vegetacao'})
    order = {'alta': 0, 'media': 1, 'baixa': 2}
    cells.sort(key=lambda r: (order[r['confianca']], -r['changed_ha']))
    credible = [c for c in cells if c['confianca'] in ('alta', 'media')]
    built = old['summary'].get('area_edificada_ha') or 0
    changed_ha = sum(c['changed_ha'] for c in credible)
    summary = {'celulas_por_confianca': {t: sum(1 for c in cells if c['confianca'] == t) for t in order},
               'changed_ha_alta_media': round(changed_ha, 1), 'area_edificada_ha': built,
               'indice_crescimento': round(changed_ha / built, 5) if built else None,
               'celulas_so_queda_vegetacao': sum(1 for c in cells if c['criterio'] == 'queda_vegetacao')}
    meta = dict(old['meta'])
    meta['sinal'] = {'regra': 'persistente OU fracao_queda_ndvi>=corte', 'corte_queda_ndvi_10': cut, 'fonte': 'docs/etapa1-validacao-fontes.md',
                     'reprocessado_em': common.now() if hasattr(common, 'now') else None}
    meta['limitations'] = list(old['meta'].get('limitations', [])) + [
        'Critério de queda de vegetação validado só no Rio (empreendimentos grandes do HISRIO); em pontos rotulados por IA a sensibilidade é baixa.',
        'Queda de vegetação também ocorre por desmatamento, lavoura e estação: células com criterio=queda_vegetacao e sem pegadas ficam em confiança baixa.']
    return {'meta': meta, 'summary': summary, 'cells': cells}, old['summary']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cut', type=float, default=0.10)
    ap.add_argument('--city', nargs='*')
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    src, bak = ROOT / 'data' / 'growth', ROOT / 'data' / 'growth_v2_regra_persistente'
    cities = a.city or sorted(p.stem for p in bak.glob('*.json')) if bak.exists() else sorted(p.stem for p in src.glob('*.json'))
    if not bak.exists():
        shutil.copytree(src, bak)
        print(f'backup em {bak}')
    for city in cities:
        new, old_sum = reprocess(city, a.cut)
        print(f"{city:22s} antes {old_sum['celulas_por_confianca']}  depois {new['summary']['celulas_por_confianca']}  só-vegetação {new['summary']['celulas_so_queda_vegetacao']}", flush=True)
        if not a.dry:
            (src / f'{city}.json').write_text(json.dumps(new, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


if __name__ == '__main__':
    main()
