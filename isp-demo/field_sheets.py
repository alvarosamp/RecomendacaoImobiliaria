"""Etapa 1 · folhas de comparação lado a lado para a checagem remota (Esri Wayback).

Para cada ponto do roteiro baixa o recorte de duas versões datadas do Esri World Imagery (visão vertical, mesmo
ângulo nas duas) e monta um par ANTES | DEPOIS com a célula de 200 m desenhada. Lê só o `roteiro.csv`
(nunca o gabarito, para a checagem continuar cega) e grava em data/field/<cidade>/folhas/:
  <ponto>.png  par de imagens
  index.html   página única com todos os pontos, para olhar e anotar S / N / ?

Atenção: as versões do Wayback são datas de PUBLICAÇÃO. A imagem de um lugar só muda quando a Esri troca a cena;
a data de captura real da cena pode ser anterior. Use como evidência visual, não como prova de data.

    ISP_CACHE_DIR=D:/isp-data python field_sheets.py --city vitoria nova-iguacu [--before 2021-08-11] [--after latest]
"""
import argparse
import csv
import io
import json
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
CACHE = (Path(os.environ['ISP_CACHE_DIR']) if os.environ.get('ISP_CACHE_DIR') else ROOT / 'data') / 'wayback-cache'
CONFIG = 'https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json'
TILE = 'https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/{rel}/{z}/{y}/{x}'
Z = 18                      # ~0,56 m/pixel em lat -20
VIEW_M = 400                # janela mostrada: 400 m; a célula de 200 m fica desenhada no centro
CELL_M = 200
_session = requests.Session()
import threading
LOW = {}                    # ponto -> ANTES usou resolução menor
_tl = threading.local()       # _tl.deg = True quando algum tile caiu para resolução menor (por thread)


def releases():
    path = CACHE / 'waybackconfig.json'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_session.get(CONFIG, timeout=60).content)
    data = json.loads(path.read_text(encoding='utf-8'))
    return sorted((re.search(r'\d{4}-\d\d-\d\d', v['itemTitle']).group(), k) for k, v in data.items())


def pick(date, rels):
    """Versão mais próxima de `date` (ou a mais recente se date == 'latest')."""
    if date == 'latest':
        return rels[-1]
    return min(rels, key=lambda r: abs(int(r[0].replace('-', '')) - int(date.replace('-', ''))))


