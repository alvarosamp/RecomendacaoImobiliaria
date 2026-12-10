"""Etapa 1 · coleta e processamento do crescimento urbano por município (precisa de rede e das libs de requirements-radar.txt).

    python3 growth_collect.py --city nova-iguacu --years 2021-2026 --fetch-buildings --cnefe auto

Fluxo por município: limite oficial do IBGE -> blocos de 5 km sobre TODO o município (não mais uma janela
de 6,4 km no centro) -> compostos anuais Sentinel-2 (Earth Search, sentinel-2-c1-l2a, jun–set) ->
mudança persistente -> triangulação com pegadas (Overture: Google + Microsoft + OSM) e Censo 2022 ->
data/growth/<cidade>.json. A lógica pura está em growth_core.py (testada offline). Este arquivo faz E/S
e NÃO foi executado contra os serviços reais no ambiente em que foi escrito.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import growth_core as core

ROOT = Path(__file__).resolve().parent
# ISP_CACHE_DIR move os caches pesados (compostos, Overture, CNEFE) para outro disco, ex.: D:\isp-data
_CACHE_ROOT = Path(os.environ['ISP_CACHE_DIR']) if os.environ.get('ISP_CACHE_DIR') else None
GROWTH_CACHE = (_CACHE_ROOT / 'growth-cache') if _CACHE_ROOT else ROOT / 'data/growth-cache'
TERRITORY_CACHE = (_CACHE_ROOT / 'territory-cache') if _CACHE_ROOT else ROOT / 'data/territory-cache'
STAC = 'https://earth-search.aws.element84.com/v1'
COLLECTION = 'sentinel-2-c1-l2a'
IBGE_MESH = 'https://servicodados.ibge.gov.br/api/v3/malhas/municipios/{code}?formato=application/vnd.geo+json&qualidade=intermediaria'
CNEFE_URL = ('https://ftp.ibge.gov.br/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/Censo_Demografico_2022/'
             'Arquivos_CNEFE/GeoJSON/Municipio_20240910/qg_810_endereco_Munic{code}.json.zip')
BANDS = ('red', 'nir', 'swir16')
MAX_CLOUD = 60          # filtro por cena; a máscara real é o SCL por pixel
MAX_SCENES_PER_BLOCK_YEAR = 12


def load_config(path=ROOT / 'data/sintercom_cities.json'):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def city_center(city):
    """Centro da grade. Para as cidades já em territory.json, usa o mesmo centro (células compatíveis)."""
    if city.get('center'):
        return city['center']
    territory = json.loads((ROOT / 'data/territory.json').read_text(encoding='utf-8'))
    found = next((c for c in territory['cities'] if c['id'] == city['id']), None)
    if found:
        return found['center']
    centroid = ibge_boundary(city).centroid      # cidade nova sem centro configurado: grade ancorada no centróide do município
    return [round(centroid.y, 4), round(centroid.x, 4)]


# ---------------------------------------------------------------- limites e grade
def ibge_boundary(city, cache=GROWTH_CACHE):
    import requests
    from shapely.geometry import shape
    from shapely.ops import unary_union
    path = Path(cache) / 'boundaries' / f"{city['ibge']}.geojson"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        response = requests.get(IBGE_MESH.format(code=city['ibge']), timeout=90)
        response.raise_for_status()
        path.write_bytes(response.content)
    data = json.loads(path.read_text(encoding='utf-8'))
    geoms = [shape(f['geometry']) for f in data['features']]
    return unary_union(geoms)


# ---------------------------------------------------------------- Sentinel-2
# A coleção C1 não tem jun–set/2022 na Earth Search. O fallback para 'sentinel-2-l2a' foi DESLIGADO: os COGs de 2022 dessa
# coleção vêm em outra escala (DN ~30–90 contra ~1500–3500 na C1; NDVI mediano 2,2), o que estourava o filtro de linha de base
# estável e invalidava ~85% dos pixels. 2022 fica como ano ausente; o método tolera (base = 2021, 2023, 2024).
FALLBACK_COLLECTION = None
MAX_PAGES = 10


def _stac_pages(payload):
    """Segue os links `next` (o servidor devolve ~50 itens por página, mesmo com limit=200)."""
    import requests
    out, url, body_ = [], STAC + '/search', payload
    for _ in range(MAX_PAGES):
        response = requests.post(url, json=body_, timeout=90)
        response.raise_for_status()
        body = response.json()
        out += body['features']
        nxt = next((link for link in body.get('links', []) if link.get('rel') == 'next'), None)
        if not nxt or not body['features']:
            return out, False
        if nxt.get('body'):
            body_ = {**payload, **nxt['body']} if nxt.get('merge') else nxt['body']
        url = nxt.get('href', url)
    return out, True


def stac_search(bbox, year, max_cloud=MAX_CLOUD):
    """Cenas jun–set do ano. Usa a coleção C1; se o ano vier vazio, cai para a coleção antiga."""
    for collection in (c for c in (COLLECTION, FALLBACK_COLLECTION) if c):
        payload = {'collections': [collection], 'bbox': list(bbox), 'limit': 200,
                   'datetime': f'{year}-06-01T00:00:00Z/{year}-09-30T23:59:59Z',
                   'query': {'eo:cloud_cover': {'lt': max_cloud}},
                   'sortby': [{'field': 'properties.eo:cloud_cover', 'direction': 'asc'}]}
        features, truncated = _stac_pages(payload)
        if truncated:
            print(f'  aviso: busca de {year} truncada em {MAX_PAGES} páginas (ficam as de menor nuvem)', file=sys.stderr)
        if features:
            if collection != COLLECTION:
                print(f'  {year}: sem cenas em {COLLECTION}; usando {collection}', flush=True)
            return features
    return []


def read_block(scene, bands, epsg, bounds, res=core.RES):
    """Lê `bands` de uma cena já reamostradas para a grade do bloco (qualquer zona UTM de origem).

    WarpedVRT faz a reprojeção sob demanda: só os trechos do COG que cobrem o bloco são lidos, e cenas
    de zonas UTM diferentes (ES na 24S, RJ na 23S) caem na mesma grade — a coleta antiga só aceitava 23S.
    """
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.vrt import WarpedVRT
    xmin, ymin, xmax, ymax = bounds
    width, height = int(round((xmax - xmin) / res)), int(round((ymax - ymin) / res))
    transform = from_origin(xmin, ymax, res, res)
    out = {}
    for band in bands:
        asset = scene['assets'][band]
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.TIF',
                          GDAL_HTTP_TIMEOUT='45', GDAL_HTTP_MAX_RETRY='2'):
            with rasterio.open(asset['href']) as src:
                with WarpedVRT(src, crs=f'EPSG:{epsg}', transform=transform, width=width, height=height,
                               resampling=Resampling.nearest if band == 'scl' else Resampling.average,
                               src_nodata=0, nodata=0) as vrt:
                    raw = vrt.read(1)
        if band == 'scl':
            out[band] = raw
        else:
            spec = (asset.get('raster:bands') or [{}])[0]
            data = raw.astype('float32') * spec.get('scale', .0001) + spec.get('offset', 0)
            data[raw == 0] = np.nan
            out[band] = data
    return out


def block_composite(scenes, epsg, bounds, ll_bounds, year):
    """Composto do ano para um bloco: lê o SCL de todas as candidatas, escolhe as mais limpas, lê as bandas."""
    from shapely.geometry import box, shape
    area = box(*ll_bounds)
    cands = [s for s in scenes if shape(s['geometry']).intersects(area)]
    cands = sorted(cands, key=lambda s: s['properties'].get('eo:cloud_cover', 100))[:MAX_SCENES_PER_BLOCK_YEAR]
    if not cands:
        return None, []

    def usable(scene):
        try:
            scl = read_block(scene, ['scl'], epsg, bounds)['scl']
            return {'id': scene['id'], 'scene': scene, 'usable': float(np.isin(scl, core.SCL_OK).mean())}
        except Exception as error:   # cena corrompida ou fora da grade: ignora e segue
            print(f"  aviso: SCL de {scene['id']} falhou: {error}", file=sys.stderr)
            return {'id': scene['id'], 'scene': scene, 'usable': 0.0}

    with ThreadPoolExecutor(8) as pool:
        measured = list(pool.map(usable, cands))
    chosen = core.pick_scenes(measured)
    if not chosen:
        return None, []
    with ThreadPoolExecutor(4) as pool:
        data = list(pool.map(lambda c: read_block(c['scene'], ['scl', *BANDS], epsg, bounds), chosen))
    return core.year_composite(data), [c['id'] for c in chosen]


# ---------------------------------------------------------------- edificações (Google + Microsoft + OSM via Overture)
def fetch_overture(bbox, out):
    """Baixa as pegadas do Overture Maps (já mescla Google Open Buildings, Microsoft e OSM) para um bbox.
    Requer `pip install overturemaps`. Cada registro traz `sources` com o conjunto de origem."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    west, south, east, north = bbox
    exe = Path(sys.executable).parent / ('overturemaps.exe' if sys.platform == 'win32' else 'overturemaps')
    subprocess.run([str(exe) if exe.exists() else 'overturemaps', 'download', f'--bbox={west},{south},{east},{north}', '-f', 'geoparquet',
                    '--type=building', '-o', str(out)], check=True)
    return out


