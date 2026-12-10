"""Niteroi: camada 'Minha Casa Minha Vida (MCMV)' da SMHRF (SIGeo, ArcGIS Hub da prefeitura): 22 poligonos com status da obra.
Baixa o GeoJSON bruto para D:/isp-data/validation/. Uso: 'Andamento - x%' = obra em curso em 2026 (positivo forte de construcao nova)."""
import json
import urllib.parse
import urllib.request

U = 'https://sig.niteroi.rj.gov.br/server/rest/services/Hosted/NGP_SMHRF_GESTAO_A_MCMV_PUBLICO/FeatureServer/0/query'
if __name__ == '__main__':
    q = urllib.parse.urlencode({'where': '1=1', 'outFields': '*', 'outSR': 4326, 'f': 'geojson'})
    d = json.load(urllib.request.urlopen(f'{U}?{q}', timeout=90))
    open('D:/isp-data/validation/niteroi_mcmv.geojson', 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))
    for f in d['features']:
        p = f['properties']
        print(p['tx_nome'], '|', p['tx_status'], '|', p['tx_bairro'], '|', p['tx_unidhabit'])
