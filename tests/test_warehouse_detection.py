import numpy as np
from shapely.geometry import box

from recomendacao_imobiliaria.warehouse_detection import (
    WarehouseParams, cnae_kind, confidence_of, footprint_status, merge_footprints,
    quadkey, roof_mask, spectral_indices,
)

P = WarehouseParams()


def _bands(blue, green, red, nir, swir):
    return {k: np.array([v], dtype="float32") for k, v in
            dict(blue=blue, green=green, red=red, nir=nir, swir16=swir).items()}


def test_metal_roof_vs_vegetation():
    roof = spectral_indices(_bands(0.25, 0.27, 0.28, 0.32, 0.33))
    grass = spectral_indices(_bands(0.04, 0.07, 0.05, 0.35, 0.20))
    assert roof_mask(roof, P)[0] and not roof_mask(grass, P)[0]


def test_new_existing_indeterminate():
    before = dict(valid_fraction=1, roof_fraction=0.05, ndvi_mean=0.6, ndbi_mean=-0.3)
    after = dict(valid_fraction=1, roof_fraction=0.8, ndvi_mean=0.1, ndbi_mean=0.0)
    status, ev = footprint_status(before, after, P)
    assert status == "novo" and any("NDVI" in e for e in ev)
    assert footprint_status(after, after, P)[0] == "existente"
    assert footprint_status(dict(before, valid_fraction=0.2), after, P)[0] == "indeterminado"


def test_confidence_needs_independent_evidence():
    assert confidence_of("novo", {"osm"}, None) == "baixa"
    assert confidence_of("novo", {"osm", "ms_buildings"}, None) == "media"
    assert confidence_of("novo", {"osm", "ms_buildings"}, "logistica") == "alta"


def test_cnae():
    assert cnae_kind("5211-7/01") == "logistica"
    assert cnae_kind("2512800") == "industria"
    assert cnae_kind("4711302") is None


def test_merge_footprints_dedup():
    osm = [{"geometry": box(0, 0, 50, 40), "source": "osm"}]
    ms = [{"geometry": box(2, 2, 50, 40), "source": "ms_buildings"},
          {"geometry": box(200, 0, 260, 40), "source": "ms_buildings"}]
    merged = merge_footprints(ms, osm)
    assert len(merged) == 2 and merged[0]["sources"] == {"osm", "ms_buildings"}


def test_quadkey_known():
    # Bing: (lon 0, lat 0) z1 -> "3"
    assert quadkey(0.1, -0.1, 1) == "3"
    assert len(quadkey(-45.95, -22.23, 9)) == 9


def test_bare_soil_is_not_roof():
    soil = spectral_indices(_bands(0.08, 0.11, 0.15, 0.22, 0.34))
    assert not roof_mask(soil, P)[0]
