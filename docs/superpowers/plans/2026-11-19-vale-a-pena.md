# Ficha "Vale a pena?" + radar mensal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A ficha de terreno calcula a margem a partir de preços digitados pelo usuário, e um comando mensal marca as obras novas desde a leitura anterior.

**Architecture:** Função pura `viability` em `warehouse_site.py` com parâmetros em `config/viability.json`, exposta por `GET /api/warehouses/viability`. O front chama o endpoint e mostra o resultado como passo 5 da ficha. O radar grava, em colunas novas de `geo.warehouse_footprints`, a data da leitura e se a obra é nova desde a anterior. O menu do perfil Construtora é reduzido.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy/PostGIS, React/Vite, pytest.

**Spec:** `docs/superpowers/specs/2026-11-19-vale-a-pena-design.md`

## Global Constraints
- Nenhum R$ de venda que o usuário não digitou; nenhum preço de terceiros.
- Textos sem promessa de lucro nem "terreno seguro"; a ficha diz que o radar não vê casas isoladas (< ~1.000 m²).
- O produto serve a qualquer obra (residencial, comercial, misto, galpão); galpão é só um dos usos. O construtor amigo só constrói galpão: só ele valida os números de `industrial`.
- Parâmetros **por uso** em `config/viability.json` (`sellable_share`, `other_costs_share`), cada um com `validated: false` até alguém do ramo confirmar. Valores iniciais para todos os usos: área vendável 85% da construída e outros custos 12% da obra, editáveis pelo usuário. Semáforo único: verde > 20%, amarelo 10% a 20%, vermelho < 10%.
- A ficha mostra "parâmetro ainda não validado para este uso" quando `validated` for falso.
- O radar nunca é chamado de "galpões" na tela: o nome é "obras novas de grande porte (telhados a partir de ~1.000 m²)".
- Sensibilidade: margem com preço de venda 10% menor.
- Não mexer em `isp-demo/`, nem nos menus dos outros perfis. Commits só com ok do usuário.
- Comandos Python: `PYTHONPATH=src:. .venv/bin/python -m pytest -q`.

## Review Focus
- Preço de venda ou área igual a zero ou ausente: sem divisão por zero, resposta "informe os preços".
- Margem exatamente em 20% e em 10%: cair no semáforo certo (limites inclusivos no lado de baixo).
- Margem negativa: percentual negativo exibido, semáforo vermelho.
- Radar sem nenhuma leitura anterior: nada marcado como "novo desde a anterior", sem erro.
- Mesma leitura rodada duas vezes no mesmo dia: não duplicar pegadas.

---

### Task 1: Cálculo da margem

**Files:**
- Create: `config/viability.json`
- Modify: `src/recomendacao_imobiliaria/warehouse_site.py`
- Test: `tests/test_warehouse_site.py`

**Interfaces:**
- Produces: `viability(use: str, built_m2: float | None, land_brl: float | None, sale_brl_m2: float | None, cost_brl_m2: float | None, *, sellable_share: float | None = None, other_costs_share: float | None = None) -> dict` com chaves `available: bool`, `text: str` e, quando disponível, `revenue_brl`, `cost_brl`, `margin_brl`, `margin_pct`, `status` (`"sim"|"condicionado"|"nao"`), `margin_pct_if_price_drops_10`, `assumptions` (`sellable_share`, `other_costs_share`, `validated: bool`).

- [ ] **Step 1: Write failing tests** em `tests/test_warehouse_site.py`: `test_viability_margem_conhecida` (built 1000, land 500_000, sale 6000, cost 2500, padrões 0,85 e 0,12 → receita 5_100_000, custo 2_800_000 + 500_000 = 3_300_000... confira à mão: obra 2_500_000 × 1,12 = 2_800_000; margem 1_800_000; margem_pct = 1_800_000 / 5_100_000), `test_viability_sem_preco_nao_divide_por_zero` (sale None e 0 → `available False`), `test_viability_semaforo_limites` (margem 20% → "sim"? decidir: acima de 20 é "sim", igual a 20 é "condicionado"; igual a 10 é "condicionado"; abaixo de 10 "nao"), `test_viability_margem_negativa`, `test_viability_queda_de_10`, `test_viability_parametros_por_uso` (residencial e industrial leem entradas diferentes da config e `validated` é falso nos dois).
- [ ] **Step 2: Run** `pytest tests/test_warehouse_site.py -k viability -q` → FAIL (função não existe).
- [ ] **Step 3: Implement** `viability` e `config/viability.json` (`sellable_share`, `other_costs_share`, `green_above`, `yellow_from`, `note` dizendo que o semáforo é referência). Ler a config como `construction_cost` já lê `construction_cost.json`.
- [ ] **Step 4: Run** os testes → PASS.
- [ ] **Step 5: Commit** (com ok do usuário): `feat: calculo de margem da ficha`.

### Task 2: Endpoint

**Files:**
- Modify: `api/routes/warehouses.py`
- Test: `tests/test_warehouse_site.py` (função pura já coberta; aqui só o contrato)

**Interfaces:**
- Consumes: `viability` (Task 1).
- Produces: `GET /api/warehouses/viability?use&built_m2&land_brl&sale_brl_m2&cost_brl_m2&sellable_share&other_costs_share` → o dict de `viability`. Todos os parâmetros opcionais, `>= 0`, tetos altos (ex.: preços ≤ 10_000_000). Rota exige login como as demais.

