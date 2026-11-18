import unittest

from recomendacao_imobiliaria.risk_susceptibility import assess_susceptibility


class RiskSusceptibilityTest(unittest.TestCase):
    def test_full_evidence_can_raise_high_alert(self):
        result = assess_susceptibility(
            slope_pct=24, drainage_distance_m=20, water_observation_rate=0.9,
            ndvi_slope_180=-0.003, ndbi_slope_180=0.003,
        )
        self.assertEqual(result.alert_level, "alto")
        self.assertGreaterEqual(result.confidence, 0.7)
        self.assertEqual(result.evidence["risco_dominante"], "alagamento")

    def test_satellite_only_is_observation_not_confirmed_risk(self):
        result = assess_susceptibility(ndvi_slope_180=-0.003, ndbi_slope_180=0.003)
        self.assertEqual(result.alert_level, "em_observacao")
        self.assertLess(result.confidence, 0.45)

    def test_no_evidence_is_disclosed(self):
        result = assess_susceptibility()
        self.assertEqual(result.alert_level, "dados_insuficientes")

    def test_floodplain_and_steep_hill_are_separate_hazards(self):
        floodplain = assess_susceptibility(
            slope_pct=1, slope_p90_pct=3, steep_share=0, relative_height_m=1,
            drainage_distance_m=30, water_observation_rate=0.6,
        )
        hill = assess_susceptibility(
            slope_pct=35, slope_p90_pct=60, steep_share=0.7, relative_height_m=80,
            drainage_distance_m=900, water_observation_rate=0.0,
        )
        self.assertEqual(floodplain.evidence["risco_dominante"], "alagamento")
        self.assertEqual(floodplain.evidence["riscos"]["alagamento"]["nivel"], "alto")
        self.assertEqual(floodplain.evidence["riscos"]["deslizamento"]["nivel"], "baixo")
        self.assertEqual(hill.evidence["risco_dominante"], "deslizamento")
        self.assertEqual(hill.evidence["riscos"]["deslizamento"]["nivel"], "alto")
        self.assertEqual(hill.evidence["riscos"]["alagamento"]["nivel"], "baixo")
        self.assertEqual(floodplain.alert_level, "alto")
        self.assertEqual(hill.alert_level, "alto")

    def test_terrain_only_flat_dry_area_is_low(self):
        result = assess_susceptibility(slope_pct=4, slope_p90_pct=8, steep_share=0, relative_height_m=25)
        self.assertEqual(result.alert_level, "baixo")


def test_dry_sar_does_not_lower_flood_score():
    from recomendacao_imobiliaria.risk_susceptibility import assess_susceptibility
    base = dict(slope_pct=2.0, relative_height_m=1.0, drainage_distance_m=50.0)
    without = assess_susceptibility(**base).evidence["riscos"]["alagamento"]
    dry = assess_susceptibility(**base, water_observation_rate=0.01).evidence["riscos"]["alagamento"]
    wet = assess_susceptibility(**base, water_observation_rate=0.30).evidence["riscos"]["alagamento"]
    assert dry["score"] == without["score"] and dry["confianca"] > without["confianca"]
    assert wet["score"] >= dry["score"]
