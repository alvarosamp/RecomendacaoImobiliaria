from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from .demo_data import sample_areas
from .scoring import score_area


def score_demo() -> None:
    results = [score_area(area) for area in sample_areas()]
    payload = [
        {
            "h3_id": result.h3_id,
            "score_residencial": result.score_residencial,
            "score_comercial": result.score_comercial,
            "explain": result.explain,
        }
        for result in results
    ]
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="imobiliaria")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- pipeline basico ---
    subparsers.add_parser("score-demo", help="Roda scoring com dados demonstrativos.")
    subparsers.add_parser("fetch-boundary", help="Busca limite municipal no OSM e salva no PostGIS.")
    subparsers.add_parser("build-grid", help="Gera grid H3 a partir do limite municipal.")
    subparsers.add_parser("fetch-pois", help="Busca POIs no OSM e salva no PostGIS.")
    subparsers.add_parser("build-features", help="Calcula features basicas de acessibilidade.")
    subparsers.add_parser("compute-travel-access", help="Camada adicional: tempo real a pe (Mapbox Isochrone) ate o POI mais proximo. Exige MAPBOX_TOKEN; nao afeta o score calibrado.")
    subparsers.add_parser("update-index-features", help="Atualiza features NDVI/NDBI a partir de geo.indices.")
    subparsers.add_parser("score-db", help="Calcula scores para as features do PostGIS.")
    subparsers.add_parser("run-mvp", help="Executa boundary, grid, POIs, features e scores.")

    # --- indices remotos ---
    indices_parser = subparsers.add_parser("import-indices", help="Importa CSV com NDVI/NDBI por H3.")
    indices_parser.add_argument("--csv", required=True, help="CSV com h3_id, date, ndvi, ndbi.")

    sample_indices_parser = subparsers.add_parser("write-sample-indices", help="Gera CSV exemplo de indices.")
    sample_indices_parser.add_argument("--path", default="data/sample_indices.csv")

    # --- ML de precos ---
    train_parser = subparsers.add_parser("train-price", help="Treina modelo inicial de preco.")
    train_parser.add_argument("--csv", default=None, help="CSV com anuncios/imoveis.")
    train_parser.add_argument("--from-db", action="store_true", help="Treina com os anuncios reais de market.listings.")
    train_parser.add_argument("--model-path", default="models/price_model.joblib")
    train_parser.add_argument("--trials", type=int, default=50, help="Numero de trials Optuna para tuning.")
    train_parser.add_argument("--no-enrich", action="store_true", help="Nao enriquecer com PostGIS.")

    predict_parser = subparsers.add_parser("predict-price", help="Prediz precos usando modelo treinado.")
    predict_parser.add_argument("--csv", required=True, help="CSV com imoveis para prever.")
    predict_parser.add_argument("--model-path", default="models/price_model.joblib")
    predict_parser.add_argument("--output", default="data/processed/predicted_prices.csv")

    # --- Plano Diretor ---
    plan_parser = subparsers.add_parser("check-plan", help="Avalia compatibilidade de zona e uso.")
    plan_parser.add_argument("--zone", required=True, help="Codigo ou nome da zona.")
    plan_parser.add_argument("--use", required=True, help="Uso pretendido: residencial, comercial, etc.")
    subparsers.add_parser("inspect-legal-annexes", help="Verifica anexos legais necessarios para regras do PDPA.")

    # --- zoneamento oficial ---
    zoning_parser = subparsers.add_parser("import-zoning", help="Importa GeoJSON/Shapefile de zoneamento oficial.")
    zoning_parser.add_argument("--file", required=True, help="Caminho para GeoJSON ou Shapefile.")

    inspect_zoning_parser = subparsers.add_parser("inspect-zoning", help="Inspeciona arquivo de zoneamento sem importar.")
    inspect_zoning_parser.add_argument("--file", default=None, help="Caminho para KML/KMZ/GeoJSON/SHP/GPKG.")

    import_official_parser = subparsers.add_parser("import-official-zoning", help="Importa o zoneamento oficial encontrado em data/official.")
    import_official_parser.add_argument("--file", default=None, help="Opcional: caminho para substituir o arquivo padrao.")

    subparsers.add_parser("gen-sample-zoning", help="Gera GeoJSON de zoneamento de exemplo para testes.")

    # --- Sentinel-2 real ---
    sentinel_parser = subparsers.add_parser(
        "collect-sentinel2",
        help="Coleta NDVI/NDBI real via Sentinel-2 (Planetary Computer).",
    )
    sentinel_parser.add_argument("--start", help="Data inicial YYYY-MM-DD (padrao: 180 dias atras).")
    sentinel_parser.add_argument("--end", help="Data final YYYY-MM-DD (padrao: hoje).")
    sentinel_parser.add_argument("--output", default="data/sentinel2_indices.csv")
    sentinel_parser.add_argument("--max-cloud", type=float, default=30.0, help="Cobertura de nuvens maxima %%.")

    sentinel_sync_parser = subparsers.add_parser("sync-sentinel2", help="Coleta e importa uma série temporal mensal do Sentinel-2.")
    sentinel_sync_parser.add_argument("--months", type=int, default=6)
    sentinel_sync_parser.add_argument("--output", default="data/sentinel2_indices.csv")
    sentinel_sync_parser.add_argument("--max-cloud", type=float, default=30.0)

    risk_input_parser = subparsers.add_parser("import-risk-inputs", help="Importa relevo, drenagem e recorrencia de agua SAR por H3.")
    risk_input_parser.add_argument("--csv", required=True, help="CSV com h3_id e colunas opcionais slope_pct, drainage_distance_m, water_observation_rate.")
    risk_input_parser.add_argument("--source", default="external", help="Fonte tecnica dos dados importados.")
    subparsers.add_parser("calculate-risk-signals", help="Calcula alerta de suscetibilidade territorial por H3.")
    dem_parser = subparsers.add_parser("collect-dem-slope", help="Coleta Copernicus DEM e gera declividade aproximada por H3.")
    dem_parser.add_argument("--output", default="data/risk_dem_inputs.csv")
    dem_parser.add_argument("--source", choices=["cop-dem", "anadem"], default="cop-dem",
                            help="cop-dem (superficie) ou anadem (terreno sem vies de vegetacao, ANA/UFRGS).")
    sar_parser = subparsers.add_parser("collect-sentinel1-water", help="Coleta Sentinel-1 RTC e estima recorrencia de agua por H3.")
    sar_parser.add_argument("--months", type=int, default=12)
    sar_parser.add_argument("--output", default="data/risk_sentinel1_inputs.csv")
    subparsers.add_parser("sync-hydrology", help="Busca hidrografia OSM e calcula distancia de drenagem por H3.")
    subparsers.add_parser("sync-official-susceptibility", help="Importa cartas oficiais de suscetibilidade do SGB/CPRM.")
    change_parser = subparsers.add_parser(
        "detect-change",
        help="Detecta mudanca ano-contra-ano em Sentinel-2 (10 m) no municipio inteiro e agrega por H3.",
    )
    change_parser.add_argument("--before", type=int, required=True, help="Ano de referencia.")
    change_parser.add_argument("--after", type=int, required=True, help="Ano posterior.")
    change_parser.add_argument("--validate", action="store_true", help="Compara com mapa anual de cobertura independente (ate 2023).")
    change_parser.add_argument("--output-dir", default=None, help="Pasta para a mascara em GeoTIFF e o cache das composicoes.")
    wh = subparsers.add_parser("detect-warehouses", help="Galpoes novos (pegadas MS/OSM + Sentinel-2 + CNAE opcional).")
    wh.add_argument("--before", type=int, required=True)
    wh.add_argument("--after", type=int, required=True)
    wh.add_argument("--bbox", nargs=4, type=float, default=None, metavar=("OESTE", "SUL", "LESTE", "NORTE"))
    wh.add_argument("--cnae-csv", default=None, help="CSV cnpj,cnae,lat,lon (Receita geocodificada).")
    wh.add_argument("--output-dir", default=None)
    wh.add_argument("--write-db", action="store_true", help="Grava serie em geo.warehouse_h3.")
    rm = subparsers.add_parser("radar-monthly", help="Radar mensal de obras novas de grande porte (compara com a leitura anterior).")
    rm.add_argument("--before", type=int, default=2019)
    rm.add_argument("--after", type=int, default=date.today().year)
    iw = subparsers.add_parser("import-warehouses", help="Importa o GeoJSON de galpoes e as rodovias principais (OSM).")
    iw.add_argument("--geojson", required=True)
    cn = subparsers.add_parser("collect-cnpj", help="Baixa CNPJ aberto (Receita) e filtra logistica/industria do municipio.")
    cn.add_argument("--release", required=True, help="Mes da publicacao, ex.: 2026-11.")
    subparsers.add_parser("confirm-warehouses", help="Cruza CNPJs (por rua OSM) com os galpoes novos e ajusta a confianca.")
    train_change_parser = subparsers.add_parser(
        "train-change-model",
        help="Treina o classificador de mudanca (nivel 'provavel') contra o mapa de referencia e grava em config/change_model.",
    )
    train_change_parser.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("OESTE", "SUL", "LESTE", "NORTE"))
    train_change_parser.add_argument("--before", type=int, required=True)
    train_change_parser.add_argument("--after", type=int, required=True)
    train_change_parser.add_argument("--cache-dir", default=None)
    train_change_parser.add_argument("--output-dir", default=None, help="Padrao: config/change_model.")
    validate_change_parser = subparsers.add_parser(
        "validate-change",
        help="Mede a taxa de acerto da deteccao em um retangulo (sem usar o banco).",
    )
    validate_change_parser.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("OESTE", "SUL", "LESTE", "NORTE"))
    validate_change_parser.add_argument("--before", type=int, required=True)
    validate_change_parser.add_argument("--after", type=int, required=True)
    validate_change_parser.add_argument("--cache-dir", default=None)
    land_cover_parser = subparsers.add_parser("collect-land-cover", help="Amostra cobertura do solo MapBiomas por celula H3.")
    land_cover_parser.add_argument("--year", type=int, default=2024)

    # --- anuncios reais via API ---
    ml_api_parser = subparsers.add_parser(
        "fetch-listings-ml",
        help="Busca anuncios reais de imoveis via API do Mercado Livre.",
    )
    ml_api_parser.add_argument("--query", default="Pouso Alegre MG", help="Consulta de busca.")
    ml_api_parser.add_argument("--max", type=int, default=200, help="Numero maximo de anuncios.")
    ml_api_parser.add_argument("--output", default="data/ml_listings.csv")
    ml_api_parser.add_argument("--token", default=None, help="OAuth access_token do Mercado Livre (ou defina ML_ACCESS_TOKEN).")

    subparsers.add_parser("fetch-ibge", help="Busca indicadores habitacionais do IBGE para Pouso Alegre.")
    subparsers.add_parser("estimate-population", help="Estima populacao por celula H3 via IBGE (setores censitarios + SIDRA).")
    census_parser = subparsers.add_parser(
        "collect-census-population",
        help="Distribui a populacao do Censo 2022 (por setor censitario) nas celulas H3 e grava em geo.census_h3.",
    )
    census_parser.add_argument("--ibge-code", default=None, help="Codigo IBGE de 7 digitos (padrao: CITY_IBGE_CODE).")
    census_parser.add_argument("--cache-dir", default=None, help="Pasta de cache dos arquivos do IBGE (padrao: data/cache/censo2022).")
    census_parser.add_argument("--refresh", action="store_true", help="Baixa os arquivos do IBGE de novo.")
    places_parser = subparsers.add_parser(
        "collect-place-names",
        help="Descobre o bairro e as principais ruas de cada celula H3 (OpenStreetMap + Correios) e grava no banco.",
    )
    places_parser.add_argument("--cache-dir", default=None, help="Cache das ruas (padrao: data/cache/places).")
    places_parser.add_argument("--refresh", action="store_true", help="Baixa as ruas de novo.")
    subparsers.add_parser("fetch-cnes", help="Busca estabelecimentos de saude (CNES/DataSUS) e insere em geo.osm_pois.")

    # --- normalizacao de listings ---
    normalize_parser = subparsers.add_parser("normalize-listings", help="Normaliza CSV de portal para formato padrao.")
    normalize_parser.add_argument("--csv", required=True, help="CSV bruto de qualquer portal.")
    normalize_parser.add_argument("--output", default=None, help="CSV de saida (padrao: mesmo nome + _normalized).")

    listings_sync_parser = subparsers.add_parser("import-listings", help="Normaliza e persiste anúncios reais no PostGIS.")
    listings_sync_parser.add_argument("--csv", required=True)
    listings_sync_parser.add_argument("--source", default="portal_csv")
    listings_refresh_parser = subparsers.add_parser("sync-listings", help="Atualiza e persiste anúncios reais de mercado.")
    listings_refresh_parser.add_argument("--query", default="Pouso Alegre MG")

    neighborhoods_parser = subparsers.add_parser("import-neighborhoods", help="Importa polígonos oficiais de bairros e vincula o grid H3.")
    neighborhoods_parser.add_argument("--file", default=None)
    neighborhoods_parser.add_argument("--municipality", default="Pouso Alegre")
    neighborhoods_parser.add_argument("--municipality-code", default="3152501")
    neighborhoods_parser.add_argument("--source", default="oficial")

    osm_neighborhoods_parser = subparsers.add_parser("fetch-osm-neighborhoods", help="Baixa bairros/quadrantes do OpenStreetMap para rotular o mapa.")
    osm_neighborhoods_parser.add_argument("--municipality", default="Pouso Alegre")
    osm_neighborhoods_parser.add_argument("--output", default=None)

    cep_neighborhoods_parser = subparsers.add_parser("build-cep-neighborhoods", help="Estima áreas de bairro cruzando ruas do OSM com bairros dos Correios (ViaCEP).")
    cep_neighborhoods_parser.add_argument("--municipality", default="Pouso Alegre")
    cep_neighborhoods_parser.add_argument("--uf", default="MG")
    cep_neighborhoods_parser.add_argument("--cache", default=None, help="Arquivo de cache do ViaCEP (padrão: $VIACEP_CACHE ou data/official/bairros).")

    calibration_parser = subparsers.add_parser("calibrate-priorities", help="Recalibra faixas de prioridade pela distribuição atual dos scores.")
    calibration_parser.add_argument("--apply", action="store_true")
    subparsers.add_parser("sync-official-layers", help="Importa bairros e zoneamento oficiais quando disponíveis.")

    subparsers.add_parser(
        "gen-listings",
        help="Gera CSV realista de imoveis para Pouso Alegre (para treinar o modelo sem dados reais).",
    )

    subparsers.add_parser("official-sources", help="Lista onde buscar Plano Diretor, zoneamento e bases oficiais.")
    subparsers.add_parser("validate-official-data", help="Verifica arquivos oficiais em data/official.")
    subparsers.add_parser("healthcheck", help="Diagnostica arquivos, dados oficiais e PostGIS.")

    report_parser = subparsers.add_parser("export-report", help="Exporta relatorio executivo em Markdown e CSV.")
    report_parser.add_argument("--output-dir", default="reports")
    report_parser.add_argument("--source", choices=["auto", "postgis", "demo"], default="auto")
    report_parser.add_argument("--top", type=int, default=10)

    # --- RAG juridico ---
    subparsers.add_parser("build-rag-index", help="Indexa artigos do Plano Diretor para RAG juridico.")

    rag_parser = subparsers.add_parser("rag-query", help="Responde pergunta juridica sobre o Plano Diretor.")
    rag_parser.add_argument("--question", required=True, help="Pergunta em linguagem natural.")
    rag_parser.add_argument("--model", default="claude-haiku-4-5-20251001")

    args = parser.parse_args()

    # ---- score-demo ----
    if args.command == "score-demo":
        score_demo()
        return

    # ---- ML ----
    if args.command == "train-price":
        try:
            from .ml import train_price_model
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        if args.from_db:
            from .market_data import export_listings_csv
            exported = export_listings_csv(args.csv or "data/processed/market_listings_train.csv")
            if exported["rows"] < 50:
                raise SystemExit(f"Apenas {exported['rows']} anuncios reais em market.listings; importe mais antes de treinar.")
            csv_path, data_kind = exported["output"], "real"
        elif args.csv:
            csv_path, data_kind = args.csv, None
        else:
            raise SystemExit("Informe --csv ou --from-db.")
        result = train_price_model(
            csv_path,
            model_path=args.model_path,
            enrich=not args.no_enrich,
            n_trials=args.trials,
            data_kind=data_kind,
        )
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "predict-price":
        try:
            from .ml import predict_prices
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = predict_prices(args.csv, model_path=args.model_path, output_path=args.output)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    # ---- Plano Diretor ----
    if args.command == "check-plan":
        from .plan_director import evaluate_plan_compatibility
        result = evaluate_plan_compatibility(args.zone, args.use)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "inspect-legal-annexes":
        from .legal_annexes import legal_annexes_as_dicts
        print(json.dumps(legal_annexes_as_dicts(), ensure_ascii=False, indent=2))
        return

    # ---- zoneamento ----
    if args.command == "import-zoning":
        try:
            from .zoning_import import import_zoning_file
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = import_zoning_file(args.file)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "inspect-zoning":
        try:
            from .zoning_import import default_zoning_file, inspect_zoning_file
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        path = args.file or default_zoning_file()
        result = inspect_zoning_file(path)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "import-official-zoning":
        try:
            from .zoning_import import default_zoning_file, import_zoning_file
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        path = args.file or default_zoning_file()
        result = import_zoning_file(path)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "gen-sample-zoning":
        try:
            from .zoning_import import generate_sample_zoning_geojson
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        path = generate_sample_zoning_geojson()
        print(f"GeoJSON de zoneamento de exemplo criado em: {path}")
        return

    # ---- Sentinel-2 ----
    if args.command == "collect-sentinel2":
        try:
            from .satellite_collector import collect_for_grid
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = collect_for_grid(
            start_date=args.start,
            end_date=args.end,
            output_csv=args.output,
            max_cloud_pct=args.max_cloud,
        )
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    # ---- API de anuncios ----
    if args.command == "fetch-listings-ml":
        try:
            from .api_collector import fetch_ml_listings
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = fetch_ml_listings(city_query=args.query, max_results=args.max, output_csv=args.output, access_token=getattr(args, "token", None))
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "fetch-ibge":
        try:
            from .api_collector import fetch_ibge_housing_indicators
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = fetch_ibge_housing_indicators()
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "estimate-population":
        try:
            from .ibge_collector import estimate_h3_population
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        try:
            count = estimate_h3_population()
            print(f"pop_estimated atualizado para {count} celulas H3.")
        except Exception as exc:
            # Non-fatal: log and continue — pipeline should not abort
            print(f"AVISO: estimate-population falhou ({exc}). Continuando sem dados populacionais.")
        return

    if args.command == "collect-census-population":
        from .census_population import collect_census_population
        print(json.dumps(collect_census_population(args.ibge_code, cache_dir=args.cache_dir, refresh=args.refresh),
                         ensure_ascii=False, indent=2))
        return

    if args.command == "collect-place-names":
        from .place_names import collect_place_names
        print(json.dumps(collect_place_names(cache_dir=args.cache_dir, refresh=args.refresh), ensure_ascii=False, indent=2))
        return

    if args.command == "fetch-cnes":
        try:
            from .cnes_collector import fetch_cnes_establishments
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        count = fetch_cnes_establishments()
        print(f"CNES/healthcare: {count} estabelecimentos inseridos em geo.osm_pois.")
        return

    if args.command == "normalize-listings":
        from .listings_import import normalize_listings
        result = normalize_listings(args.csv, output_csv=args.output)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "import-listings":
        from .market_data import import_listings_csv
        print(json.dumps(import_listings_csv(args.csv, source_name=args.source), ensure_ascii=False, indent=2))
        return

    if args.command == "sync-listings":
        from .market_data import sync_listings
        print(json.dumps(sync_listings(args.query), ensure_ascii=False, indent=2))
        return

    if args.command == "import-neighborhoods":
        from .neighborhood_import import default_neighborhood_file, import_neighborhoods
        path = args.file or default_neighborhood_file()
        result = import_neighborhoods(path, municipality=args.municipality,
                                      municipality_code=args.municipality_code, source_name=args.source)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "fetch-osm-neighborhoods":
        from .osm_neighborhoods import DEFAULT_OUTPUT, fetch_osm_neighborhoods
        print(json.dumps(fetch_osm_neighborhoods(args.municipality, args.output or DEFAULT_OUTPUT), ensure_ascii=False, indent=2))
        return

    if args.command == "build-cep-neighborhoods":
        from .cep_neighborhoods import DEFAULT_CACHE, build_cep_neighborhoods
        print(json.dumps(build_cep_neighborhoods(args.municipality, args.uf, cache=args.cache or DEFAULT_CACHE), ensure_ascii=False, indent=2))
        return

    if args.command == "calibrate-priorities":
        from .calibration import calibrate_priorities
        print(json.dumps(calibrate_priorities(apply=args.apply), ensure_ascii=False, indent=2))
        return

    if args.command == "sync-official-layers":
        from .official_sync import sync_official_layers
        print(json.dumps(sync_official_layers(), ensure_ascii=False, indent=2))
        return

    if args.command == "gen-listings":
        from .listings_import import generate_realistic_listings
        path = generate_realistic_listings()
        print(f"CSV de imoveis gerado em: {path}")
        return

    if args.command == "official-sources":
        from .official_sources import official_sources_as_dicts
        print(json.dumps(official_sources_as_dicts(), ensure_ascii=False, indent=2))
        return

    if args.command == "validate-official-data":
        from .official_sources import validate_official_data
        result = validate_official_data()
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "sync-sentinel2":
        try:
            from .data_registry import record_data_source
            from .remote_sensing import import_indices_csv
            from .satellite_collector import collect_time_series_for_grid
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = collect_time_series_for_grid(args.months, args.output, args.max_cloud)
        imported = import_indices_csv(args.output) if result.rows_written else None
        record_data_source("sentinel2", "planetary_computer", source_uri=args.output, row_count=result.rows_written,
                           details={"months": args.months, "scenes_processed": result.scenes_processed, "errors": result.errors})
        print(json.dumps({"collection": result.__dict__, "import": imported.__dict__ if imported else None}, ensure_ascii=False, indent=2))
        return

    if args.command == "import-risk-inputs":
        from .risk_susceptibility import import_risk_inputs_csv
        count = import_risk_inputs_csv(args.csv, source_name=args.source)
        print(f"Inputs de risco importados para {count} celulas H3.")
        return

    if args.command == "calculate-risk-signals":
        from .risk_susceptibility import calculate_risk_signals
        count = calculate_risk_signals()
        print(f"Sinais de suscetibilidade calculados para {count} celulas H3.")
        return

    if args.command == "collect-dem-slope":
        from .terrain_collector import collect_dem_slope_for_grid
        path = collect_dem_slope_for_grid(args.output, source=args.source)
        print(f"Declividade DEM exportada em {path}. Importe com: imobiliaria import-risk-inputs --csv {path} --source {'anadem_v1' if args.source == 'anadem' else 'cop_dem_glo_30'}")
        return

    if args.command == "collect-sentinel1-water":
        from .sentinel1_collector import collect_water_recurrence_for_grid
        path = collect_water_recurrence_for_grid(args.output, months=args.months)
        print(f"Recorrencia SAR exportada em {path}. Importe com: imobiliaria import-risk-inputs --csv {path} --source sentinel1_rtc")
        return

    if args.command == "sync-hydrology":
        from .hydrology import fetch_osm_hydrology, update_drainage_distances
        print(json.dumps({"features": fetch_osm_hydrology(), "cells": update_drainage_distances()}, ensure_ascii=False))
        return

    if args.command == "sync-official-susceptibility":
        from .official_susceptibility import sync_sgb_susceptibility
        count = sync_sgb_susceptibility()
        print(f"Feicoes oficiais de suscetibilidade importadas: {count}.")
        return

    if args.command == "collect-cnpj":
        from .cnpj_collector import collect
        print(f"Estabelecimentos filtrados: {collect(args.release)}")
        return
    if args.command == "confirm-warehouses":
        from .cnpj_collector import confirm_warehouses
        print(json.dumps(confirm_warehouses(), ensure_ascii=False))
        return
    if args.command == "radar-monthly":
        from .warehouse_radar import run_radar
        print(json.dumps(run_radar(args.before, args.after), ensure_ascii=False, indent=2))
        return
    if args.command == "import-warehouses":
        from .warehouse_site import import_footprints, import_main_roads
        print(f"Galpoes: {import_footprints(args.geojson)}; vias principais: {import_main_roads()}")
        return
    if args.command == "detect-warehouses":
        from .warehouse_detection import run_for_city
        print(json.dumps(run_for_city(args.before, args.after, bbox=args.bbox, cnae_csv=args.cnae_csv,
                                      output_dir=args.output_dir, write_db=args.write_db), indent=2, default=str))
        return
    if args.command == "detect-change":
        from .change_detection import run_change_detection
        result = run_change_detection(args.before, args.after, validate=args.validate, output_dir=args.output_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if args.command == "train-change-model":
        from .change_detection import train_change_model
        meta = train_change_model(args.bbox, args.before, args.after, args.output_dir,
                                  cache_dir=Path(args.cache_dir) if args.cache_dir else None)
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        return

    if args.command == "validate-change":
        from .change_detection import validate_bounds
        result = validate_bounds(args.bbox, args.before, args.after, cache_dir=args.cache_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if args.command == "collect-land-cover":
        from .land_cover import collect_mapbiomas_land_cover
        print(f"Cobertura do solo atualizada para {collect_mapbiomas_land_cover(args.year)} celulas H3.")
        return

    if args.command == "healthcheck":
        from .healthcheck import run_healthcheck
        result = run_healthcheck()
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        return

    if args.command == "export-report":
        try:
            from .reports import export_report
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = export_report(output_dir=args.output_dir, source=args.source, top_n=args.top)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    # ---- RAG ----
    if args.command == "build-rag-index":
        try:
            from .rag_juridico import build_index
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        n = build_index()
        print(f"Indice RAG criado com {n} documentos.")
        return

    if args.command == "rag-query":
        try:
            from .rag_juridico import query
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = query(args.question, model=args.model)
        print(f"\nPERGUNTA: {result.question}\n")
        print(f"RESPOSTA:\n{result.answer}\n")
        print("FONTES:")
        for src in result.sources:
            print(f"  - {src['title']} ({src['lei']})")
        return

    # ---- indices remotos ----
    if args.command == "import-indices":
        try:
            from .remote_sensing import import_indices_csv
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        result = import_indices_csv(args.csv)
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
        return

    if args.command == "write-sample-indices":
        try:
            from .remote_sensing import write_sample_indices_csv
        except ModuleNotFoundError as exc:
            _raise_missing_dependency(exc)
        path = write_sample_indices_csv(args.path)
        print(f"CSV exemplo criado em {path}.")
        return

    # ---- pipeline geoespacial ----
    try:
        from .geospatial import (
            build_features,
            build_h3_grid,
            fetch_city_boundary,
            fetch_osm_pois,
            run_mvp_pipeline,
            score_database,
        )
        from .remote_sensing import update_remote_sensing_features
    except ModuleNotFoundError as exc:
        _raise_missing_dependency(exc)

    if args.command == "fetch-boundary":
        fetch_city_boundary()
        print("Limite municipal salvo em geo.city_boundary.")
    elif args.command == "build-grid":
        count = build_h3_grid()
        print(f"Grid H3 gerado: {count} celulas.")
    elif args.command == "fetch-pois":
        count = fetch_osm_pois()
        print(f"POIs salvos: {count}.")
    elif args.command == "build-features":
        count = build_features()
        print(f"Features atualizadas: {count}.")
    elif args.command == "compute-travel-access":
        from .mapbox_access import MapboxConfigError, compute_travel_access
        try:
            count = compute_travel_access()
        except MapboxConfigError as exc:
            print(f"Erro: {exc}")
            return
        print(f"Tempo real de deslocamento gravado para {count} celulas (camada informativa; score calibrado inalterado).")
    elif args.command == "update-index-features":
        result = update_remote_sensing_features()
        print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
    elif args.command == "score-db":
        count = score_database()
        print(f"Scores atualizados: {count}.")
    elif args.command == "run-mvp":
        result = run_mvp_pipeline()
        print(json.dumps(result, ensure_ascii=False, indent=2))


def _raise_missing_dependency(exc: ModuleNotFoundError) -> None:
    package = exc.name or "dependencia"
    raise SystemExit(
        f"Dependencia ausente: {package}. Instale com: python -m pip install -r requirements.txt"
    ) from exc


if __name__ == "__main__":
    main()
