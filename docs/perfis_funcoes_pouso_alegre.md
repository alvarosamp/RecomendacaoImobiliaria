# Urbia — Pouso Alegre (MG): perfis × funções, galpões e plantas baixas

Legenda: **R** = dado medido ou oficial · **D** = declarado pelo usuário (sem verificação) · **E** = estimativa ou heurística · **L** = lacuna.

## 1. Matriz perfil × função

Os seis perfis só selecionam a interface (`frontend/src/config/workspaces.js`) e não controlam o acesso. O acesso usa owner, editor e viewer por organização, mais admin. O motor de todos os perfis é `decision_cases.evaluate_case`.

| Perfil | Função | Fonte | Status | Fonte e confiança na resposta | Testes |
|---|---|---|---|---|---|
| Incorpora | Comparar propostas, fluxo de caixa, VPL e ROI (`decision_cases.py:160`, `financial_study.py`) | Premissas do usuário | D (cálculo correto) | nota e data da fonte; sem confiança | test_financial_study, test_decision_cases |
| Incorpora | Contexto legal do lote | Plano Diretor | R parcial / L sem verificação espacial | status + lacunas | test_legal_audit, test_plan_director |
| Incorpora/Obras | Concept Studio `/concept/analyze` | Constantes (CUB 2850, fatores de venda) | **E sem procedência** | rótulo "heurístico" aparece só na UI | test_concept (não confere aritmética) |
| Obras | Plano de investigação técnica | Evidências declaradas | D | origem; sem confiança | test_technical_study |
| Obras | Relevo: declividade (mediana, p90, fração >30%), HAND-proxy | Copernicus GLO-30 (DSM) | R com viés (DSM infla em área verticalizada) | fonte; confiança a adicionar | test_terrain_collectors |
| Obras/Governo | Suscetibilidade a alagamento e deslizamento | Sentinel-1/DEM (modelo) + carta SGB/CPRM | E (modelo) / R (carta) | separado por perigo | test_risk_susceptibility |
| Invest | Compra e revenda em 3 cenários | Declarado | D; ROI não anualizado (avisado) | nota e data | test_decision_cases |
| Invest | Score de regiões `/scores` | OSM, satélite, Censo, zoneamento | R + E (pesos calibrados) | `explain.confidence`, validation_status | test_scoring* |
| Invest | Preço `/predict` | LightGBM ou fallback | **E**; fallback com R$/m² fixo | data_quality inferido pelo nome do arquivo | só fallback |
| Mercado | Mediana de comparáveis | Comparáveis digitados | D | origem por comparável | test_decision_cases |
| Mercado | `/market/compare` | Anúncios (não transações) | R (oferta) | escopo, n ≥ 5 | test_market_provenance |
| Mercado | Leads BANT | Formulário | E (pontos fixos) | explicação por item | test_leads |
| Negócios | Comparar pontos | População H3 + POIs do OSM + visita | R parcial + D | timestamp; sem confiança | test_business_study |
| Negócios / Logística | **Galpões novos** (`warehouse_detection.py`, novo) | Pegadas MS e OSM + Sentinel-2 + CNAE opcional | R (pegada e área em m²) + E (status) | confiança alta/média/baixa e evidência por galpão | test_warehouse_detection (6) |
| Governo | Diagnóstico de escolas e saúde | geo.features + Censo 2022 + CNES | R (contagem) + E (score) | fontes; sem confiança | test_public_services* |
| Governo | Agenda de vistorias | idem | R parcial | sim | test_decision_cases |

Lacunas gerais: os perfis não controlam o acesso; a capacidade escolar (vagas) não entra no cálculo; os casos não trazem intervalo de confiança; não há teste do `/predict` com o modelo real.

## 2. Falhas de cálculo e de procedência

Corrigido nesta rodada:
- `decision.py:68`: os limiares de prioridade eram lidos de `config/` relativo ao diretório de execução. Fora da raiz, o código usava 70/50 em silêncio em vez dos valores calibrados. Agora o caminho é absoluto.

