-- Metricas de relevo do Copernicus DEM para separar alagamento de deslizamento.
ALTER TABLE geo.risk_inputs ADD COLUMN IF NOT EXISTS slope_p90_pct DOUBLE PRECISION;
ALTER TABLE geo.risk_inputs ADD COLUMN IF NOT EXISTS steep_share DOUBLE PRECISION;
ALTER TABLE geo.risk_inputs ADD COLUMN IF NOT EXISTS relative_height_m DOUBLE PRECISION;

COMMENT ON COLUMN geo.risk_inputs.slope_pct IS 'Declividade mediana dos pixels DEM na celula (%)';
COMMENT ON COLUMN geo.risk_inputs.slope_p90_pct IS 'Declividade do decil mais ingreme da celula (%)';
COMMENT ON COLUMN geo.risk_inputs.steep_share IS 'Fracao da celula com declividade >= 30% (Lei 6.766/79)';
COMMENT ON COLUMN geo.risk_inputs.relative_height_m IS 'Altura (p10) acima do ponto mais baixo num raio de ~750 m; proxy de HAND';
ALTER TABLE geo.risk_inputs ADD COLUMN IF NOT EXISTS lowland_share DOUBLE PRECISION;
COMMENT ON COLUMN geo.risk_inputs.lowland_share IS 'Fracao da celula ate 3 m acima do fundo de vale e com declividade ate 5% (varzea)';
