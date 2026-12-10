# Etapa 1 · validação com fontes públicas (09/12/2026)

Objetivo: achar verdade de referência (ou proxy forte) de construção nova entre ago/2021 e nov/2026 usando **só dados públicos**, e medir o pipeline de satélite contra ela. Tudo roda sem conta, chave ou senha. Nada foi enviado à prefeitura. `growth_core.py` e `data/growth/*.json` **não foram alterados** (20 testes de `test_growth` continuam passando).

Três classes de evidência, sempre separadas neste documento:

| Classe | O que é | Onde aparece |
|---|---|---|
| **Rótulo de IA** | leitura de par de imagens (Esri Wayback 2021 × 2026) por IA, 131 pontos (31 com obra) | `data/field/*/leitura_ia.csv` |
| **Proxy** | dado público que *implica* obra, mas não é a obra (contrato, status, mudança em outro produto de satélite) | Open Buildings Temporal, OSM, MCMV federal |
| **Oficial (parcial)** | cadastro de órgão público com polígono e data, de onde se deduz obra com alta probabilidade | HISRIO/Rio, MCMV Niterói |

## 1. Resumo para decisão

1. **Achamos uma verdade pública utilizável, mas só para o Rio e Niterói** (e só positivos grandes: empreendimentos MCMV/habitação de interesse social). Não existe, em dado aberto que consegui acessar, nada equivalente para Vitória ou Nova Iguaçu.
2. **O pipeline atual quase não enxerga obra grande**: nos 147 empreendimentos do Rio contratados entre 09/2021 e 06/2025 ele marca **5 (3%)**. Nos 131 pontos de IA a sensibilidade é 10% (especificidade 97%). O problema não é falta de sinal no satélite, é o critério (persistência por pixel + mínimo de 12 pixels + limiares altos).
3. **Um sinal mais simples, calculado dos mesmos compostos já em cache** (fração de pixels com queda de NDVI ≥ 0,10, recente × base), separa os empreendimentos novos dos antigos do Rio com **AUC 0,90 (IC90 0,88–0,93; n = 144 × 338)**. Aplicado aos 131 pontos de IA, o mesmo corte dá sensibilidade 53% e especificidade 77%. Ainda **abaixo dos 70/70**, e a diferença entre os dois resultados é o que ainda não sabemos explicar (obra pequena, rótulo de IA ruim, ou os dois).
4. As demais fontes testadas (Open Buildings Temporal, OSM com histórico, datas do Overture, radar) são fracas (AUC ≤ 0,67).
5. A fonte mais promissora **não consegui baixar**: o CNO da Receita (todas as obras registradas, com data de início, CEP, endereço e área). Tem metadados públicos, mas o servidor de arquivos não conectou deste IP.

## 2. Tabela de fontes

Acesso em 09/12/2026. "Sem conta" = baixei/consultei sem login, chave ou cadastro.