- Concept Studio: a venda dos cenários não é mais o custo × constante (o ROI era circular); o piso de margem de +5% foi removido; o risco é aplicado uma única vez; cada número traz a procedência e a confiança.

Corrigido na rodada seguinte:
- `/predict`: a faixa de preço vem do erro de holdout do treino; sem esse registro, aparece marcada como "ILUSTRATIVA". "Dados reais" só vale para anúncios de `market.listings`; um CSV avulso vira "não verificado". O fallback não tem mais o bônus geográfico sem fonte e aparece como "sem fonte, confiança baixa".
- Negócios: o alerta legal usa a zona do PDPA da célula (uso comercial).
- Falhas de fonte (indicadores territoriais, diagnóstico de equipamentos) entram nas lacunas do caso e marcam o resultado como parcial.
- Incorpora: a conclusão compara o resultado base (lucro), não o custo, e avisa quando a margem aponta o contrário.
- Serviços públicos: a oferta é medida por 1.000 habitantes e comparada à mediana do município; os cortes 70/40 aparecem como convenção de triagem.
- O fluxo de caixa ganhou `peak_cumulative_deficit`, e o rótulo passou a "déficit acumulado máximo".

Acesso: o perfil é escolha de interface que o próprio usuário troca; a autorização real é por equipe (owner/editor/viewer, viewer não edita, coberto em `test_land_projects`). Pendente: teste do `/predict` com um modelo LightGBM real.

## 3. Relevo e risco em Pouso Alegre × carta SGB/CPRM (executado em 17/11/2026)

**Execução:** banco existente com o `013` aplicado à mão → `fetch-boundary`, `build-grid` (711 células H3 res. 8) → `sync-official-susceptibility` (3.922 feições SGB) → `collect-dem-slope` (GLO-30) → `collect-sentinel1-water` → `sync-hydrology` (1.569 feições OSM) → `import-risk-inputs` ×2 → `calculate-risk-signals`.

**Regra de comparação:** a classe oficial de cada célula é Alta se a mancha Alta cobre ≥10% da célula; senão Média se cobre ≥10%; senão Baixa. A Inundação do SGB foi comparada com o alagamento do modelo. "Positivo" = médio ou alto.

**Corrigido durante a validação:**
1. `calculate_risk_signals` partia de `geo.features`; sem `build-features`, calculava 0 células. Agora parte de `geo.grid_h3`.
2. O SAR seco (taxa ~2%) entrava como componente 0 com peso 0,35 e derrubava o escore de fundos de vale. Agora só entra no escore com água ≥5% das passagens (saturando em 20%); abaixo disso conta só na confiança. Ganhou um teste.

| Perigo | Versão | Acerto (3 classes) | Precisão | Recall | VP / FP / FN / VN |
|---|---|---|---|---|---|
| Inundação | sem drenagem | 50,8% | 100% | 7,7% | 27 / 0 / 323 / 361 |
| Inundação | + drenagem | 50,6% | 97,3% | 20,6% | 72 / 2 / 278 / 359 |
| Inundação | + correção do SAR | 52,5% | 81,4% | 51,1% | 179 / 41 / 171 / 320 |
| Inundação | + fração de várzea por pixel (`lowland_share`) | **60,8%** | **95,7%** | **50,6%** | 177 / 8 / 173 / 353 |
| Deslizamento | final | 40,5% | 98,1% | 27,3% | 155 / 3 / 412 / 141 |

Deslizamento, linhas = SGB, colunas = modelo (baixo/médio/alto): Baixa 141/2/1 · Média 412/79/7 · Alta 0/1/68. **A classe Alta bate em 68 de 69 células.** O erro está quase todo na Média do SGB.

