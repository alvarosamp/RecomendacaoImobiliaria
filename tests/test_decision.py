import unittest

try:
    import pandas as pd

    from recomendacao_imobiliaria.decision import enrich_opportunities
except ModuleNotFoundError:
    pd = None
    enrich_opportunities = None


@unittest.skipIf(pd is None, "pandas nao instalado")
class DecisionTest(unittest.TestCase):
    def test_enrich_opportunities_adds_priority_and_summary(self):
        frame = pd.DataFrame(
            [
                {
                    "h3_id": "a",
                    "score_residencial": 80,
                    "score_comercial": 55,
                    "ndvi_slope_180": -0.002,
                    "ndbi_slope_180": 0.002,
                    "explain_json": {
                        "main_recommendations": [{"use": "mercado", "why": "carencia"}],
                        "zoning": {
                            "zona": "ZC",
                            "residential_plan_status": "allowed",
                            "commercial_plan_status": "allowed",
                        },
                    },
                }
            ]
        )

        result = enrich_opportunities(frame)

        self.assertEqual(result.loc[0, "priority"], "alta")
        self.assertEqual(result.loc[0, "primary_use"], "residencial")
        self.assertIn("mercado", result.loc[0, "summary"])

    def test_missing_zoning_cannot_be_high_priority(self):
        frame = pd.DataFrame([{
            "h3_id": "pending",
            "score_residencial": 95,
            "score_comercial": 90,
            "explain_json": {"zoning": {"zona": None}},
        }])

        result = enrich_opportunities(frame)

        self.assertEqual(result.loc[0, "priority"], "investigar")
        self.assertEqual(result.loc[0, "primary_use"], "validacao territorial")


if __name__ == "__main__":
    unittest.main()


def test_official_high_risk_is_not_hidden_by_conditioned_zone():
    import json
    from recomendacao_imobiliaria.decision import _priority, _risk_level
    explain = json.dumps({"zoning": {"zona": "ZM2", "residential_plan_status": "conditioned"}})
    assert _risk_level({"explain_json": explain, "official_risk_level": "alto"}) == "alto"
    assert _risk_level({"explain_json": "{}", "official_risk_level": "alto"}) == "alto"
    assert _risk_level({"explain_json": "{}", "official_risk_level": "baixo"}) == "nao_classificado"
    assert _risk_level({"explain_json": explain, "official_risk_level": "baixo"}) == "medio"
    assert _priority(95, "alto") == "investigar"