def buildings_table(parquet, grid, epsg):
    """Soma edificações por célula: total, área, e quantas vêm de cada fonte (para comparar Google x Microsoft)."""
    import pyarrow.parquet as pq
    import shapely
    from pyproj import Transformer
    table = pq.read_table(parquet, columns=['geometry', 'sources']).to_pydict()
    geoms = shapely.from_wkb(table['geometry'])
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True)
    cx, cy = shapely.get_x(shapely.centroid(geoms)), shapely.get_y(shapely.centroid(geoms))
    # área em UTM (m²): reprojeta os polígonos (vetorizado), não só o centroide
    area = shapely.area(shapely.transform(geoms, lambda xy: np.column_stack(to_utm.transform(xy[:, 0], xy[:, 1]))))
    flags = np.array([core.source_flags(s) for s in table['sources']], dtype=bool).reshape(-1, 3)
    ix, iy = grid.index(cy, cx)
    out = {}
    core.accumulate(out, ix, iy, n=np.ones(len(geoms)), area=area, google=flags[:, 0], microsoft=flags[:, 1], osm=flags[:, 2])
    return out


# ---------------------------------------------------------------- Censo 2022 (CNEFE) na mesma grade
def cnefe_table(zip_path, city, grid):
    """Endereços do CNEFE 2022 por célula + fator de cobertura (endereços únicos / endereços com coordenada original)."""
    with zipfile.ZipFile(zip_path) as z:
        features = json.loads(z.read(next(n for n in z.namelist() if n.endswith('.json'))))['features']
    unique = {}
    for f in features:
        p, coords = f['properties'], (f.get('geometry') or {}).get('coordinates')
        if not coords or len(coords) < 2:
            continue
        key, quality = str(p['COD_UNICO_ENDERECO']), int(p['NV_GEO_COORD'])
        if key not in unique or quality < unique[key][2]:
            unique[key] = (coords[1], coords[0], quality)
    pts = np.array([(lat, lng) for lat, lng, q in unique.values() if q == 1])
    out = {}
    if len(pts):
        ix, iy = grid.index(pts[:, 0], pts[:, 1])
        core.accumulate(out, ix, iy, total=np.ones(len(pts)))
    factor = (len(unique) / len(pts)) if len(pts) else 1.0
    return out, factor


