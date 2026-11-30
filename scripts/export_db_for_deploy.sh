#!/usr/bin/env bash
# Exporta o banco para publicar: tabelas de conta/casos só com a ESTRUTURA (nenhum registro);
# dados territoriais (geo, market, ops) completos.
set -euo pipefail
OUT="${1:-output/deploy/urbia_dados.sql.gz}"
mkdir -p "$(dirname "$OUT")"
DUMP=(docker exec gp-db pg_dump -U admin -d ImobiliariaDB --no-owner --no-privileges)
{
  echo "CREATE EXTENSION IF NOT EXISTS postgis;"
  "${DUMP[@]}" --schema-only -n public | grep -v "^CREATE SCHEMA public\|^COMMENT ON SCHEMA public"
  "${DUMP[@]}" -n geo -n market -n ops
} | gzip > "$OUT"
ls -lh "$OUT"
