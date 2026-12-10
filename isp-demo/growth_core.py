"""Etapa 1 · núcleo puro do crescimento urbano por satélite (sem rede, sem E/S).

Tudo aqui é testável offline com dados sintéticos (test_growth.py). A coleta
(STAC, IBGE, Overture) fica em growth_collect.py.

Decisões de método (ver docs/etapa1-satelite.md):
- grade = a mesma de territory.json (200 m, projeção local equiretangular), para
  juntar satélite, edificações e Censo sem reamostrar;
- compostos ANUAIS (mediana entre cenas limpas) em vez de duas cenas soltas;
- mudança só vale se persistir nos dois anos mais recentes e a linha de base for estável;
- limiares por estrato de densidade de edificações (periferia densa tem pouca
  vegetação para "perder"); os valores padrão NÃO estão calibrados;
- confiança por triangulação: satélite + pegadas de edificações + Censo 2022.
"""
import math
import warnings

import numpy as np

R_EARTH = 6371000.0
RES = 20                      # m por pixel de análise
CELL_M = 200                  # célula = a de territory.json
CELL_PX = CELL_M // RES
BLOCK_M = 5000                # bloco de leitura (250 x 250 px)
MIN_VALID = .8                # fração mínima de pixels úteis na célula
MIN_CHANGED_PX = 12           # 12 px de 20 m = 0,48 ha
MAX_BASE_RANGE = .10          # variação interanual máxima do NDBI na linha de base
MIN_BASE_YEARS = 2
RECENT_YEARS = 2
CAL_NDBI = (.02, .04, .06, .08, .10, .12)       # grade de limiares guardada por célula, para calibrar sem reprocessar
CAL_NDVI = (-.02, -.04, -.06, -.08, -.10, -.12)
SCL_OK = (4, 5)               # vegetação e superfície não vegetada (SCL do Sentinel-2)
CELL_HA = CELL_M * CELL_M / 10000
DENSE_BLDG_HA = 20.0          # edificações/ha a partir das quais a célula é "densa" (heurística)
STRATA = {                    # NÃO CALIBRADO: calibrar com o roteiro de validação
    'esparso': {'d_ndbi': .10, 'd_ndvi': -.12},
    'denso': {'d_ndbi': .06, 'd_ndvi': -.06},
}
KEY_OFF, KEY_MUL = 1_000_000, 2_000_001


