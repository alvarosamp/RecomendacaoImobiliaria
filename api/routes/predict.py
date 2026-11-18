from __future__ import annotations

import os

import numpy as np
import pandas as pd
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()

MODEL_PATH = os.getenv("MODEL_PATH", "models/price_model.joblib")


class PredictRequest(BaseModel):
    area_m2: float
    bedrooms: int = 0
    bathrooms: int = 0
    parking_spaces: int = 0
    property_type: str = "apartamento"
    latitude: float = 0.0
    longitude: float = 0.0


BASE_PRICE_M2 = {
    "apartamento": 5200,
    "casa": 4300,
    "comercial": 5600,
    "terreno": 1250,
}


DEMO_MODEL_WARNING = (
    "Modelo treinado com anúncios demonstrativos (sintéticos), não com o mercado real. "
    "Use apenas como ilustração; para avaliar, importe anúncios reais e retreine (train-price --from-db)."
)


def _training_warning(bundle: dict) -> str | None:
    """Aviso de proveniência: modelos antigos (sem registro) foram treinados com dados sintéticos."""
    source = bundle.get("training_source") or {}
    if source.get("kind") in (None, "demo"):
        return DEMO_MODEL_WARNING
    if source.get("kind") != "real":
        return ("Modelo treinado com CSV de origem nao verificada (nao veio de market.listings). "
                "Confirme a origem dos anuncios antes de usar o valor.")
    return None


def _data_quality(bundle: dict) -> str:
    kind = (bundle.get("training_source") or {}).get("kind")
    return {"real": "anuncios_reais", "demo": "demo"}.get(kind, "nao_verificado")


def _model_interval(bundle: dict, price: float) -> tuple[float, float, str]:
    """Faixa pelo erro de holdout do treino; sem esse registro, faixa ilustrativa explicita."""
    source = bundle.get("training_source") or {}
    mae, median = source.get("mae_holdout"), source.get("target_median")
    if mae and median:
        rel = min(0.6, float(mae) / float(median))
        return price * (1 - rel), price * (1 + rel), f"+-{rel:.0%}: erro medio absoluto do holdout do treino"
    return price * 0.88, price * 1.12, "+-12% ILUSTRATIVA: o modelo salvo nao registrou o erro de validacao"


def _fallback_price(req: PredictRequest) -> dict:
    base = BASE_PRICE_M2.get(req.property_type, 4300)
    area = max(req.area_m2, 1)
    rooms_factor = 1 + min(req.bedrooms, 5) * 0.035 + min(req.bathrooms, 5) * 0.028
    parking_factor = 1 + min(req.parking_spaces, 4) * 0.025
    location_factor = 1.0  # sem dado de localizacao: nao ha ajuste geografico sem fonte
    if req.property_type == "terreno":
        rooms_factor = 1.0
        parking_factor = 1.0
    price = area * base * rooms_factor * parking_factor * location_factor
    return {
        "predicted_price": round(price, 2),
        "price_low": round(price * 0.82, 2),
        "price_high": round(price * 1.18, 2),
        "price_per_m2": round(price / area, 2),
        "model_status": "fallback_hedonic",
        "interval_kind": "+-18% ILUSTRATIVA, sem base estatistica",
        "provenance": "R$/m2 de referencia fixo no codigo (sem fonte de mercado nem data); nao e avaliacao",
        "confidence": "baixa",
        "explain": [
            f"base regional estimada de R$ {base:,.0f}/m2".replace(",", "."),
            "ajuste por quartos, banheiros e vagas (fatores fixos, sem calibracao)",
            "treine o LightGBM para substituir esta estimativa por modelo supervisionado",
        ],
        "data_quality": "sem_fonte",
    }


@router.post("/predict")
def predict(req: PredictRequest):
    if not os.path.exists(MODEL_PATH):
        result = _fallback_price(req)
        result["warning"] = "Modelo LightGBM nao treinado. Usando estimativa hedônica de baixo custo."
        return result

    try:
        import joblib

        bundle = joblib.load(MODEL_PATH)
        model = bundle["model"]
        numeric_features: list[str] = bundle["numeric_features"]
        categorical_features: list[str] = bundle["categorical_features"]
        encoder = bundle.get("encoder")

        row = {
            "area_m2": req.area_m2,
            "bedrooms": req.bedrooms,
            "bathrooms": req.bathrooms,
            "parking_spaces": req.parking_spaces,
            "property_type": req.property_type,
            "latitude": req.latitude,
            "longitude": req.longitude,
        }

        df = pd.DataFrame([row])

        try:
            from recomendacao_imobiliaria.ml import enrich_with_postgis
            df = enrich_with_postgis(df)
        except Exception:
            pass

        for col in numeric_features + categorical_features:
            if col not in df.columns:
                df[col] = np.nan

        if encoder is not None and categorical_features:
            df[categorical_features] = encoder.transform(df[categorical_features].astype(str))

        X = df[numeric_features + categorical_features].values.astype(float)
        price = float(model.predict(X)[0])
        warning = _training_warning(bundle)
        low, high, interval_kind = _model_interval(bundle, price)
        quality = _data_quality(bundle)
        result = {
            "predicted_price": round(price, 2),
            "price_low": round(low, 2),
            "price_high": round(high, 2),
            "interval_kind": interval_kind,
            "confidence": "media" if quality == "anuncios_reais" and "holdout" in interval_kind else "baixa",
            "provenance": "LightGBM sobre anuncios (preco pedido, nao transacao)",
            "price_per_m2": round(price / max(req.area_m2, 1), 2),
            "model_status": "lightgbm",
            "data_quality": quality,
            "training_source": bundle.get("training_source"),
        }
        if warning:
            result["warning"] = warning
        return result
    except Exception:
        # Modelo treinado presente no disco, mas dependencia (ex.: lightgbm) ou
        # arquivo indisponivel neste ambiente — degrada para a estimativa hedonica
        # em vez de derrubar a rota com 500.
        result = _fallback_price(req)
        result["warning"] = "Modelo LightGBM indisponivel neste ambiente. Usando estimativa hedônica de baixo custo."
        return result
