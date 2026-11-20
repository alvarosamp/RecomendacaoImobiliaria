#!/usr/bin/env bash
# Exporta so os dados territoriais (geo, market, ops). NAO exporta contas, casos nem leads (schema public).
set -euo pipefail
OUT="${1:-urbia_dados.sql.gz}"
docker exec gp-db pg_dump -U admin -d ImobiliariaDB --no-owner --no-privileges -n geo -n market -n ops | gzip > "$OUT"
ls -lh "$OUT"