# ---------------------------------------------------------------- orquestração
def collect_city(city, years, buildings=None, cnefe_zip=None, favelas=None, cache=GROWTH_CACHE,
                 out_dir=ROOT / 'data/growth'):
    from pyproj import Transformer
    from rasterio.warp import transform_bounds
    import shapely
    from shapely.ops import transform as shp_transform

    lat0, lng0 = city_center(city)
    grid = core.CellGrid(lat0, lng0)
    boundary = ibge_boundary(city, cache)
    epsg = core.utm_epsg(lng0, lat0)
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True)
    to_ll = Transformer.from_crs(epsg, 4326, always_xy=True)
    boundary_utm = shp_transform(to_utm.transform, boundary)
    blocks = core.blocks_covering(boundary_utm)
    print(f"{city['name']}: {len(blocks)} blocos de 5 km cobrem {boundary_utm.area / 1e6:.0f} km² (EPSG:{epsg})", flush=True)

    bld = buildings_table(buildings, grid, epsg) if buildings else {}
    census, factor = (cnefe_table(cnefe_zip, city, grid) if cnefe_zip else ({}, 1.0))
    fav_keys = favela_keys(favelas, grid) if favelas else []
    dense = core.dense_cell_keys(bld, fav_keys)

    scenes_by_year = {}
    for year in years:
        w, s, e, n = boundary.bounds
        scenes_by_year[year] = stac_search((w, s, e, n), year)
        print(f'  {year}: {len(scenes_by_year[year])} cenas candidatas', flush=True)

    sat = {}
    cache_dir = Path(cache) / city['id']
    for index, bounds in enumerate(blocks, 1):
        xmin, ymin, xmax, ymax = bounds
        ll_bounds = transform_bounds(epsg, 4326, *bounds)
        comps = {}
        for year in years:
            f = cache_dir / str(year) / f'{xmin}_{ymin}.npz'
            if f.exists():
                z = np.load(f)
                comps[year] = {k: z[k] for k in ('ndvi', 'ndbi', 'n')} if z['ok'] else None
                continue
            comp, ids = block_composite(scenes_by_year[year], epsg, bounds, ll_bounds, year)
            f.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(f, ok=comp is not None, scenes=np.array(ids),
                                **(comp or {'ndvi': np.zeros(0), 'ndbi': np.zeros(0), 'n': np.zeros(0)}))
            comps[year] = comp
        size = int(round((xmax - xmin) / core.RES))
        xs = xmin + (np.arange(size) + .5) * core.RES
        ys = ymax - (np.arange(size) + .5) * core.RES
        gx, gy = np.meshgrid(xs, ys)
        lng, lat = to_ll.transform(gx, gy)
        inside = shapely.contains_xy(boundary_utm, gx, gy)
        ix, iy = grid.index(lat, lng)
        is_dense = np.isin(core.cell_key(ix, iy), dense) if len(dense) else np.zeros_like(inside)
        d_ndbi, d_ndvi = core.pixel_thresholds(is_dense)
        result = core.persistent_change(comps, d_ndbi, d_ndvi)
        px = inside
        grid_counts = {}
        for ti, t in enumerate(core.CAL_NDBI):          # contagem de pixels por par de limiares, para calibrar depois
            for ui, u in enumerate(core.CAL_NDVI):
                grid_counts[f'c{ti}{ui}'] = (result['valid'] & (result['rise'] >= t) & (result['drop'] <= u))[px] if result else np.zeros(px.sum())
        core.accumulate(sat, ix[px], iy[px], px=np.ones(px.sum()),
                        valid=(result['valid'][px] if result else np.zeros(px.sum())),
                        changed=(result['changed'][px] if result else np.zeros(px.sum())), **grid_counts)
        print(f'  bloco {index}/{len(blocks)}', flush=True)

    save_stats(city, sat, bld, census, dense, out_dir)
    cells = build_cells(grid, sat, bld, census, factor, dense)
    out = {'meta': meta(city, years, epsg, len(blocks), boundary_utm.area, bool(buildings), bool(cnefe_zip), bool(favelas), factor),
           'summary': summarize(cells, bld), 'cells': cells}
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / f"{city['id']}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f"{city['name']}: {len(cells)} células com evidência -> data/growth/{city['id']}.json", flush=True)
    return out