**5 exemplos por erro e motivo provável** (tabelas completas em `docs/validacao_sgb_pouso_alegre.md`):
- **FN de inundação** (SGB Alta, modelo baixo): 88a8acb02bfffff, 88a8acb18dfffff, 88a8aca18bfffff, 88a8acaa99fffff, 88a8aca813fffff. Mediana de declividade 8–14%, altura relativa 5–11 m, drenagem a 100–370 m. **Motivo: escala.** A várzea é uma faixa estreita dentro de uma célula de 0,76 km², e a mediana da célula descreve a encosta. Correção: usar a fração da célula com HAND < 2 m, calculada por pixel no coletor de relevo.
- **FP de inundação** (SGB Baixa, modelo médio): 88a8aca1a3fffff, 88a8aca11dfffff, 88a8acb189fffff, 88a8acba35fffff, 88a8acb0e1fffff. Drenagem a 6–200 m e altura relativa 2–15 m. **Motivo:** qualquer curso d'água do OSM, mesmo um córrego encaixado, conta como "perto da drenagem", e o SGB não mapeia inundação ali. Correção: ponderar pela ordem do rio ou pela área de contribuição.
- **FN de deslizamento** (SGB Média, modelo baixo): 88a8acb1b9fffff, 88a8aca185fffff, 88a8acb06bfffff, 88a8acb565fffff, 88a8acb1c3fffff. p90 de 18–27% e apenas 1–6% da célula acima de 30%. **Motivo:** a Média do SGB considera geologia, solo e forma de encosta, que o DEM não vê, e a escala `(p90−10)/35` é conservadora. Correção: calibrar a escala contra a carta (com validação cruzada espacial) ou incorporar a litologia do SGB.
- **FP de deslizamento** (só 3): 88a8acaf0dfffff, 88a8acaf67fffff, 88a8acaf63fffff, todas perto de -22,12 / -45,93. Altura relativa < 2 m (fundo de vale), mas p90 de 28–43%. **Motivo provável: DSM.** Bordas de prédios, árvores ou aterros (eixo da BR-381) no GLO-30 viram "declividade". Correção: testar o ANADEM (DTM) ou mascarar com as pegadas de edificações.
- **SAR:** quase nenhuma célula tem água ≥5% das passagens. Com a série atual, o SAR quase nunca confirma inundação; serve mais para medir confiança.

**Falsos negativos que sobraram (173):** vales estreitos de córrego (várzea ≈ 0%, 9 m acima do fundo e declividade de 13%, na mediana). A mata ciliar do DSM "levanta" o fundo do vale. Só um DTM (ANADEM) resolve.

**Conclusão:** o alerta é confiável quando diz "alto" (precisão de 81–98%), mas ainda perde metade da inundação e 70% do deslizamento médio. Para Obras e Governo, o produto deve mostrar a carta SGB como camada oficial e o modelo como complemento.

## 4. Galpões: método

- **Pegadas ≥ 1.000 m²:** Microsoft Global ML Building Footprints, o mesmo acervo do `ms-buildings`, lido pelo índice HTTPS público sem pyarrow, mais OSM `building=warehouse|industrial`. Pegadas que se sobrepõem em 30% ou mais são unidas e guardam as duas fontes. **A área em m² vem do polígono.**
- **Espectral:** usa a `annual_composite` de `change_detection` (data seca, 10 m). O pixel conta como telhado claro quando NDVI ≤ 0,2, o visível ≥ 0,12 e o SWIR1 ≥ 0,2. A pegada é "novo" quando o telhado ocupa ≥ 50% dela depois e ≤ 20% antes; a queda do NDVI e a alta do NDBI entram como evidência. O NDBI não decide sozinho porque a telha metálica tem NDBI perto de zero.
- **Confiança:** baixa (só espectral + 1 fonte) · média (MS e OSM concordam) · alta (+ CNPJ com CNAE de logística 49.30/52.xx ou indústria 10–33 a até 150 m).
- **Fora das pegadas:** o telhado claro novo é reportado em m² de pixel, com erro de borda de ±50%.
- **Saídas:** GeoJSON por galpão com status e evidência, um resumo JSON com a procedência das cenas e `geo.warehouse_h3` (série por H3 e alerta) com `--write-db`.

## 5. Plantas baixas e interior: recomendação

