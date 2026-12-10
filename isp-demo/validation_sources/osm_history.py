"""OSM com historico PUBLICO (sem conta): snapshot Geofabrik 2021-01-01 (sudeste-210101-free.shp.zip) x edificacoes OSM atuais
(Overture 2026-08, so as de fonte OpenStreetMap, ja em D:/isp-data/growth-cache/<cidade>/buildings.parquet).
Escore = (edificacoes OSM atuais) - (edificacoes do snapshot 2021) na janela de 200 m. Cuidado: mede tambem esforco de mapeamento.
"""
import csv
import datetime
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import common
import cache_signals as cs
import growth_core as core
from rio_hisrio_test import RAW, year_of

ZIP = Path('D:/isp-data/validation/osm/sudeste-210101-free.shp.zip')


def centroids_2021(bbox):
    import pyogrio, pyogrio.raw
    import shapely
    _, _, geom, _ = pyogrio.raw.read(f'zip://{ZIP}!gis_osm_buildings_a_free_1.shp', bbox=bbox, columns=[])
    c = shapely.centroid(shapely.from_wkb(geom))
    return shapely.get_x(c), shapely.get_y(c)


def centroids_now(city):
    import pyarrow.parquet as pq
    import shapely
    t = pq.read_table(Path('D:/isp-data/growth-cache') / city / 'buildings.parquet', columns=['geometry', 'sources']).to_pydict()
    flags = np.array([core.source_flags(s) for s in t['sources']], dtype=bool).reshape(-1, 3)
    geoms = shapely.from_wkb(t['geometry'])
    c = shapely.centroid(geoms)
    return shapely.get_x(c), shapely.get_y(c), flags[:, 2]


def count_in(xs, ys, lng, lat, half_m=100):
    kx = 111320 * np.cos(np.radians(lat))
    return int(((np.abs(xs - lng) * kx <= half_m) & (np.abs(ys - lat) * 110574 <= half_m)).sum())


def main():
    pts = common.load_points()
    out = []
    for city in ('vitoria', 'nova-iguacu'):
        sub = [p for p in pts if p['cidade'] == city]
        lats, lngs = [p['lat'] for p in sub], [p['lng'] for p in sub]
        bb = (min(lngs) - .01, min(lats) - .01, max(lngs) + .01, max(lats) + .01)
        x21, y21 = centroids_2021(bb)
        xn, yn, osm = centroids_now(city)
        for p in sub:
            n21 = count_in(x21, y21, p['lng'], p['lat'])
            nosm = count_in(xn[osm], yn[osm], p['lng'], p['lat'])
            nall = count_in(xn, yn, p['lng'], p['lat'])
            out.append({'cidade': city, 'ponto': p['ponto'], 'y': p['y'], 'osm2021': n21, 'osm_atual': nosm, 'todas_atual': nall,
                        'd_osm': nosm - n21, 'd_todas_vs_osm2021': nall - n21})
    with open(common.OUT / 'osm_history.csv', 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, list(out[0]), delimiter=';')
        w.writeheader(); w.writerows(out)
    y = [r['y'] for r in out]
    print(f'{len(out)} pontos, {sum(y)} com obra')
    for k in ('d_osm', 'd_todas_vs_osm2021', 'osm2021', 'osm_atual'):
        a, lo, hi, n = common.auc_ci(y, [r[k] for r in out])
        print(f'{k:20s} AUC {a:.2f} IC90 {lo:.2f}-{hi:.2f} n={n}')
    print('mediana osm2021 / osm_atual:', np.median([r['osm2021'] for r in out]), np.median([r['osm_atual'] for r in out]))


if __name__ == '__main__':
    main()