def save_stats(city, sat, bld, census, dense, out_dir):
    """Estatística por célula (TODAS, não só as com nível) para calibrar limiares sem reprocessar o satélite.
    counts[i, a, b] = pixels válidos com NDBI >= CAL_NDBI[a] e NDVI <= CAL_NDVI[b], persistentes nos anos recentes."""
    keys = sorted(sat)
    n_a, n_b = len(core.CAL_NDBI), len(core.CAL_NDVI)
    dense_set = set(dense.tolist())
    counts = np.array([[[sat[k].get(f'c{a}{b}', 0) for b in range(n_b)] for a in range(n_a)] for k in keys], dtype=np.int32).reshape(len(keys), n_a, n_b)
    xy = np.array([core.cell_unkey(k) for k in keys], dtype=np.int64).reshape(-1, 2)
    out = Path(out_dir).parent / 'growth-stats'
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / f"{city['id']}.npz", ix=xy[:, 0], iy=xy[:, 1],
                        px=np.array([sat[k].get('px', 0) for k in keys], dtype=np.int32),
                        valid=np.array([sat[k].get('valid', 0) for k in keys], dtype=np.int32), counts=counts,
                        dense=np.array([k in dense_set for k in keys]),
                        bldg=np.array([bld.get(k, {}).get('n', 0) for k in keys], dtype=np.int32),
                        census=np.array([(census.get(k, {}).get('total') or 0) if census else 0 for k in keys], dtype=np.int32),
                        cal_ndbi=np.array(core.CAL_NDBI), cal_ndvi=np.array(core.CAL_NDVI))