def tile_xy(lat, lng, z):
    n = 2 ** z
    x = (lng + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def fetch_tile(rel, z, x, y):
    path = CACHE / str(rel) / str(z) / str(x) / f'{y}.jpg'
    if path.exists():
        return Image.open(path).convert('RGB')
    import time
    for attempt in range(5):                      # o servidor às vezes derruba a conexão: tenta de novo com pausa
        try:
            r = _session.get(TILE.format(rel=rel, z=z, x=x, y=y), timeout=60)
            break
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
    else:
        return Image.new('RGB', (256, 256), (60, 60, 60))
    if r.status_code == 404:
        # o Wayback pode não ter alta resolução (z18) naquela data/lugar: usa o tile pai (z-1, ~1,1 m/px) da MESMA versão, ampliado
        try:
            pr = _session.get(TILE.format(rel=rel, z=z - 1, x=x // 2, y=y // 2), timeout=60)
        except requests.RequestException:
            return Image.new('RGB', (256, 256), (60, 60, 60))
        if pr.status_code == 200 and pr.headers.get('content-type', '').startswith('image'):
            parent = Image.open(io.BytesIO(pr.content)).convert('RGB')
            qx, qy = (x % 2) * 128, (y % 2) * 128
            _tl.deg = True
            return parent.crop((qx, qy, qx + 128, qy + 128)).resize((256, 256), Image.LANCZOS)
        return Image.new('RGB', (256, 256), (60, 60, 60))
    if r.status_code != 200 or not r.headers.get('content-type', '').startswith('image'):
        return Image.new('RGB', (256, 256), (60, 60, 60))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    return Image.open(io.BytesIO(r.content)).convert('RGB')


def crop(rel, lat, lng):
    """Recorte VIEW_M × VIEW_M m centrado no ponto, devolvido com o tamanho em pixels da célula."""
    mpp = 156543.03392 * math.cos(math.radians(lat)) / 2 ** Z
    half = VIEW_M / 2 / mpp
    fx, fy = tile_xy(lat, lng, Z)
    x0, x1, y0, y1 = int(math.floor(fx - half / 256)), int(math.floor(fx + half / 256)), int(math.floor(fy - half / 256)), int(math.floor(fy + half / 256))
    canvas = Image.new('RGB', ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256))
    for ty in range(y0, y1 + 1):
        for tx in range(x0, x1 + 1):
            canvas.paste(fetch_tile(rel, Z, tx, ty), ((tx - x0) * 256, (ty - y0) * 256))
    cx, cy = (fx - x0) * 256, (fy - y0) * 256
    img = canvas.crop((round(cx - half), round(cy - half), round(cx + half), round(cy + half))).resize((512, 512), Image.LANCZOS)
    box = CELL_M / VIEW_M * 512
    d = ImageDraw.Draw(img)
    d.rectangle((256 - box / 2, 256 - box / 2, 256 + box / 2, 256 + box / 2), outline=(255, 255, 0), width=2)
    return img


def pair(point, rel_a, rel_b):
    lat, lng = float(point['lat']), float(point['lng'])
    _tl.deg = False
    a = crop(rel_a[1], lat, lng)
    low_a = _tl.deg
    LOW[point['ponto']] = low_a
    b = crop(rel_b[1], lat, lng)
    out = Image.new('RGB', (1034, 540), (20, 20, 20))
    out.paste(a, (0, 28))
    out.paste(b, (522, 28))
    d = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype('arial.ttf', 16)
    except OSError:
        font = ImageFont.load_default()
    d.text((6, 5), f"{point['ponto']}  ANTES (Wayback {rel_a[0]}){' - resolucao menor' if low_a else ''}", fill=(255, 255, 255), font=font)
    d.text((528, 5), f"DEPOIS (Wayback {rel_b[0]})", fill=(255, 255, 255), font=font)
    return out


def build(city, before, after):
    rels = releases()
    ra, rb = pick(before, rels), pick(after, rels)
    folder = ROOT / 'data/field' / city / 'folhas'
    folder.mkdir(parents=True, exist_ok=True)
    with open(ROOT / 'data/field' / city / 'roteiro.csv', encoding='utf-8-sig', newline='') as f:
        points = list(csv.DictReader(f, delimiter=';'))

    def one(p):
        pair(p, ra, rb).save(folder / f"{p['ponto']}.png")
        return p['ponto']

    with ThreadPoolExecutor(4) as ex:
        done = list(ex.map(one, points))
    (folder / 'degradadas.txt').write_text('\n'.join(p for p in done if LOW.get(p)), encoding='utf-8')
    rows = ''.join(f"<section><img src='{p}.png' loading='lazy'><p><b>{p}</b> — anotar no roteiro.csv: S / N / ?</p></section>" for p in done)
    (folder / 'index.html').write_text(
        f"<!doctype html><meta charset='utf-8'><title>{city} · checagem remota</title>"
        "<style>body{background:#111;color:#eee;font:15px sans-serif;margin:16px}section{margin:0 0 22px}img{max-width:100%}</style>"
        f"<h2>{city}: ANTES {ra[0]} × DEPOIS {rb[0]} (Esri Wayback). Quadrado amarelo = célula de 200 m.</h2>{rows}", encoding='utf-8')
    return folder, ra, rb, len(done)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--city', nargs='+', required=True)
    parser.add_argument('--before', default='2021-08-11')
    parser.add_argument('--after', default='latest')
    args = parser.parse_args()
    for city in args.city:
        folder, ra, rb, n = build(city, args.before, args.after)
        print(f'{city}: {n} pares ({ra[0]} × {rb[0]}) em {folder}')


if __name__ == '__main__':
    main()
