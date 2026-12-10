#!/bin/sh
# Atualização trimestral da Etapa 1 (rodar onde há internet: seu PC ou o VPS).
# Exemplo de cron no VPS, dia 1 de jan/abr/jul/out às 03:00 (a janela jun–set só fecha em outubro):
#   0 3 1 1,4,7,10 * cd /caminho/isp-recomendacao && ./refresh_growth.sh >> growth.log 2>&1
set -e
YEARS="${YEARS:-2021-$(date +%Y)}"
for id in $(python3 -c "import json;print(' '.join(c['id'] for c in json.load(open('data/sintercom_cities.json'))['cities'] if c.get('papel') != 'validacao'))"); do
  python3 growth_collect.py --city "$id" --years "$YEARS" --fetch-buildings --cnefe auto
done