| Fonte | URL | Licença | Cobertura / resolução temporal | Sem conta? | Usada? | Resultado |
|---|---|---|---|---|---|---|
| **HISRIO / Data.Rio** – empreendimentos habitacionais de interesse social (LC 97/2009), camada projetos (1.986 polígonos) e camada contratações (658 polígonos com data de contratação CAIXA) | https://pgeo3.rio.rj.gov.br/arcgis/rest/services/Hosted/BD_HISRIO_CFPH_v2_PUBLICO/FeatureServer (camadas 0 e 1); catálogo https://www.data.rio | dado aberto da Prefeitura do Rio (licença não explicitada no serviço) | Rio de Janeiro; datas de enquadramento e contratação 2009–2026 | sim | **sim** | Base do teste oficial (seção 3.2). **Campos de habite-se e licença urbanística vêm 100% vazios** (0 de 1.986): só contratação/enquadramento é público. |
| **MCMV-Subsidiado (Empreendimentos)**, Ministério das Cidades, 27.474 linhas, ref. 31/10/2026 | https://www.gov.br/cidades/pt-br/acesso-a-informacao/acoes-e-programas/habitacao/programa-minha-casa-minha-vida/arquivos/view_dados_abertos_ogu_20261127.zip (1,4 MB; salvo em `D:\isp-data\validation\mcmv\`) | dado aberto federal | Brasil, por empreendimento: data de assinatura, data de término da obra, situação, endereço, CEP | sim | parcial | 354 empreendimentos nos 25 municípios; 106 com término ≥ 08/2021 ou assinatura ≥ 2021 ou ainda abertos. **Sem latitude/longitude**; só endereço/CEP (muitos "0" ou "BRASIL"). Geocodificação por Nominatim falhou nos 4 testes (rua longa ou nome não indexado). **Não virou ponto.** Serve como lista de checagem manual. |
| **Niterói SIGeo – camada MCMV** (22 polígonos com status da obra) | https://sig.niteroi.rj.gov.br/server/rest/services/Hosted/NGP_SMHRF_GESTAO_A_MCMV_PUBLICO/FeatureServer/0 | dado aberto municipal | Niterói; status atual (andamento/concluído), sem data de início | sim | sim | 5 empreendimentos "em andamento" usados como positivos (n pequeno). Pipeline: 0 de 5. |
| **Google Open Buildings 2.5D Temporal** (presença, contagem e altura, 0,5 m, anual 2016–2023) | https://sites.research.google/gr/open-buildings/temporal ; bucket `gs://open-buildings-temporal-data/v1` (listagem anônima funciona) | CC BY 4.0 ou ODbL | Brasil incluído; **termina em 2023** (não cobre 2024–26) | sim (GCS público) | sim | AUC 0,67 (0,57–0,76) em 131 pontos (presença); 0,62 (0,56–0,67) em 41 × 341 do Rio. Ver 3.5. |
| **OSM, snapshot Geofabrik 01/01/2021** (`sudeste-210101-free.shp.zip`, 1,6 GB) × edificações OSM atuais (Overture 2026-08) | https://download.geofabrik.de/south-america/brazil/sudeste/ | ODbL | ES e RJ; dois instantes (a conta com histórico interno **não** foi usada) | sim | sim | AUC 0,48 (0,39–0,57), sem sinal. Ver 3.6. |
| **Overture, datas das pegadas** | (teste anterior, `etapa1-satelite.md`) | – | sem data útil | – | já testada | AUC 0,49–0,61. |
| **Microsoft GlobalMLBuildingFootprints** | https://github.com/microsoft/GlobalMLBuildingFootprints | CDLA Permissive 2.0 | Brasil; releases 2024-01, 2024-03, 2024-08, 2025-01 (imagens 2016–2024) | sim | não | **Não traz data por edificação**, só intervalo de imagem por lançamento. Não serve como série temporal. |
| **CNO – Cadastro Nacional de Obras (Receita)**: CNO.CSV com data de início da obra, CEP, logradouro, bairro, área total, situação | layout: https://www.gov.br/receitafederal/pt-br/assuntos/orientacao-tributaria/cadastros/cno/arquivos/cno-cadastro-nacional-de-obras-layout.pdf ; metadados em https://www.gov.br/receitafederal/dados/cno-metadados.pdf | dado aberto federal | Brasil, todas as obras com CNO | **arquivo não obtido** | não | O arquivo de dados não foi localizado na página de dados abertos da Receita e `dadosabertos.rfb.gov.br` não conectou deste IP (timeout). Não contornei. **Melhor aposta a tentar de outra rede.** Traz CEP, não coordenada: precisa de geocodificação por CEP/endereço. |
| **MapBiomas Cobertura/Área Urbanizada** (Coleção 10, 30 m, anual até 2024) | https://brasil.mapbiomas.org | CC BY 4.0 | Brasil, anual 1985–2024 | **não confirmado** | não | Caminhos diretos `storage.googleapis.com/mapbiomas-public/...` tentados (7 variações) devolveram 403; o bucket não lista anonimamente; o resto exige Earth Engine ou a plataforma. Mesmo disponível, 30 m e fim em 2024 limitariam. |
| **GHSL GHS-BUILT-S R2023A** | https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_S_GLOBE_R2023A/ (época 2020: 187 MB, HTTP 200) | CC BY 4.0 | global, 100 m, épocas de 5 em 5 anos | sim | não baixada | A época 2025 é **modelada**, não observada, e 100 m é grosso para célula de 200 m. Descartada por desenho. |
| **Dynamic World** | catálogo do Earth Engine | CC BY 4.0 | global, 10 m, a cada ~5 dias | **não** (exige conta do Earth Engine) | não | Não testada por regra (sem criar conta). |
| **Alvarás / habite-se / lotes com ano de construção, Vitória** | `dadosabertos.vitoria.es.gov.br` responde "Request Rejected" (bloqueio do servidor); `geoweb.vitoria.es.gov.br` (ArcGIS Hub) sem conjunto de alvará na busca pública | – | – | não obtido | não | **Nada achado.** Não contornei o bloqueio. |
| Idem, Nova Iguaçu, Vila Velha, Serra, João Pessoa | busca web + sondagem dos portais | – | – | – | não | **Nada achado**: sem portal acessível com alvará/habite-se. Obrigação de informar alvarás à Receita (SISOBRA) existe, mas o dado não é aberto. |
| Rio: Data.Rio (alvarás, licenças, Uso do Solo) | https://www.data.rio ; https://pgeo3.rio.rj.gov.br/arcgis/rest/services | – | Uso do Solo anual 2004–2019 | sim | não | Uso do Solo termina em 2019 (antes da janela). Não achei camada de alvará/habite-se aberta. |
| Niterói SIGeo – "Lotes", "Laudo de Vistoria Predial" | https://sig.niteroi.rj.gov.br/server/rest/services/Hosted/ | – | – | sim | **não verificada** | A API de Lotes não devolveu a lista de campos; ano de construção não confirmado. Vale uma segunda tentativa. |
| IBGE Censo 2010 × 2022, CNEFE 2022 | – | – | município/endereço | sim | já usadas | Em `etapa1-satelite.md` (Spearman ~0,3–0,4 por município). |
| Sentinel-1 (radar) | Planetary Computer | – | – | sim | já testada | AUC 0,59–0,66 (`s1_pilot.py`). |
| Landsat como segunda opinião | – | – | – | – | **não feita** | Não rodei: uma série Landsat repetiria a mesma lógica espectral dos compostos Sentinel-2. |
| Notícias oficiais de obras | ex.: Correio da Manhã, 07/2026 (entrega de 900 apartamentos no Residencial Villa Provance, Nova Iguaçu); lista federal confirma Villa Provance (1.500 UH, término 01/06/2026) | – | – | – | **não virou ponto** | Sem coordenada confiável (Nominatim não indexa o conjunto; a rua devolvida tem vários km). Mantido como candidato a conferir à mão. |