def favela_keys(path, grid):
    """Chaves das células cujo centro cai em Favelas e Comunidades Urbanas do IBGE (GeoJSON em lon/lat)."""
    import shapely
    from shapely.geometry import shape
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    keys = []
    # as células relevantes são as que tocam algum polígono: amostra a grade dentro do bbox de cada um
    for geom in (shape(f['geometry']) for f in data['features']):
        w, s, e, n = geom.bounds
        ix0, iy0 = grid.index(s, w)
        ix1, iy1 = grid.index(n, e)
        for ix in range(int(ix0), int(ix1) + 1):
            for iy in range(int(iy0), int(iy1) + 1):
                lat, lng = grid.center(ix, iy)
                if shapely.contains_xy(geom, lng, lat):
                    keys.append(int(core.cell_key(ix, iy)))
    return keys


def build_cells(grid, sat, bld, census, factor, dense):
    dense_set = set(dense.tolist())
    cells = []
    for key in sorted(set(sat) | set(bld)):
        s, b = sat.get(key, {}), bld.get(key, {})
        c = census.get(key, {}).get('total') if census else None
        tier, evidence = core.triangulate(s.get('changed', 0), s.get('valid', 0), s.get('px', 0), b.get('n', 0), c, factor)
        if not tier:
            continue
        ix, iy = core.cell_unkey(key)
        lat, lng = grid.center(ix, iy)
        cells.append({'ix': ix, 'iy': iy, 'lat': round(lat, 6), 'lng': round(lng, 6), 'confianca': tier,
                      'changed_ha': round(s.get('changed', 0) * core.RES ** 2 / 10000, 2),
                      'valid_pct': round(100 * s.get('valid', 0) / s['px'], 1) if s.get('px') else None,
                      'edificacoes': int(b.get('n', 0)), 'area_edificada_m2': round(b.get('area', 0)),
                      'google': int(b.get('google', 0)), 'microsoft': int(b.get('microsoft', 0)), 'osm': int(b.get('osm', 0)),
                      'censo_2022': (None if c is None else int(c)), 'estrato': 'denso' if key in dense_set else 'esparso',
                      'evidencias': evidence})
    order = {'alta': 0, 'media': 1, 'baixa': 2}
    cells.sort(key=lambda r: (order[r['confianca']], -r['changed_ha']))
    return cells


