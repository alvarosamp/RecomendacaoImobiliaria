"""Etapa 1 · núcleo puro do radar Sentinel-1 como fila "revisar depois" (sem rede, sem E/S).

Sinal independente do óptico: aumento do retroespalhamento VV ao longo da série (obra/estrutura nova reflete mais).
Regra FIXADA antes da confirmação (docs/etapa1-satelite.md): radar forte = vv_salto > RADAR_CUT dB, onde vv_salto é a
maior diferença de médias antes/depois de um ponto de quebra da série (já descontada a mediana de cada cena).
Na amostra 2 do ES (rótulos simulados por IA): radar sozinho sens 47% / espec 79%; pipeline OU radar 86% / 67%.
Por isso NÃO é alerta de mesma confiança: entra numa fila separada, para células que o óptico não sinalizou.
"""
import numpy as np

RADAR_CUT = 0.85          # dB, fixado na amostra 1 (percentil 85 dos negativos) e confirmado na amostra 2 sem ajuste
MIN_SCENES = 14           # mínimo de cenas válidas por célula
MIN_EDGE = 4              # cenas mínimas de cada lado do ponto de quebra


def series_features(t, v):
    """t: dias; v: dB já normalizado por cena. Devolve dict(salto, delta, incl, ruido) ou None."""
    t, v = np.asarray(t, float), np.asarray(v, float)
    ok = np.isfinite(v)
    t, v = t[ok], v[ok]
    if len(v) < MIN_SCENES:
        return None
    best = (0.0, 0)
    for k in range(MIN_EDGE, len(v) - 3):   # idêntico ao es_s1_series.py (regra validada)
        d = v[k:].mean() - v[:k].mean()
        if abs(d) > abs(best[0]):
            best = (d, k)
    n = max(4, len(v) // 4)
    return dict(salto=float(best[0]), delta=float(np.median(v[-n:]) - np.median(v[:n])),
                incl=float(np.polyfit(t, v, 1)[0] * 365), ruido=float(np.std(np.diff(v))))


def normalize_scenes(M):
    """M: cenas x células (dB). Subtrai a mediana de cada cena sobre as células (offset de sensor/umidade)."""
    M = np.asarray(M, float)
    with np.errstate(all='ignore'):
        return M - np.nanmedian(M, axis=1, keepdims=True)


def is_strong(f, cut=RADAR_CUT):
    return f is not None and f['salto'] > cut


def review_queue(cells, cut=RADAR_CUT):
    """cells: lista de dict(ix, iy, lat, lng, vv=dict|None, optico=str|None). Fila = radar forte E sem alerta óptico alta/media."""
    out = []
    for c in cells:
        if c.get('optico') in ('alta', 'media'):
            continue
        if is_strong(c.get('vv'), cut):
            out.append(dict(ix=c['ix'], iy=c['iy'], lat=c['lat'], lng=c['lng'], vv_salto_db=round(c['vv']['salto'], 2),
                            vv_delta_db=round(c['vv']['delta'], 2), optico=c.get('optico')))
    out.sort(key=lambda r: -r['vv_salto_db'])
    return out