## 3. Resultados

Convenções: IC90 por bootstrap estratificado (AUC) ou Wilson (proporções). "n" é sempre dito. Pontos "?" ficam fora. Scripts em `validation_sources/`; saídas em `data/validation/`.

### 3.1 Linha de base: o pipeline atual nos 131 pontos de IA
(`pipeline_baseline.py`; 128 pontos achados nas estatísticas por célula, 30 com obra)

| Medida | Valor |
|---|---|
| Sensibilidade (≥ 12 px de mudança persistente, ≥ 80% de pixels válidos) | **0,10** (IC90 0,04–0,23; 3 de 30) |
| Especificidade | 0,97 (0,93–0,99; 95 de 98) |
| Precisão dos positivos | 3 de 6 |
| AUC da contagem de pixels alterados | 0,55 (0,48–0,63) |
| AUC por estrato (denso n=40, esparso n=88) | 0,55 e 0,55 |

### 3.2 Verdade oficial parcial: Rio (HISRIO, contratações)
(`rio_hisrio.py`, `rio_hisrio_test.py`)

- **Positivos (n = 147)**: empreendimentos "Contratada" com data de contratação entre 01/09/2021 e 30/06/2025. Obra provável, **mas data de contrato não é data de obra**: alguns podem não ter começado ou ter sido só parcialmente construídos.
- **Controle (n = 341)**: contratados até 2018 (obra deveria ter acabado antes de 2021). Alguns podem ter fases novas.

