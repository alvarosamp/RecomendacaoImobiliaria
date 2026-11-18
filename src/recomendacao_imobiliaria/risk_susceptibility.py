"""Alerta de suscetibilidade territorial com evidencias satelitais e de relevo.

Alagamento e deslizamento sao avaliados separadamente: os fatores sao opostos
(varzea baixa e plana versus encosta ingreme) e se anulariam num score unico.
O resultado e um sinal de triagem, nunca um laudo ou uma classificacao legal de risco.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import pandas as pd
from sqlalchemy import text

from .config import Settings, load_settings
from .db import db_engine

INPUT_COLUMNS = [
    "slope_pct", "slope_p90_pct", "steep_share", "relative_height_m", "lowland_share",
    "drainage_distance_m", "water_observation_rate",
]


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


@dataclass(frozen=True)
class RiskSignal:
    susceptibility_score: float
    alert_level: str
    confidence: float
    components: dict[str, float]
    evidence: dict[str, object]


SAR_MIN_RATE = 0.05


def _level(score: float, confidence: float) -> str:
    if confidence < 0.45:
        return "em_observacao"
    if score >= 0.70:
        return "alto"
    if score >= 0.40:
        return "medio"
    return "baixo"


def _combine(components: dict[str, float], weights: dict[str, float]) -> tuple[float, float]:
    total = sum(weights.values())
    if not total:
        return 0.0, 0.0
    return round(sum(components[k] * weights[k] for k in weights) / total, 4), round(total, 2)


def assess_susceptibility(
    *,
    ndvi_slope_180: float | None = None,
    ndbi_slope_180: float | None = None,
    slope_pct: float | None = None,
    slope_p90_pct: float | None = None,
    steep_share: float | None = None,
    relative_height_m: float | None = None,
    lowland_share: float | None = None,
    drainage_distance_m: float | None = None,
    water_observation_rate: float | None = None,
) -> RiskSignal:
    """Avalia alagamento e deslizamento; o alerta geral e o pior dos dois.

    ``water_observation_rate`` e a fracao 0-1 de observacoes com agua numa serie
    Sentinel-1. ``relative_height_m`` vem do DEM (altura sobre o fundo de vale).
    A confianca de cada risco e a soma dos pesos das camadas disponiveis.
    """
    evidence: dict[str, object] = {"type": "suscetibilidade_analitica"}
    for key, value in {
        "slope_pct": slope_pct, "slope_p90_pct": slope_p90_pct, "steep_share": steep_share,
        "relative_height_m": relative_height_m, "lowland_share": lowland_share, "drainage_distance_m": drainage_distance_m,
        "water_observation_rate": water_observation_rate,
        "ndvi_slope_180": ndvi_slope_180, "ndbi_slope_180": ndbi_slope_180,
    }.items():
        if value is not None:
            evidence[key] = float(value)

    vegetation_loss = _clamp(-float(ndvi_slope_180 or 0) / 0.004)
    built_growth = _clamp(float(ndbi_slope_180 or 0) / 0.004)
    has_trend = ndvi_slope_180 is not None or ndbi_slope_180 is not None

    # Alagamento: agua observada, perto da drenagem, fundo de vale, terreno plano, impermeabilizacao.
    flood_c: dict[str, float] = {}
    flood_w: dict[str, float] = {}
    # SAR: agua observada e evidencia forte; ausencia de agua NAO e evidencia de seguranca (serie curta,
    # passagem fora do pico, double bounce urbano). Abaixo de SAR_MIN_RATE so entra na confianca.
    sar_weight = 0.0
    if water_observation_rate is not None:
        sar_weight = 0.35
        if float(water_observation_rate) >= SAR_MIN_RATE:
            flood_c["recorrencia_agua_sar"], flood_w["recorrencia_agua_sar"] = _clamp(float(water_observation_rate) / 0.20), 0.35
    if drainage_distance_m is not None:
        flood_c["proximidade_drenagem"], flood_w["proximidade_drenagem"] = _clamp(1 - float(drainage_distance_m) / 300.0), 0.25
    if relative_height_m is not None:
        flood_c["fundo_de_vale"], flood_w["fundo_de_vale"] = _clamp(1 - float(relative_height_m) / 10.0), 0.25
    if lowland_share is not None:
        # 10% da celula em varzea ja satura: a mancha de inundacao e estreita frente a celula.
        flood_c["varzea"], flood_w["varzea"] = _clamp(float(lowland_share) / 0.10), 0.30
    if slope_pct is not None:
        flood_c["terreno_plano"], flood_w["terreno_plano"] = _clamp(1 - float(slope_pct) / 5.0), 0.05
    if has_trend:
        flood_c["impermeabilizacao"], flood_w["impermeabilizacao"] = built_growth, 0.10

    # Deslizamento: encosta ingreme, area acima de 30%, perda de vegetacao/ocupacao nova.
    slide_c: dict[str, float] = {}
    slide_w: dict[str, float] = {}
    steep = slope_p90_pct if slope_p90_pct is not None else slope_pct
    if steep is not None:
        slide_c["declividade"], slide_w["declividade"] = _clamp((float(steep) - 10.0) / 35.0), 0.45
    if steep_share is not None:
        slide_c["area_acima_30pct"], slide_w["area_acima_30pct"] = _clamp(float(steep_share) / 0.4), 0.30
    if has_trend:
        slide_c["pressao_ocupacao"], slide_w["pressao_ocupacao"] = round((vegetation_loss + built_growth) / 2, 4), 0.25

    if not flood_w and not slide_w:
        return RiskSignal(0.0, "dados_insuficientes", 0.0, {}, evidence)

    flood_score, flood_conf = _combine(flood_c, flood_w)
    if "recorrencia_agua_sar" not in flood_w and sar_weight:
        flood_conf = round(flood_conf + sar_weight, 2)
    slide_score, slide_conf = _combine(slide_c, slide_w)
    hazards = {
        "alagamento": {"score": flood_score, "confianca": flood_conf, "nivel": _level(flood_score, flood_conf) if flood_w else "dados_insuficientes"},
        "deslizamento": {"score": slide_score, "confianca": slide_conf, "nivel": _level(slide_score, slide_conf) if slide_w else "dados_insuficientes"},
    }
    evidence["riscos"] = hazards
    # O alerta geral segue o risco mais grave entre os que tem confianca suficiente.
    reliable = [h for h in hazards.values() if h["confianca"] >= 0.45]
    worst = max(reliable or hazards.values(), key=lambda h: (h["score"] if reliable else h["confianca"]))
    evidence["risco_dominante"] = next(k for k, v in hazards.items() if v is worst)
    components = {f"alagamento.{k}": v for k, v in flood_c.items()} | {f"deslizamento.{k}": v for k, v in slide_c.items()}
    return RiskSignal(worst["score"], _level(worst["score"], worst["confianca"]), worst["confianca"], components, evidence)


def calculate_risk_signals(settings: Settings | None = None) -> int:
    settings = settings or load_settings()
    with db_engine(settings) as engine:
        frame = pd.read_sql(
            text(f"""
                SELECT g.h3_id, f.ndvi_slope_180, f.ndbi_slope_180,
                       {", ".join("i." + c for c in INPUT_COLUMNS)}
                FROM geo.grid_h3 g
                LEFT JOIN geo.features f USING (h3_id)
                LEFT JOIN geo.risk_inputs i USING (h3_id)
            """),
            engine,
        )
        with engine.begin() as conn:
            for row in frame.to_dict(orient="records"):
                values = {key: (None if pd.isna(value) else value) for key, value in row.items()}
                h3_id = values.pop("h3_id")
                signal = assess_susceptibility(**values)
                conn.execute(text("""
                    INSERT INTO geo.risk_signals
                    (h3_id, susceptibility_score, alert_level, confidence, components, evidence, calculated_at)
                    VALUES (:h3_id, :score, :alert_level, :confidence, CAST(:components AS jsonb),
                            CAST(:evidence AS jsonb), now())
                    ON CONFLICT (h3_id) DO UPDATE SET
                      susceptibility_score = EXCLUDED.susceptibility_score,
                      alert_level = EXCLUDED.alert_level,
                      confidence = EXCLUDED.confidence,
                      components = EXCLUDED.components,
                      evidence = EXCLUDED.evidence,
                      calculated_at = now()
                """), {
                    "h3_id": h3_id, "score": signal.susceptibility_score,
                    "alert_level": signal.alert_level, "confidence": signal.confidence,
                    "components": json.dumps(signal.components), "evidence": json.dumps(signal.evidence),
                })
    return len(frame)


def import_risk_inputs_csv(csv_path: str, settings: Settings | None = None, source_name: str = "external") -> int:
    """Importa camadas de risco por H3, preservando as colunas ausentes no CSV.

    Cada coletor (DEM, Sentinel-1, hidrografia) entrega so as suas colunas; um
    import nao pode apagar o que outro ja gravou.
    """
    frame = pd.read_csv(csv_path)
    if "h3_id" not in frame.columns:
        raise ValueError("CSV de risco deve conter h3_id")
    present = [c for c in INPUT_COLUMNS if c in frame.columns]
    if not present:
        raise ValueError(f"CSV de risco sem nenhuma coluna reconhecida: {', '.join(INPUT_COLUMNS)}")
    if "reference_date" not in frame.columns:
        frame["reference_date"] = None
    columns = [*present, "reference_date"]
    updates = ",\n                  ".join(f"{c} = COALESCE(EXCLUDED.{c}, geo.risk_inputs.{c})" for c in columns)
    statement = text(f"""
        INSERT INTO geo.risk_inputs (h3_id, {", ".join(columns)}, source_name, updated_at)
        VALUES (:h3_id, {", ".join(":" + c for c in columns)}, :source_name, now())
        ON CONFLICT (h3_id) DO UPDATE SET
                  {updates},
                  source_name = EXCLUDED.source_name, updated_at = now()
    """)
    settings = settings or load_settings()
    with db_engine(settings) as engine, engine.begin() as conn:
        for row in frame[["h3_id", *columns]].to_dict(orient="records"):
            values = {key: (None if pd.isna(value) else value) for key, value in row.items()}
            conn.execute(statement, {**values, "source_name": source_name})
    return len(frame)
