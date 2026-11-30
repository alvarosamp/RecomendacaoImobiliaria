#!/usr/bin/env bash
# Carrega o banco exportado num Postgres online VAZIO (Neon). Uso: scripts/load_db_online.sh "postgresql://..."
set -euo pipefail
URL="${1:?informe a string de conexao do Neon}"
DUMP="${2:-output/deploy/urbia_dados.sql.gz}"
[ -f "$DUMP" ] || { echo "Gere o arquivo antes: scripts/export_db_for_deploy.sh"; exit 1; }
# sem psql local, usa o do container gp-db
if command -v psql >/dev/null; then PSQL=(psql); else PSQL=(docker exec -i gp-db psql); fi
gunzip -c "$DUMP" | "${PSQL[@]}" "$URL" -q -v ON_ERROR_STOP=1 >/dev/null
echo "Carga concluida. Areas no banco online:"
"${PSQL[@]}" "$URL" -Atc "select count(*) from geo.scores"
