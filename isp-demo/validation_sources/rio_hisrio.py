"""Rio de Janeiro: empreendimentos habitacionais de interesse social (HISRIO, Lei Complementar 97/2009), Data.Rio.
Fonte oficial (Prefeitura do Rio, SMH/SMDU). Baixa os 1.986 poligonos via ArcGIS REST (sem conta) e guarda GeoJSON bruto.
"""
import json
import urllib.parse
import urllib.request
from pathlib import Path

U = 'https://pgeo3.rio.rj.gov.br/arcgis/rest/services/Hosted/BD_HISRIO_CFPH_v2_PUBLICO/FeatureServer/0/query'
RAW = Path('D:/isp-data/validation/hisrio_rio.geojson')


def fetch():
    feats, off = [], 0
    while True:
        q = urllib.parse.urlencode({'where': '1=1', 'outFields': '*', 'outSR': 4326, 'f': 'geojson', 'resultOffset': off, 'resultRecordCount': 500})
        with urllib.request.urlopen(f'{U}?{q}', timeout=120) as r:
            d = json.load(r)
        got = d.get('features', [])
        feats += got
        if len(got) < 500:
            break
        off += 500
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps({'type': 'FeatureCollection', 'features': feats}), encoding='utf-8')
    return feats


def fetch_contratacoes():
    """Camada 1 (contratacoes CAIXA, 658 poligonos) -> hisrio_contratacoes_rio.geojson"""
    q = urllib.parse.urlencode({'where': '1=1', 'outFields': '*', 'outSR': 4326, 'f': 'geojson', 'resultRecordCount': 1000})
    with urllib.request.urlopen(U.replace('/0/query', '/1/query') + '?' + q, timeout=120) as r:
        d = json.load(r)
    (RAW.parent / 'hisrio_contratacoes_rio.geojson').write_text(json.dumps(d), encoding='utf-8')
    return d['features']


if __name__ == '__main__':
    print(len(fetch_contratacoes()), 'contratacoes salvas')
    f = fetch()
    print(len(f), 'poligonos salvos em', RAW, RAW.stat().st_size // 1024, 'KB')
