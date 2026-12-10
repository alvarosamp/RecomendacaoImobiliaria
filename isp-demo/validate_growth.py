"""Etapa 1 · validação do crescimento previsto contra dados públicos de provedores (Anatel).

A ideia: se o satélite + edificações apontam crescimento urbano, os acessos de banda larga fixa
declarados à Anatel tendem a crescer mais nesses municípios. Isso NÃO prova que o método acerta
bairro a bairro (a Anatel só publica por município), mas é um teste público, barato e repetível.

    python3 validate_growth.py --anatel Acessos_Banda_Larga_Fixa_2026.csv --uf ES,RJ \
        --growth data/growth/vitoria.json data/growth/serra.json ... [--provider "Sintercom"] [--months 12]

Sem scipy: Spearman e teste de permutação são feitos aqui, com numpy.
"""
import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np


def load_anatel(path, ufs=None, technology=None, cnpjs=None):
    """Agrega o CSV da Anatel em {(município, empresa): {(ano, mês): acessos}}.
    technology: filtra a coluna 'Tecnologia' (ex.: 'Fibra') se existir; confira o cabeçalho do seu arquivo."""
    out = defaultdict(lambda: defaultdict(int))
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f, delimiter=';'):
            if ufs and row.get('UF') not in ufs:
                continue
            if cnpjs and re.sub(r'\D', '', row.get('CNPJ') or '') not in cnpjs:
                continue
            if technology and technology.lower() not in (row.get('Tecnologia') or '').lower():
                continue
            # chave = código IBGE quando existe (o nome vem com acentos corrompidos em alguns arquivos da Anatel)
            out[(row.get('Código IBGE') or row['Município'], row['Empresa'])][(int(row['Ano']), int(row['Mês']))] += int(row['Acessos'] or 0)
    return out


def shift_month(ym, months):
    y, m = ym
    n = y * 12 + (m - 1) + months
    return n // 12, n % 12 + 1


def growth_pct(series, months=12):
    """Variação % entre o último mês da série e `months` meses antes. None se faltar algum dos dois pontos."""
    if not series:
        return None
    last = max(series)
    base = shift_month(last, -months)
    if base not in series or series[base] <= 0:
        return None
    return 100.0 * (series[last] - series[base]) / series[base]


def market_series(anatel, municipality, provider=None):
    """Série mensal do município: soma de todas as empresas, ou só as que contêm `provider` no nome."""
    total = defaultdict(int)
    for (city, company), series in anatel.items():
        if city != municipality or (provider and provider.lower() not in company.lower()):
            continue
        for ym, accesses in series.items():
            total[ym] += accesses
    return dict(total)


def _rank(values):
    values = np.asarray(values, float)
    order = values.argsort(kind='mergesort')
    ranks = np.empty(len(values))
    ranks[order] = np.arange(len(values))
    for v in np.unique(values):                      # empates recebem o posto médio
        idx = values == v
        ranks[idx] = ranks[idx].mean()
    return ranks


def spearman(x, y):
    x, y = _rank(x), _rank(y)
    if x.std() == 0 or y.std() == 0:
        return float('nan')
    return float(np.corrcoef(x, y)[0, 1])


def permutation_p(x, y, n=5000, seed=0):
    """p bilateral por permutação: com poucos municípios, p-valores paramétricos enganam."""
    rng = np.random.default_rng(seed)
    observed = abs(spearman(x, y))
    if np.isnan(observed):
        return float('nan')
    y = np.asarray(y, float)
    hits = sum(abs(spearman(x, rng.permutation(y))) >= observed for _ in range(n))
    return (hits + 1) / (n + 1)


def compare(predicted, anatel, provider=None, months=12):
    """predicted: {município: índice de crescimento previsto}. Devolve linhas + Spearman + p."""
    rows = []
    for city, index in predicted.items():
        g = growth_pct(market_series(anatel, city, provider), months)
        if index is not None and g is not None:
            rows.append({'municipio': city, 'previsto': index, f'acessos_{months}m_pct': round(g, 2)})
    xs, ys = [r['previsto'] for r in rows], [r[f'acessos_{months}m_pct'] for r in rows]
    result = {'n': len(rows), 'linhas': rows}
    if len(rows) >= 4:
        result.update(spearman=round(spearman(xs, ys), 3), p_permutacao=round(permutation_p(xs, ys), 4))
    else:
        result['aviso'] = 'menos de 4 municípios com dados: correlação não é informativa. Rode a coleta para mais municípios do estado.'
    return result


def predicted_from_growth_files(paths):
    out = {}
    for p in paths:
        d = json.loads(Path(p).read_text(encoding='utf-8'))
        out[d['meta'].get('ibge') or d['meta']['name']] = d['summary']['indice_crescimento']
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--anatel', required=True, type=Path)
    parser.add_argument('--growth', required=True, nargs='+')
    parser.add_argument('--uf')
    parser.add_argument('--provider')
    parser.add_argument('--technology')
    parser.add_argument('--cnpj', help='um ou mais CNPJs (só dígitos ou formatados), separados por vírgula; filtra o provedor pelo CNPJ')
    parser.add_argument('--months', type=int, default=12)
    args = parser.parse_args()
    anatel = load_anatel(args.anatel, set(args.uf.split(',')) if args.uf else None, args.technology,
                         {re.sub(r'\D', '', c) for c in args.cnpj.split(',')} if args.cnpj else None)
    print(json.dumps(compare(predicted_from_growth_files(args.growth), anatel, args.provider, args.months), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