- [ ] **Step 1: Test** com `fastapi.testclient` e `dependency_overrides` do usuário atual: `test_viability_endpoint_retorna_margem` e `test_viability_endpoint_rejeita_negativo` (422).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** a rota. **Step 4: Run** → PASS. **Step 5: Commit**: `feat: endpoint de viabilidade`.

### Task 3: Passo "5. Vale a pena?" na ficha

**Files:**
- Modify: `frontend/src/pages/WarehousesPage.jsx`, `frontend/src/api.js` (se precisar helper)

**Interfaces:**
- Consumes: `GET /api/warehouses/viability` (Task 2); `site.cost.brl_m2` e `site.cost.area_m2` da ficha (já existem).
- Produces: bloco "5. Vale a pena?" com 3 campos (preço do terreno em R$, preço de venda por m², custo por m² pré-preenchido com o CUB), o resultado em R$ e %, semáforo, a linha "se o preço cair 10%" e o aviso de que o radar não vê casas isoladas. Os valores digitados entram no PDF.

- [ ] **Step 1:** Implementar o bloco com chamada ao endpoint depois de 400 ms sem digitar. Sem preço de venda, mostrar "Digite o preço de venda do m² para ver a margem" e nada mais.
- [ ] **Step 2:** `cd frontend && npx vite build` → `built`.
- [ ] **Step 3:** Conferir no navegador: terreno de 2.000 m² residencial, venda 6.000, terreno 500.000 → margem aparece e muda ao editar. Sem login não é necessário: usar a API local com `DEMO_PUBLIC=1`.
- [ ] **Step 4: Commit**: `feat: passo vale a pena na ficha`.

### Task 4: Radar mensal

**Files:**
- Modify: `src/recomendacao_imobiliaria/warehouse_site.py` (SCHEMA e `import_footprints`), `src/recomendacao_imobiliaria/cli.py`
- Create: `src/recomendacao_imobiliaria/warehouse_radar.py`
- Test: `tests/test_warehouse_radar.py`

**Interfaces:**
- Produces: colunas novas em `geo.warehouse_footprints`: `observed_at DATE NOT NULL DEFAULT CURRENT_DATE` e `new_since_last BOOLEAN NOT NULL DEFAULT FALSE` (via `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`). `mark_new_since_last(previous: list[dict], current: list[dict], overlap: float = 0.3) -> list[dict]` com `dict` contendo `geometry` (shapely) e devolvendo os de `current` com `new_since_last` verdadeiro quando não sobrepõem nenhum de `previous` em mais de `overlap` da área. Comando CLI `radar-monthly` que roda `run_for_city` com o ano mais recente, compara com a leitura anterior no banco e grava.

- [ ] **Step 1: Tests:** `test_mark_new_since_last_sem_leitura_anterior` (previous vazio → nada marcado novo, sem erro), `test_mark_new_since_last_detecta_nova`, `test_mark_new_since_last_ignora_mesma_pegada`, `test_radar_nao_duplica_no_mesmo_dia` (rodar duas vezes grava uma vez; testar a função de escrita com um conjunto de pegadas em memória/transação).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** Regra de "sem leitura anterior": marcar tudo como `new_since_last = FALSE`.
- [ ] **Step 4: Run** → PASS. **Step 5: Commit**: `feat: radar mensal de obras`.

### Task 5: Radar no mapa e na ficha

**Files:**
- Modify: `api/routes/warehouses.py`, `frontend/src/pages/WarehousesPage.jsx`

**Interfaces:**
- Consumes: colunas `observed_at`, `new_since_last` (Task 4).
- Produces: `GET /api/warehouses` inclui no `summary` `radar: {observed_at, new_since_last_count, new_since_last_area_m2}`; cada feature leva `new_since_last`. O mapa destaca as marcadas e mostra "Leitura de <data>: N obras novas de grande porte desde a anterior", com a nota de que casas e prédios pequenos não aparecem.

- [ ] **Step 1: Test** `test_summary_radar_sem_leitura` (sem marcadas: contagem 0, `observed_at` presente ou null, sem erro).
- [ ] **Step 2–4:** Implementar, `vite build`, conferir no navegador. **Step 5: Commit**: `feat: radar no mapa e na ficha`.

### Task 6: Menu do perfil Construtora e docs

**Files:**
- Modify: `frontend/src/App.jsx` (lista `pages` de `construtora`), `docs/DEPLOY_ONLINE.md`, `docs/roteiro_validacao_construtor.md`

- [ ] **Step 1:** Em `PROFILE_CONFIG.construtora.pages` deixar `home`, `warehouses`, `map`, `legal`, `cases`, `teams` (e `reports` se o PDF depender dele). Conferir com o código se `cases` é adicionado automaticamente, e não repetir.
- [ ] **Step 2:** Documentar no DEPLOY_ONLINE o comando mensal (`radar-monthly`) e que o agendamento exige API e banco online; no roteiro, perguntas 9 e 10: "a margem calculada bate com a sua conta de galpão?" e "as obras novas do radar são reais?". Deixar claro no roteiro que o amigo valida só `industrial`; para residencial e comercial, procurar um segundo construtor.
- [ ] **Step 3:** `PYTHONPATH=src:. .venv/bin/python -m pytest -q` → tudo passa; `npx vite build` → `built`.
- [ ] **Step 4: Commit**: `feat: menu enxuto da construtora e docs do radar`.
