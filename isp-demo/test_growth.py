"""Testes offline da Etapa 1 (satélite + edificações + Censo + validação). Sem rede.
Pulam sozinhos se numpy/shapely não estiverem instalados (o CI padrão não os instala)."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    import numpy as np
    import shapely  # noqa: F401
except ImportError:
    raise unittest.SkipTest('numpy/shapely ausentes: instale requirements-radar.txt para rodar test_growth')

import growth_core as core
import validate_growth as vg

ROOT = Path(__file__).resolve().parent
YEARS = [2021, 2022, 2023, 2024, 2025]


def comp(ndbi, ndvi):
    return {'ndbi': np.array(ndbi, 'float32'), 'ndvi': np.array(ndvi, 'float32'), 'n': np.ones(np.shape(ndbi))}


def series(shape, base=(0.0, 0.5), step=None):
    """Compostos 2021-2025 constantes na linha de base; `step` = {(slice,slice): (ano_inicial, d_ndbi, d_ndvi)}."""
    out = {}
    for y in YEARS:
        ndbi, ndvi = np.full(shape, base[0], 'float32'), np.full(shape, base[1], 'float32')
        for sl, (start, dn, dv) in (step or {}).items():
            if y >= start:
                ndbi[sl] += dn
                ndvi[sl] += dv
        out[y] = comp(ndbi, ndvi)
    return out


class GridTests(unittest.TestCase):
    def test_grid_matches_territory_json(self):
        territory = json.loads((ROOT / 'data/territory.json').read_text())
        city = territory['cities'][0]
        grid = core.CellGrid(*city['center'])
        for cell in city['cells'][:200:7]:
            _, ix, iy = cell['id'].rsplit(':', 2)
            got = grid.index(cell['lat'], cell['lng'])
            self.assertEqual((int(got[0]), int(got[1])), (int(ix), int(iy)), cell['id'])
            lat, lng = grid.center(int(ix), int(iy))
            self.assertAlmostEqual(lat, cell['lat'], places=5)
            self.assertAlmostEqual(lng, cell['lng'], places=5)

    def test_utm_zone_per_region(self):
        self.assertEqual(core.utm_epsg(-40.3, -20.3), 32724)    # Vitória (ES)
        self.assertEqual(core.utm_epsg(-43.2, -22.9), 32723)    # Rio de Janeiro
        self.assertEqual(core.utm_epsg(-34.86, -7.1), 32725)    # João Pessoa (PB)

    def test_cell_key_roundtrip_and_accumulate(self):
        for ix, iy in [(0, 0), (-66, -26), (1234, -999)]:
            self.assertEqual(core.cell_unkey(int(core.cell_key(ix, iy))), (ix, iy))
        table = {}
        core.accumulate(table, np.array([0, 0, 1]), np.array([0, 0, 5]), n=np.ones(3), area=np.array([10., 20., 5.]))
        core.accumulate(table, np.array([0]), np.array([0]), n=np.ones(1))
        self.assertEqual(table[int(core.cell_key(0, 0))], {'n': 3.0, 'area': 30.0})
        self.assertEqual(table[int(core.cell_key(1, 5))]['n'], 1.0)


class CoverageTests(unittest.TestCase):
    def test_blocks_cover_the_whole_polygon_not_only_a_window(self):
        from shapely.geometry import box, Polygon
        blocks = core.blocks_covering(box(1000, 1000, 13000, 8000))
        self.assertEqual(len(blocks), 6)                       # 3 x 2 blocos de 5 km
        self.assertTrue(all(b[0] % 5000 == 0 and b[1] % 5000 == 0 for b in blocks))
        l_shape = Polygon([(0, 0), (10000, 0), (10000, 4000), (4000, 4000), (4000, 10000), (0, 10000)])
        self.assertEqual(len(core.blocks_covering(l_shape)), 3)   # o bloco vazio do canto fica de fora
        # a janela antiga (6,4 km) cobriria 1 bloco: aqui um município de 12 x 7 km vira 6
        self.assertGreater(len(blocks), 1)


class SpectralTests(unittest.TestCase):
    def test_composite_ignores_clouds_and_counts_observations(self):
        shape = (4, 4)
        def scene(scl, red=.1, nir=.3, swir=.2):
            return {'red': np.full(shape, red), 'nir': np.full(shape, nir), 'swir16': np.full(shape, swir), 'scl': np.full(shape, scl)}
        c = core.year_composite([scene(4), scene(5), scene(9, red=.9, nir=.9, swir=.9)])  # 9 = nuvem
        self.assertTrue(np.all(c['n'] == 2))
        self.assertAlmostEqual(float(c['ndvi'][0, 0]), 0.5, places=3)
        self.assertIsNone(core.year_composite([]))

    def test_persistent_change_requires_two_recent_years_and_stable_base(self):
        shape = (20, 20)
        A, B, C, D = (slice(0, 5), slice(0, 5)), (slice(5, 10), slice(0, 5)), (slice(10, 15), slice(0, 5)), (slice(15, 20), slice(0, 5))
        comps = series(shape, step={A: (2024, .2, -.2), B: (2025, .2, -.2)})
        for y in YEARS[:4]:                                   # C: linha de base instável (lavoura/sazonal)
            comps[y]['ndbi'][C] += .12 * (-1) ** y
        comps[2025]['ndbi'][D] = np.nan                       # D: sem observação no último ano
        r = core.persistent_change(comps, .10, -.12)
        self.assertTrue(r['changed'][A].all(), 'mudança que persiste em 2024 e 2025 deve ser detectada')
        self.assertFalse(r['changed'][B].any(), 'mudança só no último ano não basta')
        self.assertFalse(r['valid'][C].any(), 'linha de base instável vira inválido, não "sem mudança"')
        self.assertFalse(r['valid'][D].any())
        self.assertEqual(r['recent_years'], [2024, 2025])

    def test_dense_strata_use_relaxed_thresholds(self):
        shape = (10, 10)
        comps = series(shape, step={(slice(None), slice(None)): (2024, .07, -.07)})
        dense = np.zeros(shape, bool)
        dense[:, 5:] = True
        r = core.persistent_change(comps, *core.pixel_thresholds(dense))
        self.assertFalse(r['changed'][:, :5].any())           # esparso: .07 < .10
        self.assertTrue(r['changed'][:, 5:].all())            # denso: .07 >= .06

    def test_too_few_years_returns_none(self):
        self.assertIsNone(core.persistent_change({2024: comp([[0]], [[.5]]), 2025: comp([[0]], [[.5]])}, .1, -.1))

    def test_pick_scenes_prefers_cleanest_and_drops_unusable(self):
        picked = core.pick_scenes([{'id': 'a', 'usable': .9}, {'id': 'b', 'usable': .1}, {'id': 'c', 'usable': .5}], k=2)
        self.assertEqual([p['id'] for p in picked], ['a', 'c'])


class EvidenceTests(unittest.TestCase):
    def test_source_flags(self):
        self.assertEqual(core.source_flags([{'dataset': 'Google Open Buildings'}, {'dataset': 'Microsoft ML Buildings'}]), (True, True, False))
        self.assertEqual(core.source_flags([{'dataset': 'OpenStreetMap'}]), (False, False, True))
        self.assertEqual(core.source_flags(None), (False, False, False))

    def test_triangulation_tiers(self):
        self.assertEqual(core.triangulate(30, 100, 100, 40, 10)[0], 'alta')         # satélite + edificações > Censo
        self.assertEqual(core.triangulate(30, 100, 100, 40, 60)[0], 'media')        # satélite + edificações
        self.assertEqual(core.triangulate(30, 100, 100, 0, 0)[0], 'baixa')          # só satélite
        self.assertIsNone(core.triangulate(5, 100, 100, 40, 60)[0])                 # pouca mudança
        self.assertIsNone(core.triangulate(30, 50, 100, 5, 10)[0])                  # só 50% de pixels úteis: sem conclusão por satélite
        self.assertIsNone(core.triangulate(30, 50, 100, 40, 10)[0])                 # ...e edificações > Censo sozinhas não geram nível
        self.assertIsNone(core.triangulate(0, 100, 100, 30, 5)[0])                  # só edificações acima do Censo: sem satélite, sem nível
        # fator de cobertura: com 20% dos endereços do Censo sem coordenada original, 12 edificações não superam 12*1.25
        self.assertIsNone(core.triangulate(0, 100, 100, 12, 12, factor=1.25)[0])
        self.assertEqual(core.triangulate(30, 100, 100, 40, None)[0], 'media')      # sem Censo: não finge evidência
        self.assertTrue(core.triangulate(30, 100, 100, 40, 10)[1])

    def test_dense_cell_keys_from_buildings_and_favelas(self):
        table = {int(core.cell_key(0, 0)): {'n': 90}, int(core.cell_key(1, 0)): {'n': 10}}
        keys = core.dense_cell_keys(table, favela_keys=[int(core.cell_key(5, 5))])
        self.assertEqual(sorted(keys.tolist()), sorted([int(core.cell_key(0, 0)), int(core.cell_key(5, 5))]))


class CollectorOfflineTests(unittest.TestCase):
    def test_read_block_reprojects_across_utm_zones(self):
        try:
            import rasterio
            from rasterio.transform import from_origin
            from pyproj import Transformer
        except ImportError:
            self.skipTest('rasterio ausente')
        import growth_collect as gc
        lon, lat = -41.95, -21.0                               # zona 24S; o bloco será lido na grade da 23S
        t24 = Transformer.from_crs(4326, 32724, always_xy=True)
        x0, y0 = t24.transform(lon, lat)
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for band, value in (('red', 3000), ('scl', 4)):
                p = Path(tmp) / f'{band}.tif'
                with rasterio.open(p, 'w', driver='GTiff', height=300, width=300, count=1, dtype='uint16',
                                   crs='EPSG:32724', transform=from_origin(x0 - 1500, y0 + 1500, 10, 10), nodata=0) as dst:
                    dst.write(np.full((1, 300, 300), value, 'uint16'))
                paths[band] = p
            scene = {'assets': {'red': {'href': str(paths['red']), 'raster:bands': [{'scale': .0001, 'offset': -.1}]},
                                'scl': {'href': str(paths['scl'])}}}
            cx, cy = Transformer.from_crs(4326, 32723, always_xy=True).transform(lon, lat)
            bounds = (round(cx / 20) * 20 - 500, round(cy / 20) * 20 - 500, round(cx / 20) * 20 + 500, round(cy / 20) * 20 + 500)
            out = gc.read_block(scene, ['red', 'scl'], 32723, bounds)
        self.assertEqual(out['red'].shape, (50, 50))
        inner = out['red'][5:-5, 5:-5]
        self.assertGreater(np.isfinite(inner).mean(), .95)
        self.assertAlmostEqual(float(np.nanmean(inner)), 0.2, places=3)     # 3000*0.0001 - 0.1
        self.assertTrue(np.isin(out['scl'][5:-5, 5:-5], [4]).mean() > .95)

    def test_cnefe_table_and_coverage_factor(self):
        import growth_collect as gc
        grid = core.CellGrid(-20.3, -40.3)
        feats = []
        for i, (dlat, dlng, q) in enumerate([(0.0005, 0.0005, 1), (0.0005, 0.0006, 1), (0.0005, 0.0005, 1), (0.01, 0.01, 2)]):
            feats.append({'properties': {'COD_UNICO_ENDERECO': i, 'NV_GEO_COORD': q},
                          'geometry': {'coordinates': [-40.3 + dlng, -20.3 + dlat]}})
        feats.append({'properties': {'COD_UNICO_ENDERECO': 0, 'NV_GEO_COORD': 1}, 'geometry': {'coordinates': [-40.2995, -20.2995]}})  # duplicado
        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / 'c.zip'
            with zipfile.ZipFile(zp, 'w') as z:
                z.writestr('x.json', json.dumps({'features': feats}))
            table, factor = gc.cnefe_table(zp, {}, grid)
        self.assertEqual(sum(r['total'] for r in table.values()), 3)          # 4 únicos, 1 sem coordenada original
        self.assertAlmostEqual(factor, 4 / 3)

    def test_buildings_table_counts_sources_and_area(self):
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            self.skipTest('pyarrow ausente')
        import shapely
        from shapely.geometry import box
        import growth_collect as gc
        grid = core.CellGrid(-20.3, -40.3)
        a = box(-40.2998, -20.2998, -40.2997, -20.2997)       # ~10 x 10 m
        b = box(-40.2996, -20.2996, -40.2995, -20.2995)
        sources = [[{'dataset': 'Google Open Buildings'}], [{'dataset': 'Microsoft ML Buildings'}]]
        t = pa.table({'geometry': [shapely.to_wkb(a), shapely.to_wkb(b)], 'sources': sources})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'b.parquet'
            pq.write_table(t, p)
            table = gc.buildings_table(p, grid, 32724)
        row = next(iter(table.values()))
        self.assertEqual((row['n'], row['google'], row['microsoft'], row['osm']), (2, 1, 1, 0))
        self.assertGreater(row['area'], 150)                    # ~2 x 100 m²
        self.assertLess(row['area'], 250)

    def test_build_cells_and_summary(self):
        import growth_collect as gc
        grid = core.CellGrid(-20.3, -40.3)
        k = int(core.cell_key(3, 4))
        sat = {k: {'px': 100.0, 'valid': 95.0, 'changed': 30.0}}
        bld = {k: {'n': 40.0, 'area': 4000.0, 'google': 25.0, 'microsoft': 15.0, 'osm': 0.0}}
        cells = gc.build_cells(grid, sat, bld, {k: {'total': 10.0}}, 1.0, np.array([k]))
        self.assertEqual(len(cells), 1)
        c = cells[0]
        self.assertEqual((c['confianca'], c['estrato'], c['changed_ha']), ('alta', 'denso', 1.2))
        self.assertEqual((c['google'], c['microsoft']), (25, 15))
        s = gc.summarize(cells, bld)
        self.assertEqual(s['celulas_por_confianca']['alta'], 1)
        self.assertAlmostEqual(s['indice_crescimento'], 1.2 / 0.4, places=3)


class ValidationTests(unittest.TestCase):
    def test_spearman_and_ties(self):
        self.assertAlmostEqual(vg.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(vg.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        self.assertTrue(np.isnan(vg.spearman([1, 1, 1], [1, 2, 3])))
        self.assertAlmostEqual(vg.spearman([1, 2, 2, 4], [1, 2, 2, 4]), 1.0)

    def test_growth_pct_and_month_shift(self):
        self.assertEqual(vg.shift_month((2026, 1), -12), (2025, 1))
        self.assertEqual(vg.shift_month((2026, 3), -5), (2025, 10))
        s = {(2025, 6): 100, (2026, 6): 130}
        self.assertAlmostEqual(vg.growth_pct(s, 12), 30.0)
        self.assertIsNone(vg.growth_pct({(2026, 6): 130}, 12))            # falta o ponto de 12 meses antes
        self.assertIsNone(vg.growth_pct({}, 12))

    def test_compare_detects_agreement_and_warns_when_few_cities(self):
        anatel, predicted = {}, {}
        for i in range(8):
            city = f'M{i}'
            anatel[(city, 'Provedor X')] = {(2025, 6): 1000, (2026, 6): 1000 + 50 * (i + 1)}
            anatel[(city, 'Outro')] = {(2025, 6): 500, (2026, 6): 500}
            predicted[city] = 0.01 * (i + 1)
        r = vg.compare(predicted, anatel)
        self.assertEqual(r['n'], 8)
        self.assertAlmostEqual(r['spearman'], 1.0)
        self.assertLess(r['p_permutacao'], .01)
        only = vg.compare(predicted, anatel, provider='provedor x')
        self.assertGreater(only['linhas'][0]['acessos_12m_pct'], 0)
        self.assertIn('aviso', vg.compare({'M0': .1, 'M1': .2}, anatel))

    def test_load_anatel_filters_and_aggregates(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.csv'
            p.write_text('Ano;Mês;Empresa;UF;Município;Tecnologia;Acessos\n'
                         '2026;6;X;ES;Serra;Fibra;10\n2026;6;X;ES;Serra;Cabo;5\n2026;6;Y;MG;Itajubá;Fibra;7\n', encoding='utf-8')
            all_es = vg.load_anatel(p, {'ES'})
            fibra = vg.load_anatel(p, {'ES'}, 'fibra')
        self.assertEqual(all_es[('Serra', 'X')][(2026, 6)], 15)
        self.assertEqual(fibra[('Serra', 'X')][(2026, 6)], 10)
        self.assertNotIn(('Itajubá', 'Y'), all_es)


if __name__ == '__main__':
    unittest.main()
