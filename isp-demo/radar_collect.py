"""Etapa 1 · coleta do radar Sentinel-1 (RTC, Planetary Computer) para TODAS as células de um município e gera a fila "revisar depois".

Por cidade: busca cenas 2021-04..hoje, fixa a órbita com mais cenas, usa 1 de cada 3 (~36 dias). Cada cena é lida UMA vez
na janela do município a 20 m (média, resample average) e a média linear da janela de 200 m centrada em cada célula sai de
imagens integrais (mesma medida do piloto es_s1_series.py, que leu a janela de 200 m por ponto). Depois normaliza por cena
(mediana sobre as células), calcula o salto em VV (radar_core) e grava data/radar/<cidade>.json.
Células já sinalizadas alta/média pelo óptico ficam fora da fila (a fila é do que o óptico não viu).

    ISP_CACHE_DIR=D:/isp-data python radar_collect.py vitoria vila-velha serra cariacica guarapari viana
"""
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests

import radar_core as rc
import s1_pilot as s1
from validation_sources import common

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'data' / 'radar'
STEP = 3
HALF = 5            # meia janela em pixels de 20 m (janela de 200 m)
MIN_VALID_PX = 70   # 70% de 100 px, como no piloto


def read_scene(f, xy, token):
    """Média linear (dB) da janela de 200 m de cada célula, para VV. xy: (n,2) em CRS do raster não necessariamente; reprojeta aqui."""
    import rasterio
    from pyproj import Transformer
    from rasterio.enums import Resampling
    from rasterio.windows import Window
    lng, lat = xy[:, 0], xy[:, 1]
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR'):
            with rasterio.open(f"{f['assets']['vv']['href']}?{token}") as src:
                tr = Transformer.from_crs(4326, src.crs, always_xy=True)
                x, y = tr.transform(lng, lat)
                res = abs(src.transform.a)
                f_ = max(1, int(round(20 / res)))                      # fator para 20 m
                rows, cols = rasterio.transform.rowcol(src.transform, x, y)
                rows, cols = np.asarray(rows), np.asarray(cols)
                pad = HALF * f_ + f_
                r0, c0 = max(0, rows.min() - pad), max(0, cols.min() - pad)
                r1, c1 = min(src.height, rows.max() + pad), min(src.width, cols.max() + pad)
                if r1 - r0 < 2 or c1 - c0 < 2:
                    return np.full(len(x), np.nan)
                h, w = (r1 - r0) // f_, (c1 - c0) // f_
                a = src.read(1, window=Window(c0, r0, w * f_, h * f_), out_shape=(h, w), resampling=Resampling.average, masked=True)
                v = np.ma.filled(a.astype(float), np.nan)
                ok = np.isfinite(v) & (v > 0)
                val = np.where(ok, v, 0.0)
                I = np.pad(val.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
                N = np.pad(ok.astype(float).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
                rr = ((rows - r0) / f_).astype(int)
                cc = ((cols - c0) / f_).astype(int)
                ra, rb = np.clip(rr - HALF, 0, h), np.clip(rr + HALF, 0, h)
                ca, cb = np.clip(cc - HALF, 0, w), np.clip(cc + HALF, 0, w)
                box = lambda M: M[rb, cb] - M[ra, cb] - M[rb, ca] + M[ra, ca]
                s, n = box(I), box(N)
                inside = (rr - HALF >= 0) & (rr + HALF <= h) & (cc - HALF >= 0) & (cc + HALF <= w)
                with np.errstate(all='ignore'):
                    db = 10 * np.log10(s / n)
                db[~(inside & (n >= MIN_VALID_PX))] = np.nan
                return db
    except Exception:
        return np.full(len(lng), np.nan)


def run(city, token):
    OUT.mkdir(parents=True, exist_ok=True)
    grid = common.grid_for(city)
    st = np.load(ROOT / 'data' / 'growth-stats' / f'{city}.npz')
    ix, iy = st['ix'].astype(int), st['iy'].astype(int)
    centers = np.array([grid.center(a, b) for a, b in zip(ix.tolist(), iy.tolist())])      # (lat, lng)
    xy = np.column_stack([centers[:, 1], centers[:, 0]])
    g = json.load(open(ROOT / 'data' / 'growth' / f'{city}.json', encoding='utf-8'))
    tier = {(c['ix'], c['iy']): c['confianca'] for c in g['cells']}
    bbox = [xy[:, 0].min() - .01, xy[:, 1].min() - .01, xy[:, 0].max() + .01, xy[:, 1].max() + .01]
    scenes = s1.search(bbox, f'2021-04-01/{datetime.now(timezone.utc):%Y-%m-%d}')
    from collections import Counter
    orb = Counter(map(s1.orbit_of, scenes)).most_common(1)[0][0]
    sc = [f for f in scenes if s1.orbit_of(f) == orb][::STEP]
    print(f'{city}: {len(ix)} células, órbita {orb}, {len(sc)} cenas', flush=True)
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda f: read_scene(f, xy, token), sc))
    t = np.array([(np.datetime64(f['properties']['datetime'][:10]) - np.datetime64('2021-01-01')).astype(int) for f in sc], float)
    M = rc.normalize_scenes(np.array(res))
    cells = []
    for j in range(len(ix)):
        f = rc.series_features(t, M[:, j])
        cells.append(dict(ix=int(ix[j]), iy=int(iy[j]), lat=round(float(centers[j, 0]), 6), lng=round(float(centers[j, 1]), 6),
                          vv=f, optico=tier.get((int(ix[j]), int(iy[j])))))
    queue = rc.review_queue(cells)
    nan = float('nan')
    np.savez_compressed(OUT / f'{city}_series.npz', ix=ix, iy=iy, salto=np.array([c['vv']['salto'] if c['vv'] else nan for c in cells]),
                        delta=np.array([c['vv']['delta'] if c['vv'] else nan for c in cells]))        # todas as células, para auditoria
    valid = sum(1 for c in cells if c['vv'])
    out = dict(meta=dict(city=city, generated_at=datetime.now(timezone.utc).isoformat(), collection='sentinel-1-rtc', orbit=list(orb),
                         scenes=len(sc), step=STEP, window_m=200, rule=f'vv_salto > {rc.RADAR_CUT} dB', cells_total=len(cells), cells_with_series=valid,
                         validation='amostra 2 do ES, rótulos simulados por IA (não é verdade de campo): radar sozinho sens 47% / espec 79%',
                         limitations=['Fila de baixa confiança: o radar sozinho erra ~1 em cada 5 células sem obra.',
                                      'Células com alta/média no óptico ficam fora da fila.',
                                      'Corte fixado em amostra estratificada de 6 municípios do ES; não validado em campo.']),
               summary=dict(fila=len(queue), com_serie=valid, fracao_fila=round(len(queue) / max(1, valid), 4)),
               fila=queue)
    (OUT / f'{city}.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'  fila {len(queue)} de {valid} células com série ({100 * len(queue) / max(1, valid):.1f}%)', flush=True)


if __name__ == '__main__':
    tok = requests.get(s1.TOKEN, timeout=60).json()['token']
    for c in sys.argv[1:]:
        run(c, tok)