def summarize(cells, bld):
    built_ha = sum(r.get('area', 0) for r in bld.values()) / 10000
    credible = [c for c in cells if c['confianca'] in ('alta', 'media')]
    changed = sum(c['changed_ha'] for c in credible)
    return {'celulas_por_confianca': {t: sum(1 for c in cells if c['confianca'] == t) for t in ('alta', 'media', 'baixa')},
            'changed_ha_alta_media': round(changed, 1), 'area_edificada_ha': round(built_ha, 1),
            'indice_crescimento': round(changed / built_ha, 5) if built_ha else None}


def meta(city, years, epsg, n_blocks, area_m2, has_bld, has_census, has_fav, factor):
    return {'city': city['id'], 'name': city['name'], 'ibge': city['ibge'], 'generated_at': datetime.now(timezone.utc).isoformat(),
            'satellite': {'collection': COLLECTION, 'catalog': STAC, 'season': 'jun–set', 'years': years, 'res_m': core.RES,
                          'blocks': n_blocks, 'municipal_area_km2': round(area_m2 / 1e6, 1), 'utm_epsg': epsg,
                          'thresholds': core.STRATA, 'min_valid_cell': core.MIN_VALID, 'min_changed_px': core.MIN_CHANGED_PX,
                          'calibrated': False},
            'buildings': {'source': 'Overture Maps (Google Open Buildings + Microsoft + OSM)' if has_bld else None},
            'census': {'source': 'IBGE CNEFE 2022' if has_census else None, 'coverage_factor': round(factor, 3)},
            'favelas': 'IBGE Favelas e Comunidades Urbanas 2022' if has_fav else None,
            'limitations': ['Limiares por estrato não calibrados: validar em campo antes de usar como verdade.',
                            'Pegadas de edificações têm safra própria (≈2023 para o Google); não são uma série temporal.',
                            'Edificação não é domicílio: um prédio pode ter muitos endereços; o Censo só entra como evidência positiva.',
                            'Células sem 80% de pixels úteis ou com linha de base instável (lavoura/solo sazonal) ficam sem conclusão.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', required=True, help='id em data/sintercom_cities.json')
    parser.add_argument('--years', default='2021-2026')
    parser.add_argument('--buildings', type=Path, help='parquet do Overture já baixado')
    parser.add_argument('--fetch-buildings', action='store_true')
    parser.add_argument('--cnefe', help="zip do CNEFE do município, ou 'auto' para baixar do IBGE")
    parser.add_argument('--favelas', type=Path, help='GeoJSON de Favelas e Comunidades Urbanas (IBGE) recortado para o município')
    args = parser.parse_args()
    cities = {c['id']: c for c in load_config()['cities']}
    city = cities[args.city]
    a, b = (int(x) for x in args.years.split('-'))
    years = list(range(a, b + 1))
    buildings = args.buildings
    if args.fetch_buildings and not buildings:
        buildings = fetch_overture(ibge_boundary(city).bounds, GROWTH_CACHE / city['id'] / 'buildings.parquet')
    cnefe = args.cnefe
    if cnefe == 'auto':
        import requests
        cnefe = TERRITORY_CACHE / f"qg_810_endereco_Munic{city['ibge']}.json.zip"
        if not cnefe.exists():
            cnefe.parent.mkdir(parents=True, exist_ok=True)
            response = requests.get(CNEFE_URL.format(code=city['ibge']), timeout=600)
            response.raise_for_status()
            cnefe.write_bytes(response.content)
    collect_city(city, years, buildings, cnefe, args.favelas)


if __name__ == '__main__':
    main()
