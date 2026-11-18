import unittest
import numpy as np

from recomendacao_imobiliaria.sentinel1_collector import water_fraction
from recomendacao_imobiliaria.terrain_collector import slope_pct_from_elevation_range


class TerrainCollectorsTest(unittest.TestCase):
    def test_slope_estimate(self):
        self.assertEqual(slope_pct_from_elevation_range(70, 700), 10.0)

    def test_water_fraction_uses_both_polarizations(self):
        vv = np.array([[0.02, 0.12]])
        vh = np.array([[0.01, 0.01]])
        self.assertEqual(water_fraction(vv, vh), 0.5)


from recomendacao_imobiliaria.terrain_collector import (
    local_minimum, pixel_size_m, pixel_slope_pct, relative_height, summarize_cell,
)


class TerrainMetricsTest(unittest.TestCase):
    def test_planar_ramp_has_uniform_slope(self):
        # Sobe 3 m a cada pixel de 30 m: 10% em toda a rampa.
        elev = np.tile(np.arange(10) * 3.0, (10, 1))
        slope = pixel_slope_pct(elev, 30.0, 30.0)
        np.testing.assert_allclose(slope, 10.0)

    def test_valley_and_hill_in_same_cell_is_not_reported_as_steep_everywhere(self):
        # Plano com um degrau de 70 m numa unica coluna: a amplitude antiga daria 10%
        # para a celula inteira; a mediana por pixel deve continuar perto de zero.
        elev = np.zeros((20, 20)); elev[:, 10:] = 70.0
        summary = summarize_cell(pixel_slope_pct(elev, 30.0, 30.0), np.zeros_like(elev))
        self.assertEqual(summary["slope_pct"], 0.0)
        self.assertGreater(summary["slope_p90_pct"], summary["slope_pct"])
        self.assertAlmostEqual(summary["steep_share"], 0.1)

    def test_local_minimum_and_relative_height_follow_the_valley(self):
        elev = np.array([[5.0, 4.0, 3.0, 4.0, 5.0]] * 3)
        np.testing.assert_allclose(local_minimum(elev, 1)[1], [4.0, 3.0, 3.0, 3.0, 4.0])
        np.testing.assert_allclose(relative_height(elev, 2)[1], [2.0, 1.0, 0.0, 1.0, 2.0])

    def test_nan_pixels_are_ignored(self):
        elev = np.array([[np.nan, 2.0], [1.0, 3.0]])
        self.assertEqual(local_minimum(elev, 1)[0, 1], 1.0)
        self.assertIsNone(summarize_cell(np.full((2, 2), np.nan), np.full((2, 2), np.nan)))

    def test_pixel_size_shrinks_longitude_with_latitude(self):
        dx, dy = pixel_size_m(0.0003, -20.3)  # Vitoria
        self.assertAlmostEqual(dy, 33.17, places=1)
        self.assertAlmostEqual(dx, 31.32, places=1)