| Medida | Resultado |
|---|---|
| Pipeline atual, regra ≥ 12 px, detecta nos positivos | **5/147 = 3%** (IC90 2–7%) |
| Pipeline atual marca nos controles | 0/341 |
| Pipeline com limiar de 4 px | 10/147 = 7% (controles 5/341) |
| AUC da contagem máxima de pixels (novo × antigo) | 0,50 (0,47–0,54) |

Leitura: **o pipeline não detecta nem conjunto habitacional de centenas de unidades.** Isso é um achado sobre o critério do pipeline, não sobre o satélite (ver 3.3).

### 3.3 Sinais alternativos nos mesmos compostos Sentinel-2 (nada novo baixado)
(`cache_signals.py`, `rio_signals_test.py`; recente = média 2025–26, base = média 2021, 2023, 2024; 20 m; pixels **dentro** do polígono no Rio, janela de 200 m nos pontos)

| Sinal | AUC Rio (144 novo × 338 antigo) | AUC pontos IA (n=126; 30 com obra) |
|---|---|---|
| p10 de ΔNDVI (mais negativo = mais obra) | **0,92** (0,89–0,94) | 0,66 (0,56–0,76) |
| fração de pixels com ΔNDVI ≤ −0,10 | **0,90** (0,88–0,93) | 0,64 (0,53–0,74) |
| fração com ΔNDBI ≥ 0,03 e ΔNDVI ≤ −0,05 | 0,87 (0,83–0,90) | 0,64 (0,55–0,73) |
| fração persistente nos 2 anos recentes (limiar frouxo) | 0,84 (0,81–0,88) | **0,67** (0,58–0,76) |
| ΔNDVI médio | 0,84 | 0,57 |
| ΔNDBI médio | 0,65 | 0,53 |
| área do polígono (controle de confusão) | 0,55 | – |
| NDVI da base (controle de confusão) | 0,63 | 0,44 |

Atenção: a escolha do sinal foi olhando vários (13); no Rio o n é grande, então o ranking é estável; nos 126 pontos de IA os intervalos se sobrepõem e o "melhor" deles é otimista. Um confundidor possível no Rio: empreendimentos antigos têm árvores maduras (NDVI sobe), os novos ocupam terreno vazio (NDVI cai). O AUC de 0,63 do NDVI-base e 0,55 da área mostram que isso pesa, mas não explica 0,90.

### 3.4 Transferência: corte ajustado no Rio, aplicado nos pontos de IA
(`eval_public_truth.py`, `proposed_signal.py`; sinal = fração de pixels com ΔNDVI ≤ −0,10)

| Corte | Rio: sens / espec (n 144 / 338) | Pontos IA: sens (IC90) | Pontos IA: espec (IC90) | Células sinalizadas em Vitória / N. Iguaçu |
|---|---|---|---|---|
| 0,03 | 0,84 / 0,92 | 0,53 (0,39–0,67) | 0,68 (0,59–0,75) | 30% / 16% |
| **0,05** | 0,80 / 0,95 | 0,53 (0,39–0,67) | **0,79** (0,72–0,85) | 21% / 9% |
| 0,08 | 0,77 / 0,98 | 0,33 (0,21–0,48) | 0,86 (0,80–0,91) | 13% / 6% |
| 0,10 | 0,76 / 0,99 | 0,27 (0,16–0,41) | 0,93 (0,87–0,96) | 10% / 4% |
| 0,20 | 0,68 / 0,99 | 0,13 (0,06–0,27) | 0,96 (0,91–0,98) | 4% / 2% |

(Os pontos IA são 30 com obra e 96 sem obra; as taxas de células sinalizadas usam todas as células com dado, 1.966 em Vitória e 13.494 em Nova Iguaçu.)

Nenhum corte chega a 70% de sensibilidade e 70% de especificidade nos pontos de IA. No Rio, sim (o corte 0,05 dá 80/95), mas é um conjunto fácil: obra grande em lote vazio.

### 3.5 Open Buildings Temporal (proxy, 2021 → 2023)
(`ob_temporal.py`, `ob_temporal_rio.py`; janela de 200 m; presença média 2023 − 2021)