def utm_epsg(lng, lat):
    """EPSG da zona UTM do ponto (ES fica na 24S, RJ na 23S, PB na 25S)."""
    zone = int((lng + 180) // 6) + 1
    return (32700 if lat < 0 else 32600) + zone


class CellGrid:
    """Grade de células de 200 m idêntica à de collect_territory.py."""

    def __init__(self, lat0, lng0, size=CELL_M):
        self.lat0, self.lng0, self.size = lat0, lng0, size
        self._kx = R_EARTH * math.cos(math.radians(lat0))

    def xy(self, lat, lng):
        lat, lng = np.asarray(lat, float), np.asarray(lng, float)
        return np.radians(lng - self.lng0) * self._kx, np.radians(lat - self.lat0) * R_EARTH

    def index(self, lat, lng):
        x, y = self.xy(lat, lng)
        return np.floor(x / self.size).astype(np.int64), np.floor(y / self.size).astype(np.int64)

    def center(self, ix, iy):
        x, y = (ix + .5) * self.size, (iy + .5) * self.size
        return (self.lat0 + math.degrees(y / R_EARTH),
                self.lng0 + math.degrees(x / self._kx))


def cell_key(ix, iy):
    return (np.asarray(ix, np.int64) + KEY_OFF) * KEY_MUL + (np.asarray(iy, np.int64) + KEY_OFF)


def cell_unkey(key):
    key = int(key)
    return key // KEY_MUL - KEY_OFF, key % KEY_MUL - KEY_OFF


def accumulate(table, ix, iy, **values):
    """Soma `values` (arrays) por célula em table[key][nome]."""
    key = cell_key(ix, iy).ravel()
    if key.size == 0:
        return table
    uniq, inv = np.unique(key, return_inverse=True)
    inv = inv.reshape(-1)
    for name, v in values.items():
        sums = np.bincount(inv, weights=np.asarray(v, float).ravel(), minlength=len(uniq))
        for k, s in zip(uniq.tolist(), sums.tolist()):
            row = table.setdefault(k, {})
            row[name] = row.get(name, 0.0) + s
    return table


def blocks_covering(geom, block_m=BLOCK_M):
    """Blocos quadrados (xmin, ymin, xmax, ymax) alinhados a múltiplos de block_m que tocam `geom`
    (em coordenadas métricas). Substitui a janela fixa de 6,4 km em torno do centro da cidade."""
    from shapely.geometry import box
    from shapely.prepared import prep
    xmin, ymin, xmax, ymax = geom.bounds
    x0, y0 = math.floor(xmin / block_m) * block_m, math.floor(ymin / block_m) * block_m
    prepared, out = prep(geom), []
    for x in range(x0, int(math.ceil(xmax / block_m)) * block_m, block_m):
        for y in range(y0, int(math.ceil(ymax / block_m)) * block_m, block_m):
            if prepared.intersects(box(x, y, x + block_m, y + block_m)):
                out.append((x, y, x + block_m, y + block_m))
    return out


def indices(scene):
    """NDVI e NDBI com NaN onde o pixel não é útil (SCL fora de 4/5, refletância baixa demais)."""
    red, nir, swir = (np.asarray(scene[k], 'float32') for k in ('red', 'nir', 'swir16'))
    with np.errstate(invalid='ignore', divide='ignore'):
        ndvi = np.where(nir + red > .02, (nir - red) / (nir + red), np.nan)
        ndbi = np.where(swir + nir > .02, (swir - nir) / (swir + nir), np.nan)
    ok = np.isin(scene['scl'], SCL_OK) & np.isfinite(ndvi) & np.isfinite(ndbi)
    return np.where(ok, ndvi, np.nan).astype('float32'), np.where(ok, ndbi, np.nan).astype('float32')


def year_composite(scenes):
    """Composto anual: mediana pixel a pixel entre as cenas úteis (robusta a nuvem e sombra residuais)."""
    if not scenes:
        return None
    pairs = [indices(s) for s in scenes]
    ndvi, ndbi = np.stack([p[0] for p in pairs]), np.stack([p[1] for p in pairs])
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        return {'ndvi': np.nanmedian(ndvi, 0), 'ndbi': np.nanmedian(ndbi, 0), 'n': np.isfinite(ndvi).sum(0)}


def pick_scenes(candidates, k=6, min_usable=.25):
    """candidates: [{'id', 'usable'}] com fração útil já medida pelo SCL do bloco."""
    good = [c for c in candidates if c['usable'] >= min_usable]
    return sorted(good, key=lambda c: -c['usable'])[:k]


def persistent_change(composites, d_ndbi, d_ndvi, recent=RECENT_YEARS, min_base=MIN_BASE_YEARS,
                      max_range=MAX_BASE_RANGE):
    """Mudança persistente contra a MÉDIA dos compostos anuais da linha de base.

    composites: {ano: composto | None}. d_ndbi/d_ndvi: escalares ou arrays (limiar por pixel).
    Um pixel conta como mudança se, em TODOS os anos recentes, o NDBI subiu >= d_ndbi e o NDVI
    caiu <= d_ndvi. Pixels com linha de base instável (amplitude interanual do NDBI > max_range,
    típico de lavoura/solo sazonal) ou sem observação suficiente ficam INVÁLIDOS, não "sem mudança".
    """
    years = sorted(y for y, c in composites.items() if c is not None)
    if len(years) < recent + min_base:
        return None
    base, rec = years[:-recent], years[-recent:]
    b_ndbi = np.stack([composites[y]['ndbi'] for y in base])
    b_ndvi = np.stack([composites[y]['ndvi'] for y in base])
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        base_ndbi, base_ndvi = np.nanmean(b_ndbi, 0), np.nanmean(b_ndvi, 0)
        span = np.nanmax(b_ndbi, 0) - np.nanmin(b_ndbi, 0)
    valid = (np.isfinite(b_ndbi).sum(0) >= min_base) & (span <= max_range)
    flag = valid.copy()
    rise, drop = np.full(base_ndbi.shape, np.inf), np.full(base_ndbi.shape, -np.inf)   # piso da alta de NDBI e teto da queda de NDVI nos anos recentes
    for y in rec:
        c = composites[y]
        ok = np.isfinite(c['ndbi']) & np.isfinite(c['ndvi'])
        valid &= ok
        dn, dv = c['ndbi'] - base_ndbi, c['ndvi'] - base_ndvi
        flag &= ok & (dn >= d_ndbi) & (dv <= d_ndvi)
        rise, drop = np.fmin(rise, np.where(ok, dn, -np.inf)), np.fmax(drop, np.where(ok, dv, np.inf))
    valid = valid & np.isfinite(rise) & np.isfinite(drop)
    return {'changed': flag & valid, 'valid': valid, 'base_years': base, 'recent_years': rec,
            'rise': rise, 'drop': drop}      # persistente: NDBI subiu >= rise e NDVI caiu <= drop em TODOS os anos recentes


def pixel_thresholds(dense):
    """Limiares por pixel a partir de um array booleano 'célula densa'."""
    dense = np.asarray(dense, bool)
    return (np.where(dense, STRATA['denso']['d_ndbi'], STRATA['esparso']['d_ndbi']),
            np.where(dense, STRATA['denso']['d_ndvi'], STRATA['esparso']['d_ndvi']))


def dense_cell_keys(buildings, favela_keys=()):
    """Chaves das células densas: edificações/ha >= DENSE_BLDG_HA ou dentro de favela/comunidade urbana (IBGE)."""
    keys = {k for k, row in buildings.items() if row.get('n', 0) / CELL_HA >= DENSE_BLDG_HA}
    return np.array(sorted(keys | set(int(k) for k in favela_keys)), dtype=np.int64)


def source_flags(sources):
    """(google, microsoft, osm) a partir da lista `sources` de um registro de edificação do Overture."""
    names = ' '.join(str((s or {}).get('dataset', '')).lower() for s in (sources or []))
    return 'google' in names, 'microsoft' in names, ('openstreetmap' in names or 'osm' in names)


def triangulate(changed_px, valid_px, px_total, bldg, cnefe, factor=1.0):
    """Confiança por triangulação. Devolve (nivel|None, [evidências em texto]).

    Satélite sozinho = baixa. Satélite + pegadas atuais = média. Se, além disso, as edificações
    superam os endereços do Censo 2022 = alta. TODO nível exige mudança de satélite: edificações acima do Censo
    sem mudança espectral não geram nível (no campo, 39% de acerto: prédio, favela ou endereço com várias unidades
    também têm mais edificações que endereços). O Censo só entra como evidência POSITIVA: um prédio
    pode ter muitos endereços, então 'menos edificações que endereços' não prova nada.
    `factor` corrige o Censo pelos endereços sem coordenada original, descartados na agregação.
    """
    ev = []
    sat = px_total > 0 and valid_px / px_total >= MIN_VALID and changed_px >= MIN_CHANGED_PX
    if sat:
        ev.append(f'Satélite: {changed_px:.0f} pixels de 20 m com mudança persistente (≈{changed_px * RES * RES / 10000:.2f} ha)')
    has_bldg = bldg >= 3
    if has_bldg:
        ev.append(f'{bldg:.0f} edificações nas pegadas abertas atuais')
    census = False
    if cnefe is not None and has_bldg:
        expected = cnefe * factor
        if bldg - expected >= max(3, .2 * expected):
            census = True
            ev.append(f'Edificações ({bldg:.0f}) acima dos ~{expected:.0f} endereços do Censo 2022')
    if sat and census:
        return 'alta', ev
    if sat and has_bldg:
        return 'media', ev
    if sat:
        return 'baixa', ev
    return None, ev
