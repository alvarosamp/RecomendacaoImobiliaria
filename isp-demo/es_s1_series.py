"""Etapa 1 · radar Sentinel-1 em SERIE TEMPORAL nos 240 pontos do ES.
Por cidade: uma orbita fixa (a de mais cenas), ~1 cena a cada ~36 dias de 2021-04 a 2026-11. Para cada cena le a media linear (dB) da janela de 200 m de
cada ponto e subtrai a mediana da cena sobre os pontos da cidade (tira offset de sensor/umidade). Features: salto (melhor ponto de quebra), delta
final-inicial, inclinacao, em VV e VH. Rotulos: consenso simulado por IA (es_consenso.csv). Saida: data/field/es_s1_series.csv"""
import csv, math, sys, requests, numpy as np
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import s1_pilot as s1
ROOT = Path(__file__).parent
CITIES = ['vitoria', 'vila-velha', 'serra', 'cariacica', 'guarapari', 'viana']
STEP = 3
SUF = sys.argv[1] if len(sys.argv) > 1 else 'es'          # 'es' = amostra 1, 'es2' = amostra 2

def read_scene(f, pts, token):
    import rasterio
    from pyproj import Transformer
    from rasterio.windows import from_bounds
    out = {}
    for band in ('vv', 'vh'):
        vals = []
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR'):
                with rasterio.open(f"{f['assets'][band]['href']}?{token}") as src:
                    tr = Transformer.from_crs(4326, src.crs, always_xy=True)
                    for p in pts:
                        x, y = tr.transform(p['lng'], p['lat']); h = 100
                        try:
                            a = src.read(1, window=from_bounds(x-h, y-h, x+h, y+h, src.transform), boundless=False, masked=True)
                            v = a.compressed().astype(float); v = v[v > 0]
                            vals.append(10*math.log10(v.mean()) if a.size >= 100 and a.mask.mean() <= .3 and len(v) >= 100 else np.nan)
                        except Exception:
                            vals.append(np.nan)
        except Exception:
            vals = [np.nan]*len(pts)
        out[band] = vals
    return out

def feats(t, v):
    ok = np.isfinite(v); t, v = t[ok], v[ok]
    if len(v) < 14: return None
    best = (0, 0)
    for k in range(4, len(v)-3):
        d = v[k:].mean() - v[:k].mean()
        if abs(d) > abs(best[0]): best = (d, k)
    n = max(4, len(v)//4)
    return dict(salto=best[0], delta=float(np.median(v[-n:]) - np.median(v[:n])), incl=float(np.polyfit(t, v, 1)[0]*365), ruido=float(np.std(np.diff(v))))

def main():
    token = requests.get(s1.TOKEN, timeout=60).json()['token']
    rows = []
    for c in CITIES:
        pts = [dict(ponto=r['ponto'], lat=float(r['lat']), lng=float(r['lng'])) for r in s1.rd(ROOT/f'data/field/{c}_{SUF}/roteiro.csv')]
        bbox = [min(p['lng'] for p in pts)-.01, min(p['lat'] for p in pts)-.01, max(p['lng'] for p in pts)+.01, max(p['lat'] for p in pts)+.01]
        scenes = s1.search(bbox, '2021-04-01/2026-11-30')
        from collections import Counter
        orb = Counter(map(s1.orbit_of, scenes)).most_common(1)[0][0]
        sc = [f for f in scenes if s1.orbit_of(f) == orb][::STEP]
        print(f'{c}: orbita {orb}, {len(sc)} cenas', flush=True)
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(lambda f: read_scene(f, pts, token), sc))
        t = np.array([(np.datetime64(f['properties']['datetime'][:10]) - np.datetime64('2021-01-01')).astype(int) for f in sc], float)
        for band in ('vv', 'vh'):
            M = np.array([r[band] for r in res], float)                   # cenas x pontos
            M = M - np.nanmedian(M, axis=1, keepdims=True)
            for j, p in enumerate(pts):
                f = feats(t, M[:, j])
                if f: p.setdefault('f', {})[band] = f
        for p in pts:
            if 'f' in p and set(p['f']) == {'vv', 'vh'}:
                rows.append({'cidade': c, 'ponto': p['ponto'], **{f'{b}_{k}': v for b in ('vv', 'vh') for k, v in p['f'][b].items()}})
        print(f'  {sum(1 for r in rows if r["cidade"]==c)} pontos com serie valida', flush=True)
    with open(ROOT/('data/field/es_s1_series.csv' if SUF == 'es' else f'data/field/{SUF}_s1_series.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(rows[0]), delimiter=';'); w.writeheader(); w.writerows(rows)

if __name__ == '__main__':
    main()