- Pontos de IA (n = 131, 31 com obra): AUC **0,67** (0,57–0,76) para a variação de presença; **0,50** (0,41–0,60) para a variação da contagem fracionária. Por cidade a contagem dá 0,52 (Vitória) e 0,49 (Nova Iguaçu).
- Rio (41 positivos contratados 09/2021–12/2022 × 341 controles): AUC 0,62 (0,56–0,67) presença; 0,61 (0,54–0,66) contagem.
- Limitação estrutural: termina em 2023, então **não vê 2024–2026**; o produto declara contagem instável entre anos.

### 3.6 OSM com histórico público (proxy)
(`osm_history.py`; edificações do snapshot Geofabrik de 01/01/2021 na janela de 200 m × edificações de fonte OSM nas pegadas atuais do Overture 2026-08)

- n = 131 (31 com obra). AUC da variação (atual − 2021): **0,48** (0,39–0,57). Contra o total atual de edificações: 0,48 (0,38–0,58). Contagem 2021 sozinha: 0,50; atual sozinha: 0,52.
- Mediana de edificações OSM por janela: 0 em 2021 e 1 hoje. O OSM é esparso nessas cidades (a maior parte das pegadas vem de Google e Microsoft), então a variação mede esforço de mapeamento, não obra. **Sem sinal.**
- Não foi baixado o snapshot atual (1,7 GB): usei o Overture, que já embute o OSM mais recente.

### 3.7 Niterói (MCMV com obra em andamento, n = 5)
Pipeline atual: 0/5 (max 0 px de 20 m). Sinal alternativo (fração com ΔNDVI ≤ −0,10): Jardim das Paineiras 0,88 (obra 69%); Poço Largo II 0,03; Residencial Poço Largo 0,06; Bellavista 0,00; Vivendas do Fonseca 0,00 (obra a 1,8%, mal começou). Ou seja, o sinal pega 1 de 5 de forma clara; os outros têm obra recente ou quase concluída antes da janela de base/recente. n pequeno: só ilustra.

## 4. Conjunto de verdade pública (`data/field/verdade_publica.csv`)

Formato `ponto;lat;lng;cidade;tipo;fonte_url;data_fonte;confianca`. **493 linhas**:

| Origem | tipo | n | confiança | Observação |
|---|---|---|---|---|
| Rio, HISRIO contratações 09/2021–06/2025 | `obra_nova_2021_2026` | 147 | média | ponto = representante do polígono; data de contrato, não de obra |
| Rio, HISRIO contratações ≤ 2018 | `sem_obra_nova_esperada` | 341 | média | controle; pode ter fases novas |
| Niterói MCMV, status "Andamento" | `obra_nova_2021_2026` | 5 | alta (status oficial) | sem data de início |

Não há ponto de Vitória nem de Nova Iguaçu: **a verdade pública não cobre as duas cidades onde estão os 131 pontos de IA.** O arquivo traz só o ponto; a análise usa o polígono completo (em `D:\isp-data\validation\*.geojson`, reproduzível pelos scripts).

## 5. Limitações (todas relevantes)

- A verdade oficial é de **empreendimento grande** (MCMV/habitação de interesse social, mediana de centenas de unidades). Nada aqui mede construção pulverizada (casa a casa) em periferia, que é o caso típico da Sintercom. O resultado do Rio **não se estende** a esse caso.
- Datas de contrato/enquadramento não são datas de obra; "novo" no Rio é provável, não confirmado, e "antigo" pode ter fase nova.
- Os 131 pontos de IA continuam sendo rótulo de IA com 22% de "?" excluídos; o teto de qualquer resultado neles é o ruído do rótulo.
- Os sinais alternativos usam os mesmos compostos Sentinel-2 que o pipeline: **não são independentes do método**, são outra estatística sobre o mesmo dado. Landsat não foi testado.
- Seleção entre 13 sinais, com cortes ajustados no Rio e avaliados nos pontos de IA: o resultado do Rio é in-sample.
- 25% das células de Vitória não têm dado de composto (nuvem/água/lacuna).
- O MCMV federal e o CNO ficaram sem coordenadas ou sem acesso; qualquer ganho de escala depende de geocodificação (CEP) com checagem.

## 6. O que afirmar na reunião e o que não afirmar

