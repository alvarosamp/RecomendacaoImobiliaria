"""Estabelecimentos ativos de logistica e industria (Receita Federal, CNPJ aberto).

Baixa um ``EstabelecimentosN.zip`` por vez (curl retomavel), le em fluxo, apaga, e filtra o
municipio pelo codigo SIAFI da Receita (Pouso Alegre = 5049), situacao ativa
(02) e CNAE de logistica/armazenagem ou industria, e grava um CSV pequeno.

Geocodificacao: a Receita nao traz coordenadas. O endereco e casado com o nome
da rua no OpenStreetMap (mesma base de ``cep_neighborhoods``); a posicao e a
LINHA da rua, nao o lote. Por isso a confirmacao de galpao fica em
"CNPJ de logistica/industria na rua que toca o galpao", e nao em ponto exato.
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

from .warehouse_detection import cnae_kind

WEBDAV = "https://arquivos.receitafederal.gov.br/public.php/webdav"
SHARE_TOKEN = "YggdBLfdninEJX9"  # compartilhamento publico da Receita (dados abertos)
POUSO_ALEGRE_SIAFI = "5049"
ACTIVE = "02"
# Layout do arquivo de estabelecimentos (dicionario de dados da Receita).
COL = dict(cnpj_basico=0, cnpj_ordem=1, cnpj_dv=2, nome_fantasia=4, situacao=5, inicio=10,
           cnae=11, tipo_logradouro=13, logradouro=14, numero=15, bairro=17, cep=18, uf=19, municipio=20)


def filter_rows(lines, municipio: str = POUSO_ALEGRE_SIAFI):
    """Filtra linhas (listas ja separadas por ';') de estabelecimentos."""
    for row in lines:
        if len(row) <= COL["municipio"] or row[COL["municipio"]] != municipio or row[COL["situacao"]] != ACTIVE:
            continue
        kind = cnae_kind(row[COL["cnae"]])
        if not kind:
            continue
        yield {
            "cnpj": row[0] + row[1] + row[2], "nome_fantasia": row[COL["nome_fantasia"]], "cnae": row[COL["cnae"]],
            "tipo": kind, "inicio_atividade": row[COL["inicio"]],
            "logradouro": f"{row[COL['tipo_logradouro']]} {row[COL['logradouro']]}".strip(),
            "numero": row[COL["numero"]], "bairro": row[COL["bairro"]], "cep": row[COL["cep"]],
        }


def _download(url: str, dest: Path, progress=print) -> Path:
    import subprocess

    for attempt in range(8):
        done = subprocess.run(["curl", "-sS", "-f", "-C", "-", "--retry", "5", "--retry-all-errors", "-u", f"{SHARE_TOKEN}:",
                               "-o", str(dest), url]).returncode == 0
        if done:
            return dest
        progress(f"    tentativa {attempt + 1} falhou; retomando...")
    raise RuntimeError(f"Falha ao baixar {url}")


def read_zip(path: Path, municipio: str = POUSO_ALEGRE_SIAFI) -> list[dict]:
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as raw:
        text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
        return list(filter_rows(csv.reader(text, delimiter=";", quotechar='"'), municipio))


def collect(release: str, output_csv: str | Path = "data/processed/cnpj_logistica_industria.csv",
            parts=range(10), work_dir: str | Path = "data/cache/cnpj", progress=print) -> int:
    out = Path(output_csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for part in parts:
        url = f"{WEBDAV}/{release}/Estabelecimentos{part}.zip"
        progress(f"  Estabelecimentos{part}.zip ...")
        work = Path(work_dir)
        work.mkdir(parents=True, exist_ok=True)
        local = _download(url, work / f"Estabelecimentos{part}.zip", progress)
        found = read_zip(local)
        local.unlink()
        progress(f"    {len(found)} estabelecimentos")
        rows.extend(found)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["cnpj"])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


# ---------------------------------------------------------------------------
# Geocodificacao por rua (OSM) e confirmacao dos galpoes
# ---------------------------------------------------------------------------

def match_streets(cnpj_rows: list[dict], streets: list[dict]) -> list[dict]:
    """Associa cada CNPJ as linhas OSM da rua de mesmo nome (normalizado)."""
    from .cep_neighborhoods import core_name

    by_name: dict[str, list] = {}
    for street in streets:
        by_name.setdefault(core_name(street["name"]), []).append(street["coords"])
    out = []
    for row in cnpj_rows:
        lines = by_name.get(core_name(row["logradouro"]))
        if lines:
            out.append({**row, "lines": lines})
    return out


# CNAEs que raramente ocupam galpao (transportador autonomo, padaria, confeccao,
# grafica, manutencao/instalacao): ficam no CSV, mas nao confirmam galpao.
NOT_WAREHOUSE_CNAE = ("4930", "1091", "1412", "1413", "1813", "3314", "3321", "3299")


def confirms_warehouse(cnae: str) -> bool:
    return not "".join(ch for ch in str(cnae) if ch.isdigit()).startswith(NOT_WAREHOUSE_CNAE)


CONFIRM_SQL = """
CREATE TABLE IF NOT EXISTS geo.cnpj_streets (
    cnpj TEXT NOT NULL, tipo TEXT NOT NULL, cnae TEXT, nome TEXT, logradouro TEXT,
    geom geometry(MultiLineString, 4326) NOT NULL
);
ALTER TABLE geo.warehouse_footprints ADD COLUMN IF NOT EXISTS cnae_match TEXT;
ALTER TABLE geo.warehouse_footprints ADD COLUMN IF NOT EXISTS cnpj_evidence JSONB;
"""


def confirm_warehouses(cnpj_csv: str | Path = "data/processed/cnpj_logistica_industria.csv",
                       radius_m: float = 60.0, settings=None) -> dict:
    """Grava as ruas dos CNPJs e eleva a confianca dos galpoes novos tocados por elas.

    Regra (a mesma de ``confidence_of``): novo + duas bases de pegada + CNPJ = alta;
    novo + uma base + CNPJ = media. A evidencia guarda os CNPJs da rua.
    """
    import json

    from sqlalchemy import text

    from .cep_neighborhoods import fetch_streets
    from .config import load_settings
    from .db import db_engine

    settings = settings or load_settings()
    with open(cnpj_csv, encoding="utf-8") as fh:
        rows = [row for row in csv.DictReader(fh) if confirms_warehouse(row["cnae"])]
    streets, _ = fetch_streets("Pouso Alegre")
    matched = match_streets(rows, streets)
    with db_engine(settings) as engine, engine.begin() as conn:
        conn.execute(text(CONFIRM_SQL))
        conn.execute(text("TRUNCATE geo.cnpj_streets"))
        for row in matched:
            wkt = "MULTILINESTRING(" + ",".join("(" + ",".join(f"{x} {y}" for x, y in line) + ")" for line in row["lines"]) + ")"
            conn.execute(text("INSERT INTO geo.cnpj_streets VALUES (:c, :t, :cnae, :n, :l, ST_GeomFromText(:w, 4326))"),
                         {"c": row["cnpj"], "t": row["tipo"], "cnae": row["cnae"], "n": row["nome_fantasia"],
                          "l": row["logradouro"], "w": wkt})
        # Idempotente: desfaz a confirmacao anterior antes de aplicar a nova.
        conn.execute(text("""
            UPDATE geo.warehouse_footprints SET cnae_match = NULL, cnpj_evidence = NULL,
              evidence = (SELECT coalesce(jsonb_agg(e), '[]'::jsonb) FROM jsonb_array_elements(evidence) e
                          WHERE e::text NOT LIKE '%CNPJ%'),
              confidence = CASE WHEN status <> 'novo' THEN confidence
                                WHEN cardinality(sources) >= 2 THEN 'media' ELSE 'baixa' END"""))
        hits = conn.execute(text("""
            WITH m AS (
              SELECT w.id, (array_agg(c.tipo ORDER BY c.tipo))[1] AS tipo, count(DISTINCT c.cnpj) AS n,
                     jsonb_agg(DISTINCT jsonb_build_object('cnpj', c.cnpj, 'cnae', c.cnae, 'nome', c.nome, 'rua', c.logradouro)) AS ev
              FROM geo.warehouse_footprints w JOIN geo.cnpj_streets c
                ON ST_DWithin(w.geom::geography, c.geom::geography, :r)
              WHERE w.status = 'novo' GROUP BY w.id)
            UPDATE geo.warehouse_footprints w SET cnae_match = m.tipo, cnpj_evidence = m.ev,
              confidence = CASE WHEN cardinality(w.sources) >= 2 THEN 'alta' ELSE 'media' END,
              evidence = w.evidence || to_jsonb(ARRAY[m.n || ' CNPJ(s) ativo(s) de ' || m.tipo || ' na rua do galpao (Receita Federal, nov/2026; posicao pela rua, nao pelo lote: confirma uso, nao a empresa do galpao)'])
            FROM m WHERE w.id = m.id RETURNING w.id"""), {"r": radius_m}).fetchall()
    return {"cnpjs": len(rows), "cnpjs_na_rua_osm": len(matched), "galpoes_confirmados": len(hits)}
