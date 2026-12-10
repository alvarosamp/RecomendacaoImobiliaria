"""Etapa 2 · recomendação por célula: onde há crescimento real (satélite) E demanda nova, no contexto da concorrência do município.

Regra EXPLÍCITA e sem pesos inventados. Prioridade por célula de 200 m:
  P1  óptico alta (satélite + edificações acima do Censo 2022)
  P2  óptico média, OU radar forte numa célula com edificações acima do Censo (dois sinais independentes de casa nova)
  P3  óptico baixa, OU radar forte sem excesso de edificações (só um sinal fraco)
Dentro da prioridade ordena por endereços novos estimados = edificações - endereços do Censo 2022 (corrigidos pelo fator de cobertura).
Concorrência (Anatel, banda larga fixa) existe só por MUNICÍPIO: entra como contexto, não como pontuação por célula.
NÃO há rede nem clientes da Sintercom no ES: sem distância à rede/CTO, a lista diz onde há demanda nova, não onde a rede alcança.

    python recommend.py [cidades...]    -> data/recommend/<cidade>.json
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
ANATEL = Path('D:/isp-data/anatel/anatel_es_rj_pb_2025_2026.csv')
SPEED = ROOT / 'data' / 'speed' / 'ookla_fixed_es_2026q3.csv'
CITIES = ['vitoria', 'vila-velha', 'serra', 'cariacica', 'guarapari', 'viana']
OUT = ROOT / 'data' / 'recommend'


def excess(bldg, census, factor):
    """Endereços novos estimados: edificações acima do esperado pelo Censo. Só conta com >= 3 edificações."""
    if bldg < 3 or census is None:
        return 0.0
    exp = census * factor
    return max(0.0, bldg - exp)


def has_excess(bldg, census, factor):
    if bldg < 3 or census is None:
        return False
    exp = census * factor
    return bldg - exp >= max(3, .2 * exp)


def tier(c):
    """c: dict(optico, radar, bldg, census, factor)."""
    o = c.get('optico')
    if o == 'alta':
        return 'P1'
    if o == 'media':
        return 'P2'
    if o == 'baixa':
        return 'P3'
    if c.get('radar'):
        return 'P2' if has_excess(c['bldg'], c['census'], c['factor']) else 'P3'
    return None


def load_speed():
    """Ookla Open Data (testes de velocidade de banda larga FIXA, tiles de ~610 m). Mede a internet que já existe no lugar, de qualquer operadora."""
    if not SPEED.exists():
        return None
    with open(SPEED, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter=';'))
    return dict(lat=np.array([float(r['lat']) for r in rows]), lng=np.array([float(r['lng']) for r in rows]),
                down=np.array([float(r['down_mbps']) for r in rows]), up=np.array([float(r['up_mbps']) for r in rows]),
                lat_ms=np.array([float(r['avg_lat_ms']) for r in rows]), tests=np.array([int(r['tests']) for r in rows]))


def speed_at(sp, lat, lng):
    """Tile Ookla que contém o ponto (centro do tile a no máximo ~330 m em cada eixo). None se não há testes ali."""
    if sp is None:
        return None
    dy = np.abs(sp['lat'] - lat) * 111320
    dx = np.abs(sp['lng'] - lng) * 111320 * np.cos(np.radians(lat))
    ok = np.where((dx <= 330) & (dy <= 330))[0]
    if not len(ok):
        return None
    j = ok[np.argmin(dx[ok] + dy[ok])]
    return dict(down_mbps=float(sp['down'][j]), up_mbps=float(sp['up'][j]), latencia_ms=int(sp['lat_ms'][j]), testes=int(sp['tests'][j]))


def competition(ibge):
    """Contexto Anatel do município no último mês disponível. Devolve None se a base não existe aqui."""
    if not ANATEL.exists():
        return None
    by = defaultdict(lambda: defaultdict(int))
    with open(ANATEL, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f, delimiter=';'):
            if r['Código IBGE'] == ibge:
                by[(int(r['Ano']), int(r['Mês']))][(r['Empresa'], r['Tecnologia'])] += int(r['Acessos'] or 0)
    if not by:
        return None
    months = sorted(by)
    last, first = months[-1], months[0]

    def agg(m):
        emp, tec = defaultdict(int), defaultdict(int)
        for (e, t), a in by[m].items():
            emp[e] += a
            tec[t] += a
        return emp, tec
    emp, tec = agg(last)
    emp0, _ = agg(first)
    tot, tot0 = sum(emp.values()), sum(emp0.values())
    top = sorted(emp.items(), key=lambda x: -x[1])[:5]
    hhi = round(sum((a / tot * 100) ** 2 for a in emp.values())) if tot else None
    ftth = tec.get('FTTH', 0)
    return dict(mes=f'{last[0]}-{last[1]:02d}', mes_inicial=f'{first[0]}-{first[1]:02d}', acessos=tot, acessos_inicial=tot0,
                provedores=len([a for a in emp.values() if a > 0]), hhi=hhi, ftth_pct=round(100 * ftth / tot, 1) if tot else None,
                principais=[dict(empresa=e, acessos=a, share_pct=round(100 * a / tot, 1)) for e, a in top],
                sintercom_presente=any('sintercom' in e.lower() for e in emp))


def run(city):
    cities = json.load(open(ROOT / 'data' / 'sintercom_cities.json', encoding='utf-8'))['cities']
    ibge = next(c['ibge'] for c in cities if c['id'] == city)
    g = json.load(open(ROOT / 'data' / 'growth' / f'{city}.json', encoding='utf-8'))
    r = json.load(open(ROOT / 'data' / 'radar' / f'{city}.json', encoding='utf-8'))
    st = np.load(ROOT / 'data' / 'growth-stats' / f'{city}.npz')
    factor = g['meta']['census']['coverage_factor']
    info = {(int(a), int(b)): (int(bl), int(ce)) for a, b, bl, ce in zip(st['ix'], st['iy'], st['bldg'], st['census'])}
    cells = {}
    for c in g['cells']:
        cells[(c['ix'], c['iy'])] = dict(ix=c['ix'], iy=c['iy'], lat=c['lat'], lng=c['lng'], optico=c['confianca'], radar=False,
                                         bldg=c['edificacoes'], census=c['censo_2022'], evid=c['evidencias'])
    for q in r['fila']:
        k = (q['ix'], q['iy'])
        if k in cells:
            cells[k]['radar'] = True
            continue
        bl, ce = info.get(k, (0, None))
        cells[k] = dict(ix=q['ix'], iy=q['iy'], lat=q['lat'], lng=q['lng'], optico=None, radar=True, bldg=bl, census=ce,
                        evid=[f"Radar: salto VV +{q['vv_salto_db']} dB (baixa confiança)"])
    sp = load_speed()
    out = []
    for c in cells.values():
        c['factor'] = factor
        t = tier(c)
        if t:
            sinais = [s for s, ok in (('óptico', c['optico'] is not None), ('radar', c['radar']),
                                      ('edificações acima do Censo', has_excess(c['bldg'], c['census'], factor))) if ok]
            out.append(dict(ix=c['ix'], iy=c['iy'], lat=c['lat'], lng=c['lng'], prioridade=t, sinais=sinais,
                            optico=c['optico'], radar=c['radar'], edificacoes=c['bldg'], censo_2022=c['census'],
                            novos_enderecos_est=round(excess(c['bldg'], c['census'], factor), 1), internet_atual=speed_at(sp, c['lat'], c['lng']),
                            evidencias=c['evid']))
    out.sort(key=lambda x: (x['prioridade'], -x['novos_enderecos_est']))
    n = {p: sum(1 for x in out if x['prioridade'] == p) for p in ('P1', 'P2', 'P3')}
    novos = {p: round(sum(x['novos_enderecos_est'] for x in out if x['prioridade'] == p)) for p in n}
    com = [x['internet_atual'] for x in out if x['internet_atual']]
    p1p2 = [x for x in out if x['prioridade'] in ('P1', 'P2')]
    vel = dict(fonte='Ookla Open Data, banda larga fixa, 2026 T3 (tiles de ~610 m)', celulas_com_teste_pct=round(100 * len(com) / max(1, len(out)), 1),
               mediana_down_mbps=round(float(np.median([c['down_mbps'] for c in com])), 1) if com else None,
               p1p2_sem_teste_pct=round(100 * sum(1 for x in p1p2 if not x['internet_atual']) / max(1, len(p1p2)), 1),
               p1p2_abaixo_100mbps_pct=round(100 * sum(1 for x in p1p2 if x['internet_atual'] and x['internet_atual']['down_mbps'] < 100) / max(1, len(p1p2)), 1))
    res = dict(meta=dict(city=city, name=g['meta']['name'], ibge=ibge, regra=__doc__.split('Regra')[1].split('    python')[0].strip(),
                         validacao='Óptico: amostras do ES com rótulos de IA (não campo). Prioridades não foram validadas contra venda ou instalação.',
                         limitacoes=['Sem rede nem clientes da Sintercom no ES: não há distância à rede.',
                                     'Concorrência só por município (Anatel); não existe por célula em dados públicos.',
                                     'Radar sozinho erra ~1 em 5 células sem obra.']),
               resumo=dict(celulas=n, novos_enderecos_est=novos), concorrencia=competition(ibge), velocidade=vel, celulas=out)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f'{city}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    comp = res['concorrencia']
    print(f"{city}: vel mediana {vel['mediana_down_mbps']} Mbps, P1/P2 sem teste {vel['p1p2_sem_teste_pct']}%, <100 Mbps {vel['p1p2_abaixo_100mbps_pct']}% | P1 {n['P1']} P2 {n['P2']} P3 {n['P3']} | novos end. est. {novos} | concorrência: "
          + (f"{comp['provedores']} provedores, HHI {comp['hhi']}, FTTH {comp['ftth_pct']}%" if comp else 'sem Anatel'))


if __name__ == '__main__':
    for c in (sys.argv[1:] or CITIES):
        run(c)