Não existe dado público de interior. A recomendação:
1. **Plantas enviadas pelo usuário (prioridade):** upload de PDF ou imagem com área declarada, ligado ao imóvel ou caso, com procedência "D". É a única forma de mostrar um interior real.
2. **Volume edificável, não planta:** a partir da pegada e dos parâmetros de Pouso Alegre (TO, CA, recuos, gabarito do zoneamento já importado), calcular a área máxima construível e uma implantação ilustrativa no lote. É mais útil para Incorpora e Invest e é verificável contra a lei.
3. **Planta "ilustrativa" gerada:** não recomendo agora. Ela pareceria um dado e induziria a erro. Se for feita, deve levar a marca d'água "ESTIMATIVA — não corresponde ao imóvel".

Não fiz protótipo: o item 2 depende do zoneamento no banco, que estava desligado.

### Resultado em Pouso Alegre, 2019 → 2024 (bbox -46,00 -22,29 -45,89 -22,19)
- 1.155 pegadas ≥ 1.000 m² (12 OSM, 1.153 MS; 10 em comum).
- **34 galpões novos, 95.092 m²**: 31.982 m² com confiança média (MS e OSM concordam) e 63.110 m² com confiança baixa. Nenhum com confiança alta, porque não houve CSV de CNAE.
- Telhado claro novo fora de pegadas: 124.400 m² (em pixel, ±50%). São candidatos a galpões ainda não mapeados.
- Ajuste feito durante a validação: sem a razão SWIR/visível ≤ 1,5, o solo exposto passava como telhado (4,1 km² falsos fora das pegadas e 135 "novos").
- Falta: inspeção visual de uma amostra (precisão) e o CSV da Receita (CNPJ, CNAE, lat, lon) para chegar à confiança alta.

### Confirmação por CNPJ (Receita Federal, publicação de nov/2026)
- `collect-cnpj --release 2026-11` encontrou 3.597 estabelecimentos ativos de logística e indústria em Pouso Alegre (SIAFI 5049).
- Desses, 1.322 contam para confirmar galpão. Ficaram fora transporte de carga (49.30: 1.510 CNPJs, quase todos autônomos), padaria, confecção, gráfica e manutenção.
- 844 desses 1.322 tiveram a rua localizada no OSM. A Receita não traz coordenadas, então a posição é a **rua**, não o lote.
- `confirm-warehouses`: **21 dos 34 galpões novos** ficam a até 60 m de uma rua com CNPJ industrial ou logístico (20 de indústria, 1 de logística). A confiança subiu de baixa para média.
- Nenhum chegou a confiança alta: os 3 galpões confirmados por MS e OSM ao mesmo tempo não têm CNPJ na rua.
- Limitação: numa avenida industrial longa (por exemplo, a Av. Prefeito Olavo Gomes de Oliveira, com 36 CNPJs), o cruzamento confirma que a região é industrial, mas não identifica a empresa do galpão.
- O resultado é idempotente: rodar de novo desfaz a confirmação anterior e aplica a nova.

## 6. "Onde construir" (Construtora)
A página inicial do perfil Construtora avalia um terreno para **qualquer tipo de obra**: residencial, comercial, uso misto ou galpão/indústria. Para cada ponto clicado, mostra:
- o semáforo do plano diretor para o uso escolhido;
- a projeção máxima no térreo (taxa de ocupação) e, fora do galpão, a área construída pelo CA básico e pelo CA máximo;
- o risco pela carta SGB e o relevo;
- o acesso. A distância à rodovia só pesa para galpão.

Os galpões novos viram uma camada opcional do mapa. A ficha do terreno sai em PDF pelo botão de impressão.

**ANADEM (terreno sem vegetação), avaliado:** `collect-dem-slope --source anadem` lê só a janela do município (leitura parcial do tile 23K, 2 GB). Contra a carta SGB, a inundação ficou praticamente igual (recall de 52,3% contra 50,6%; precisão de 94,8% contra 95,7%), e o deslizamento piorou (recall de 22% contra 27%). O padrão continua sendo o Copernicus; o ANADEM fica como opção.