**Pode afirmar** (com o número ao lado):
- Existe verdade pública oficial parcial para o Rio (1.986 empreendimentos, 658 contratações com data e polígono) e Niterói (22), baixada e testada; o conjunto montado tem 493 pontos.
- O satélite **enxerga** obra grande: com um critério simples a separação novo × antigo no Rio tem AUC 0,90 (IC90 0,88–0,93).
- O critério atual do pipeline é conservador demais: detecta 3% (5/147) dos empreendimentos novos do Rio e 10% (3/30) dos pontos de IA, com especificidade de 97%. Ou seja, quando marca é raro e conservador, mas quase nunca marca.
- Fontes alternativas já testadas (radar S1, datas Overture, Open Buildings Temporal, OSM) **não resolvem** (AUC ≤ 0,67).

**Não pode afirmar**:
- Que o método "acerta 70%" em qualquer estrato: nenhum teste chegou a 70/70 nos pontos de IA (melhor: sensibilidade 53%, especificidade 79%).
- Que há verdade de campo ou oficial em Vitória ou Nova Iguaçu.
- Que o resultado do Rio vale para casa a casa, periferia ou outras cidades.
- Que os pontos de IA são verdade: são rótulo de IA.
- Nenhum número de "acerto por bairro". O que se pode dizer é "sinal de candidatas a visita", não contagem de construção.

## 7. Próximos passos (em ordem de valor)

1. **CNO (Receita)**: tentar baixar o `CNO.CSV` de outra rede (ou pedir ao contador/jurídico da Sintercom); filtrar municípios; geocodificar por CEP; é a única fonte pública que cobre obra pequena com data de início.
2. Trocar no pipeline o critério de detecção por um sinal contínuo (`proposed_signal.py`, corte ≈ 0,05 como ponto de partida) e **reprocessar com rótulos melhores**; manter o critério atual só como camada "alta confiança".
3. Revisão humana dos 30 positivos e ~30 falsos positivos do corte 0,05 (alguém que conheça os bairros): é o gargalo real, 1–2 horas de trabalho.
4. Tentar de novo: camada Lotes de Niterói (ano de construção?), portal de Vitória de outra rede, Data.Rio com busca por "licença".
5. Depois de ter rótulo confiável, treinar modelo supervisionado (espectro + radar + pegadas).

## 8. Como reproduzir

```sh
export ISP_CACHE_DIR=D:/isp-data PYTHONIOENCODING=utf-8
PY=C:/Users/vish8/.venvs/isp/Scripts/python.exe
$PY validation_sources/pipeline_baseline.py     # 3.1
$PY validation_sources/rio_hisrio.py            # baixa HISRIO camada 0 (D:/isp-data/validation/)
$PY validation_sources/niteroi_mcmv.py          # baixa MCMV Niteroi
# (rio_hisrio.py baixa tambem a camada 1, contratacoes)
$PY validation_sources/rio_hisrio_test.py       # 3.2
$PY validation_sources/cache_signals.py         # 3.3 (pontos)
$PY validation_sources/rio_signals_test.py      # 3.3 (Rio)
$PY validation_sources/eval_public_truth.py     # 3.4 e 3.7
$PY validation_sources/proposed_signal.py       # 3.4 tabela de cortes
$PY validation_sources/ob_temporal.py           # 3.5 (pontos)
$PY validation_sources/ob_temporal_rio.py       # 3.5 (Rio)
$PY validation_sources/osm_history.py           # 3.6 (precisa do snapshot 2021 em D:/isp-data/validation/osm/)
$PY validation_sources/build_public_truth.py    # data/field/verdade_publica.csv
```

Downloads feitos (todos em `D:\isp-data\validation\`): `hisrio_rio.geojson` (4,3 MB, Data.Rio camada 0), `hisrio_contratacoes_rio.geojson` (Data.Rio camada 1), `niteroi_mcmv.geojson` (SIGeo), `mcmv/ogu.zip` + CSV (1,4 MB / 6,5 MB, Ministério das Cidades), `osm/sudeste-210101-free.shp.zip` (1,6 GB, Geofabrik). Open Buildings Temporal foi lido por faixas HTTP (nada salvo, ~1.800 janelas pequenas).
