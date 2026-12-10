# Etapa 1 · processamento de satélite

Objetivo: dado de crescimento urbano melhor, atualizado e cobrindo as cidades reais da Sintercom (ES, RJ, PB).
Substitui o radar antigo (`collect_radar.py`), que continua no repo só para a demo de Minas.

## O que mudou e por quê

| Problema no radar antigo | Etapa 1 |
|---|---|
| **Janela pequena**: 320 × 320 px a 20 m = 6,4 × 6,4 km em volta do centro da cidade. Serra, Nova Iguaçu e Rio têm centenas de km², então a periferia (justamente onde há crescimento) ficava fora. | Blocos de 5 km sobre **todo o município** (limite oficial do IBGE). Nova Iguaçu ≈ 520 km² vira ~25 blocos. |
| Só UTM 23S: o código recusava qualquer cena fora dela ("Unexpected CRS"), o que quebra no ES (zona 24S) e na PB (25S). | `WarpedVRT` reprojeta cada cena para a grade do município, de qualquer zona; cenas de tiles vizinhos entram no mesmo composto. |
| Dados de jul–set/2024 vs jul–set/2025, sem rotina de atualização. | Séries anuais **2021 até o ano corrente** (jun–set) + `refresh_growth.sh` trimestral. |
| Duas cenas "antes" contra duas "depois". | **Média/mediana**: composto anual (mediana entre as cenas úteis), linha de base = média dos anos anteriores, mudança só vale se **persistir nos 2 anos mais recentes** e a base for estável. |
| Janela climática fixa e SCL só para filtrar. | SCL lido primeiro por bloco: escolhe as 6 cenas mais limpas de cada ano (jun–set ainda tem 44–99% de nuvem em várias cenas). |
| Sem edificações. | **Pegadas Overture** (já mescla Google Open Buildings + Microsoft + OSM; guardamos a contagem por fonte) por célula. |
| Satélite isolado. | **Triangulação**: satélite + edificações atuais + Censo 2022 → confiança alta/média/baixa, com as evidências em texto. |

Grade: as células são as **mesmas de `territory.json`** (200 m, projeção local), então juntam direto com Censo e com `bairros.json`.

## Periferia (Nova Iguaçu) e centro (Rio)

O índice espectral NDBI/NDVI é pior onde as casas são pequenas e densas, e há pouca vegetação para "perder". Por isso:
- limiares **por estrato**: célula é "densa" se tem ≥ 20 edificações/ha ou cai numa Favela/Comunidade Urbana do IBGE (`--favelas`);
- células com linha de base instável (lavoura, solo sazonal) ficam **sem conclusão**, não "sem mudança";
- as pegadas entram como evidência independente do espectro.

**Os limiares dos estratos não estão calibrados.** Só dá para calibrar com verdade de campo (30 a 50 pontos por cidade, de preferência uma periferia e um centro). Até lá, trate "baixa" como pista e "alta" como candidata a visita.

## Como rodar (onde há internet)

```sh
pip install -r requirements-radar.txt
python3 growth_collect.py --city nova-iguacu --years 2021-2026 --fetch-buildings --cnefe auto
# opcional: --favelas favelas_nova_iguacu.geojson   (IBGE, Favelas e Comunidades Urbanas 2022)
python3 validate_growth.py --anatel Acessos_Banda_Larga_Fixa_2026.csv --uf RJ \
  --growth data/growth/nova-iguacu.json data/growth/rio-de-janeiro.json --months 12
```

Saída: `data/growth/<cidade>.json` (células com evidência, resumo e metadados). Cache por bloco em `data/growth-cache/` (retoma de onde parou).
Cidades em `data/sintercom_cities.json` (5 centrais + 20 de validação, `"papel": "validacao"`) — **falta a lista real de PB e demais cidades do ES/RJ**.

Notas de execução (Windows):
- Python 3.12 (3.14 não tem wheels do rasterio). Venv fora do OneDrive: `C:\Users\vish8\.venvs\isp`.
- `ISP_CACHE_DIR=D:/isp-data` move `growth-cache/` e `territory-cache/` para o HD (cada município ocupa centenas de MB; o disco C: encheu). O CSV da Anatel também fica em `D:\isp-data\anatel\`.
- Os 25 municípios levaram cerca de 4 h com 4 processos em paralelo. Reexecutar é rápido: os blocos ficam em cache.

## Resultados da coleta real (09/12/2026)

25 municípios (ES 6, RJ 14, PB 5) coletados sem falha, 2021–2026, Sentinel-2 C1 (`sentinel-2-c1-l2a`), Overture e CNEFE 2022.

- **Sinal de satélite baixo.** Zero células de confiança "alta" em todas as cidades; poucas "baixa" (3 em Vitória); a maioria é "média", que vem de satélite + edificações, não de mudança espectral forte. Os limiares não estão calibrados.
- **2022 ausente.** A coleção C1 não tem jun–set/2022. O fallback para `sentinel-2-l2a` foi **desligado** (`FALLBACK_COLLECTION = None`): os COGs dessa coleção vêm em outra escala (DN ~30–90 contra ~1500–3500, NDVI mediano 2,2), o que invalidava ~85% dos pixels. Sem o fallback, a mediana de pixels válidos por célula subiu para ~83% (Vitória) e ~78% (Nova Iguaçu). O método usa 2021, 2023 e 2024 como base e 2025–2026 como recente.
- **Fontes de edificações.** Em Vitória as pegadas do Overture vêm quase só do OSM; poucos registros do Google e da Microsoft. Isso limita a confiança "alta".

### Validação (índice previsto × referência), n = 25

| Referência | Spearman | p (permutação) |
|---|---|---|
| Anatel, acessos totais, 12 meses | 0,421 | 0,037 |
| Anatel, só FTTH, 12 meses | 0,167 | 0,429 |
| Anatel, só CNPJs da Sintercom (n = 5) | 0,224 | 1,0 |
| Domicílios, crescimento % Censo 2010→2022 (SIDRA 2009 e 4712) | 0,390 | 0,054 |
| Domicílios novos em número absoluto | −0,011 | 0,96 |
| Acessos por domicílio (penetração) | 0,428 | 0,036 |

Leitura:
- **FTTH não correlaciona, e isso é robusto**: não muda com janela de 6 meses, variação absoluta, base ≥ 1.000 acessos nem retirando 7 municípios com artefato (18 municípios: 0,16, p = 0,54). A causa provável é que o FTTH cresce por **troca de operadora e de tecnologia** (a Oi encolhe e provedores locais absorvem clientes), não por expansão urbana. FTTH já é > 70% do total em 19 dos 25 municípios.
- A correlação com o total (0,42) é **modesta e frágil**: sem os 7 municípios com artefato cai para 0,30 (p = 0,24). Trate como indício, não como validação.
- Contra domicílios o sinal fica na mesma faixa (~0,4), com limite de significância. A janela do Censo (2010–22) não coincide com a do satélite (2021–26): só serve como teste de plausibilidade. Bayeux (+0,4% em 12 anos) parece dado suspeito.
- O índice é uma taxa; não correlaciona com domicílios novos em número absoluto, e isso é esperado.
- A penetração (acessos/domicílio) correlaciona por confusão com grau de urbanização, não por crescimento.
- **A Anatel por município não é um bom juiz do método.** A verdade que falta é a de campo.

### Provedor (Sintercom)

CNPJs (confirmados): **17.047.165/0001-11** (RJ) e **46.848.680/0001-07** (PB). Na Anatel: Nova Iguaçu 1.869 acessos em 2026-09 (−31,8% em 12 meses), João Pessoa 326, volumes mínimos no restante, e **nenhuma presença em Vitória/Vila Velha**. A operação do ES pode usar outro CNPJ ou nome (não confirmado). Com poucos municípios com série, não há correlação por provedor que valha.

## Checagem remota e correção da triangulação (09/12/2026)

Checagem remota dos 80 pontos (Vitória e Nova Iguaçu) com pares Esri Wayback 2021-08 × 2026-11 (`field_sheets.py`), lidos por IA sem ver o gabarito (`field_eval.py`, `data/field/<cidade>/leitura_ia.csv`). **Não é verdade de campo.**
- 39 de 80 pontos ficaram "?" (bem acima do teto de 15%): critério de 70% **não atendido** (precisão dos positivos ~40–43%).
- 35 de 48 positivos tinham **zero mudança de satélite**: viraram "média" só porque as edificações superavam os endereços do Censo (119/141 em Vitória, 691/763 em Nova Iguaçu). Esses pontos acertaram 39%. Edificações > endereços também ocorre em prédios, favelas e endereços com várias unidades.
- Correção: `triangulate` agora exige mudança de satélite para qualquer nível. Cópia dos resultados antigos em `data/growth_v1_antes_regra/`.

Efeito do reprocessamento (25 municípios, n = 25):

| | Antes | Depois |
|---|---|---|
| Células "média" (Vitória / Nova Iguaçu / Serra) | 141 / 763 / 556 | 2 / 3 / 5 |
| Anatel total, Spearman (p) | 0,421 (0,037) | 0,016 (0,94) |
| Anatel FTTH | 0,167 (0,43) | 0,200 (0,34) |
| Domicílios 2010→22 | 0,390 (0,054) | 0,330 (0,11) |
| Índices distintos | 25 | 16 (muitos empates) |

Conclusão: a correlação de ~0,4 vinha do descompasso edificações × Censo (um proxy de tamanho e urbanização), **não da mudança espectral**. Com os limiares atuais o satélite detecta quase nada (≈ 5 células por cidade): o sinal espectral sozinho ainda não prevê crescimento. Próximo passo: guardar `d_ndbi`/`d_ndvi` por célula para calibrar os limiares contra os pontos verificados.

## Roteiro de campo (calibração dos limiares)

`field_plan.py` gera, por cidade, 40 pontos em `data/field/<cidade>/`:

```sh
ISP_CACHE_DIR=D:/isp-data python field_plan.py --city vitoria --n 40 --seed 1
```

- `roteiro.csv`: planilha **cega** para o verificador (sem a previsão), em ordem de visita, com link de satélite do Google Maps. Colunas a preencher: construção nova 2021–2026 (S/N/?), tipo, unidades, foto, verificador, data, observação.
- `gabarito.csv`: previsão do método por ponto. **Não entregar a quem vai a campo.**
- `pontos.geojson`: para QGIS/Felt/Google Earth.

Amostra: 60% positivos (3+ da confiança "baixa" para medir falso positivo; o resto da "média" em 4 faixas de área alterada, para medir dose-resposta) e 40% negativos (células com ≥ 20 edificações sem mudança detectada, metade densa e metade esparsa, para medir falso negativo). Distância mínima de 500 m entre pontos. Dá para reduzir custo conferindo antes cada ponto no histórico do Google Earth e indo a campo só nos duvidosos.

Gerado para **Vitória** (centro) e **Nova Iguaçu** (periferia); falta preencher.

## Critério de aceite da fase (a definir antes de ver o resultado de campo)

Definido (09/12/2026): **acerto mínimo de 70% nos pontos de campo**, medido assim:
- precisão dos positivos ≥ 70% (ponto marcado pelo método tem construção nova confirmada);
- acerto dos negativos ≥ 70% (ponto não marcado realmente não tem construção nova);
- vale **por estrato** (denso e esparso), juntando as duas cidades (Vitória e Nova Iguaçu), com os limiares **depois** da calibração e reprocessamento; o resultado por cidade é reportado, mas não reprova sozinho (confirmado pelo usuário em 09/12/2026);
- pontos marcados "?" pelo verificador ficam fora da conta, e se passarem de 15% da amostra o ponto volta para nova checagem.

Juntando as duas cidades sobram cerca de 40 pontos por estrato (uns 24 positivos e 16 negativos), e a margem de erro ainda é grande (70% observado equivale a cerca de 50–85% de intervalo de confiança). O critério vale como aprovação provisória até haver mais pontos. Se não passar, refazer os limiares ou trocar o método (modelo supervisionado, ver abaixo).

Atenção: o sorteio atual não garante metade em cada estrato nos positivos. Conferir a contagem por estrato no `gabarito.csv` antes de ir a campo e, se um estrato ficar com menos de 15 pontos, sortear mais com `--n` maior.

## Testes de sinais alternativos (09/12/2026)

Todos usam leituras de imagem feitas por IA (`leitura_ia.csv`), **não verdade de campo**. Os "?" ficam fora das contas.

- **Calibração dos limiares** (`calibrate_thresholds.py`, 216 combinações de NDBI, NDVI e mínimo de pixels por estrato): nenhum corte chega a 70% de sensibilidade e 70% de especificidade em nenhum estrato. Ajustar os limiares não resolve.
- **Datas das pegadas do Overture**: sem data útil (AUC 0,49 a 0,61). Não servem para distinguir construção recente.
- **Radar Sentinel-1** (`s1_pilot.py`; RTC do Planetary Computer; mesma órbita nas duas épocas, 2021 contra 2025–2026; mediana de 10 cenas; mudança em dB na célula de 200 m, com o deslocamento do sensor 1B→1A/1C retirado pela mediana da cidade). Em 131 pontos (31 com obra): VV AUC 0,59 (IC90 0,48–0,70), VH 0,65 (0,54–0,75), maior dos dois 0,66 (0,55–0,76). O VV de 0,81 visto em Vitória com 17 pontos não se repetiu (0,56 no segundo conjunto). Sinal fraco; auxiliar, não detector.
- **Segundo conjunto de pontos** (`field_plan_extra.py`, `data/field/<cidade>_extra/`, 60 por cidade): só 12 de 120 saíram com obra e 30 ficaram em "?"; metade das células marcadas pelo método antigo (v1) não tinha obra visível.

Conclusão: o critério de 70% **não foi atingido** por nenhuma fonte. O gargalo é a verdade de campo: sem rótulos confiáveis não há como calibrar nem treinar. Próximo passo útil: verificação por alguém que conheça os bairros (ou visita) dos pontos "?" e dos positivos, e só então testar um modelo combinando espectro, radar e pegadas.

Reprocessamento: os 25 municípios têm `data/growth/<cidade>.json` e `data/growth-stats/<cidade>.npz` (conferido em 09/12/2026).

## Pendências

1. Preencher o roteiro de campo (Vitória e Nova Iguaçu) ou confirmar as leituras da IA; verificar os "?".
2. ~~Calibrar `d_ndbi`/`d_ndvi` por estrato~~ — feito, nenhum corte atinge 70/70 (ver acima).
3. Reavaliar a falta de 2022 (nova coleção ou outra fonte).
4. Tratar a baixa cobertura Google/Microsoft nas pegadas.
5. Lista real de cidades da Sintercom (PB, ES, RJ) e confirmar o CNPJ do ES.
6. ~~Definir o critério de aceite numericamente~~ — definido: 70% (ver acima); falta confirmar a interpretação.

## Validação com dados públicos

`validate_growth.py` compara o índice de crescimento previsto por município com a variação de 12 meses dos acessos de banda larga fixa na Anatel (total, ou de um provedor com `--provider`, ou só fibra com `--technology`). Spearman com teste de permutação. A Anatel só publica por município, então isso testa a direção do método, não o acerto por bairro; precisa de dezenas de municípios do estado para ter poder (o script avisa quando n < 4).

## O que NÃO foi verificado

- **Acerto bairro a bairro**: nenhum teste com verdade de campo ainda. A Anatel e o Censo só validam por município.
- A coleta real foi executada em 25 municípios (ver "Resultados"). Testes offline (`python -m unittest test_growth`, 20 testes): grade, blocos, compostos, mudança persistente, estratos, triangulação, leitura entre zonas UTM, CNEFE, pegadas e validação.
- `overturemaps download` funciona com o executável do venv; `source_flags` procura "google", "microsoft" e "openstreetmap" no nome do dataset.
- Cobertura do Google Open Buildings 2.5D Temporal no Brasil não foi confirmada (não usado).
- Nada aqui usa Google Earth Engine, de propósito: o produto é comercial e a série (AlphaEarth/embeddings, MapBiomas, Dynamic World) tem licença/uso a conferir. Ver "Próximas fontes".

## Próximas fontes (avaliadas na pesquisa, não implementadas)

- **MapBiomas Área Urbanizada** (Landsat, 30 m, anual desde 1985): ótimo para validar a série e medir a tendência de longo prazo. https://brasil.mapbiomas.org
- **Satellite Embedding / AlphaEarth** (10 m, anual 2017–2024, feito para detecção de mudança): promissor, mas termina em 2024 e o acesso é via Earth Engine ou bucket com cobrança do solicitante.
- **GHSL** (área construída, épocas de 5 em 5 anos) e **Dynamic World** (probabilidade de "construído") como camadas auxiliares.
- Modelo supervisionado (U-Net sobre compostos anuais) quando houver rótulos de campo.

## Reprocessamento com sinal de queda de vegetação (09/12/2026)

`reprocess_signal.py` (sem baixar nada; usa os compostos em cache e `data/growth-stats`): uma célula tem evidência de satélite se passa o critério antigo (mudança persistente) **ou** se ≥ 10% dos pixels de 20 m da célula têm ΔNDVI ≤ −0,10 (2025–26 contra a base 2021/23/24). Pegadas e Censo continuam como antes. Cópia da versão anterior em `data/growth_v2_regra_persistente/`; versão pré-regra em `data/growth_v1_antes_regra/`. Cada célula traz `criterio` (`persistente` ou `queda_vegetacao`) e `queda_vegetacao_pct`.

Medido no nível da **célula de 200 m** (alta+média):
- **Rio, HISRIO (147 empreendimentos 2021–25 × 341 antigos; data de contrato, não de obra):** sensibilidade 58% (IC90 51–64%), especificidade 95% (92–96%). Antes: 3%.
- **131 pontos rotulados por IA (31 com obra):** sensibilidade 19% (10–33%), especificidade 95% (90–98%). Antes: ~10%. Rótulo de IA, não campo.

Cuidado: os "AUC 0,90" e "76% / 98,5%" do relatório de validação foram medidos com os pixels **dentro do polígono** do empreendimento; na célula de 200 m o número é 58%/95% (AUC 0,91 na fração bruta). O volume de células sinalizadas subiu muito (ex.: Vitória 5 → 254; Nova Iguaçu 6 → 540; Serra 14 → 2.650), e grande parte é só queda de vegetação (confiança baixa quando não há pegadas). Critério de 70% por estrato **ainda não atingido**.

### Volume de células sinalizadas por município (09/12/2026)

Células de 200 m com algum nível de confiança, antes (só mudança persistente) e depois (persistente ou queda de vegetação ≥ 10%). "Só vegetação" = sinalizadas apenas pelo critério novo. Área alterada = soma das células alta+média; não é área construída medida.

| Município | Antes | Depois | Alta | Média | Baixa | Só vegetação | Área alta+média (ha) | Área edificada (ha) |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| Santa Rita | 85 | 5741 | 115 | 328 | 5298 | 5656 | 448 | 2809 |
| Serra | 14 | 2650 | 233 | 766 | 1651 | 2636 | 779 | 2450 |
| Guarapari | 51 | 2023 | 168 | 488 | 1367 | 1972 | 490 | 844 |
| Rio de Janeiro | 31 | 1721 | 272 | 988 | 461 | 1690 | 970 | 19726 |
| Viana | 22 | 1576 | 95 | 318 | 1163 | 1554 | 347 | 1247 |
| Cariacica | 10 | 1125 | 151 | 431 | 543 | 1115 | 465 | 2230 |
| João Pessoa | 12 | 1121 | 186 | 593 | 342 | 1109 | 719 | 3709 |
| Duque de Caxias | 15 | 1104 | 169 | 557 | 378 | 1089 | 586 | 6477 |
| Vila Velha | 4 | 986 | 94 | 400 | 492 | 982 | 376 | 2601 |
| Campina Grande | 0 | 818 | 90 | 264 | 464 | 818 | 295 | 2196 |
| Seropédica | 0 | 571 | 29 | 115 | 427 | 571 | 94 | 936 |
| Magé | 13 | 541 | 93 | 193 | 255 | 528 | 192 | 2055 |
| Nova Iguaçu | 6 | 540 | 82 | 228 | 230 | 534 | 220 | 7538 |
| Itaguaí | 1 | 504 | 54 | 111 | 339 | 503 | 110 | 2043 |
| São Gonçalo | 2 | 359 | 33 | 214 | 112 | 357 | 152 | 4079 |
| Vitória | 5 | 254 | 19 | 152 | 83 | 249 | 123 | 2628 |
| Cabedelo | 6 | 227 | 47 | 138 | 42 | 221 | 141 | 533 |
| Bayeux | 0 | 200 | 23 | 84 | 93 | 200 | 71 | 557 |
| Queimados | 0 | 190 | 24 | 65 | 101 | 190 | 60 | 1091 |
| Japeri | 0 | 180 | 30 | 60 | 90 | 180 | 64 | 710 |
| Niterói | 0 | 179 | 44 | 118 | 17 | 179 | 95 | 2281 |
| Belford Roxo | 1 | 144 | 17 | 87 | 40 | 143 | 64 | 2198 |
| São João de Meriti | 1 | 49 | 9 | 36 | 4 | 48 | 27 | 1550 |
| Mesquita | 0 | 26 | 1 | 21 | 4 | 26 | 12 | 1066 |
| Nilópolis | 0 | 9 | 1 | 7 | 1 | 9 | 2 | 804 |
| **Total** | **279** | **22838** | **2079** | **6762** | **13997** | **22559** | | |

Leitura: o critério novo multiplica por dezenas o número de células marcadas; a confiança "baixa" (sem pegadas) é a mais sujeita a desmatamento e lavoura. Validade medida só no Rio (ver acima).

## Checagem simulada por IA nos 6 municípios do ES (10/12/2026)

**Atenção: rótulos de IA, não verdade de campo.** 240 pontos (40 por município: Vitória, Vila Velha, Serra, Cariacica, Guarapari, Viana), amostra estratificada (persistente / queda de vegetação com e sem pegadas / não sinalizada). Cada ponto foi lido por 2 leitores independentes, às cegas, sobre pares Wayback 2021-08-11 × 2026-11-18. Consenso = os dois concordam; discordância vira "?" (45 de 240). Acordo entre leitores: 85%. Arquivos: `data/field/<cidade>_es/leitura_*.csv`, `data/field/es_consenso.csv`; script `es_consensus.py`.

Problema encontrado e corrigido: em 75 pontos o Wayback não tinha o tile de 2021 em alta resolução (ANTES vinha cinza). `field_sheets.py` agora usa o tile de resolução menor da mesma versão e marca a folha ("resolucao menor"; lista em `folhas/degradadas.txt`); esses pontos foram relidos.

| Recorte | Resultado (IC90 de Wilson) |
|---|---|
| Alerta alta+media: sensibilidade | 55% (42-67), n=42 obras |
| Alerta alta+media: especificidade | 82% (76-86), n=153 |
| Obra no tipo `persistente` | 22% |
| Obra em `vegetacao_com_pegadas` | 39% |
| Obra em `vegetacao_sem_pegadas` | 6% |
| Obra em `nao_sinalizada` | 19% (perdas do pipeline) |
| Confiança alta / media / baixa | 56% / 43% / 5% com obra |

Leitura: a confiança alta/média concentra obras; a baixa (queda de vegetação sem pegadas) quase não tem (5%), então serve só como "olhar depois". Cerca de 1 em 5 pontos não sinalizados tem obra segundo a IA, e é aí que o pipeline perde. Por município, n é pequeno (4 a 11 obras) e os ICs são largos.

Limites: a amostra é estratificada, então sensibilidade/especificidade valem para esta amostra e não para o município inteiro; "obra nova" lida por IA em imagem de 0,5 m pode confundir densificação sutil; Guarapari e Viana têm mais "?" (11 e 7). Critério de 70% por estrato continua não atendido.

### Modelo calibrado no Rio testado no ES (10/12/2026) — resultado negativo

`es_model.py`: regressão logística e gradient boosting treinados nos 488 pontos oficiais do Rio (147 obras novas HISRIO, 341 controles), com 13 estatísticas espectrais da célula de 200 m + contexto (pegadas, Censo, estrato denso). Validação por blocos espaciais de ~5 km; teste nos 189 pontos do ES com consenso decidido (41 com obra, rótulos de IA).

| Modelo | AUC Rio (blocos) | AUC ES | Sens. no ES com a mesma espec. do pipeline (81%) |
|---|---|---|---|
| Pipeline atual (alta+media) | n/a | n/a | 56% |
| Só `frac_veg_loss_10` | 0,94 | 0,52 | 15% |
| Logística (espectral + contexto) | 0,96 | 0,46 | 10% |
| Gradient boosting | 0,95 | 0,51 | 12% |

Conclusão: o modelo separa bem no Rio (controles do Rio são áreas consolidadas, tarefa fácil) mas **não transfere ao ES**; nesta amostra ele não supera o pipeline atual, que usa a triangulação com pegadas. Ressalva: a amostra do ES é estratificada e já concentrada em células com queda de vegetação, o que reduz a variação espectral e rebaixa qualquer AUC puramente espectral. Decisão: **não substituir o pipeline**. Para recuperar as perdas em células não sinalizadas (19% com obra segundo a IA) falta sinal novo (ex.: radar com série mensal, datas das pegadas), não mais calibração do mesmo sinal espectral.

### Radar Sentinel-1 em série temporal no ES (10/12/2026)

**Regra fixada ANTES da confirmação (amostra 2): radar forte = `vv_salto` > 0,85 dB (percentil 85 dos negativos da amostra 1). Combinado = pipeline alta+media OU radar forte. Nenhum ajuste depois.**

`es_s1_series.py` + `es_s1_eval.py`: Sentinel-1 RTC (Planetary Computer), órbita descendente 82 (a de mais cenas em todos os municípios), 46 cenas de 2021-04 a 2026-11 por município, média da janela de 200 m por ponto, normalizada pela mediana da cena entre os pontos do município. Features por ponto: salto (melhor ponto de quebra), delta final-inicial, inclinação, ruído. 239 de 240 pontos com série válida; avaliação nos 194 pontos com consenso decidido (42 com obra). Rótulos de IA, não de campo.

| Feature | AUC todos (IC90) | AUC nos não sinalizados (n=85, 16 obras) |
|---|---|---|
| VV delta (final - início) | 0,72 (0,64-0,80) | 0,75 |
| VV salto | 0,70 (0,62-0,78) | 0,78 (0,67-0,88) |
| VH inclinação | 0,67 | 0,71 |

Antes, com duas épocas, a AUC do radar era 0,59 (VV): a série temporal ajuda. Combinação "pipeline alta+media OU radar forte (VV salto)" na amostra do ES: ver tabela impressa por `es_s1_eval.py`; com o radar ajustado a 85% de especificidade a sensibilidade sobe de 55% para 79%, mas a especificidade cai de 82% para 69% (a 90%: 76% / 72%). A feature e o corte foram escolhidos olhando esta mesma amostra (pequena, rótulos de IA), então o ganho está otimista; precisa de confirmação em outra amostra antes de entrar no pipeline.

#### Confirmação do radar na amostra 2 do ES (10/12/2026) — regra fixada antes

240 pontos novos (sem sobreposição com a amostra 1; `data/field/<cidade>_es2/`), leitura cega por 2 agentes por município (acordo A=B 79%; 62 "?"; 177 decididos, 36 com obra). Rótulos de IA, não de campo. Regra fixada antes de ver os dados: radar forte = `vv_salto` > 0,85 dB; combinado = pipeline alta+media OU radar forte. Script: `es2_eval.py`.

| Regra | Sensibilidade (IC90) | Especificidade (IC90) |
|---|---|---|
| Pipeline alta+media | 67% (53-78) | 83% (77-88) |
| Radar forte sozinho | 47% (34-61) | 79% (73-84) |
| **Combinado** | **86% (74-93)** | **67% (61-73)** |

Na amostra 1 o combinado deu 79% / 69%; na amostra 2, 86% / 67%: o ganho de sensibilidade (cerca de +19 a +20 pontos sobre o pipeline sozinho) se repete com o corte congelado, ao custo de cerca de 15 pontos de especificidade. AUC do radar nesta amostra: `vv_delta` 0,73, `vv_salto` 0,66. Entre os não sinalizados (n=76, 11 obras) o radar forte pega 55% (32-76).

Leitura: o radar é um segundo sinal independente que recupera obras que o satélite óptico perde, mas gera mais falsos alertas. Serve como fila de "revisar depois", não como alerta de mesma confiança do óptico. Limites: rótulos de IA, amostra estratificada, ~36 obras por amostra (ICs largos). Não integrado ao `growth_core.py`.

## Radar integrado como fila "revisar depois" nos 6 municípios do ES (10/12/2026)

Código: `radar_core.py` (puro), `radar_collect.py` (coleta por município, janela de 200 m por célula), `radar_cut_transfer.py` e `radar_apply_cut.py`. Saída: `data/radar/<cidade>.json` (fila ordenada por `vv_salto_db`) e `<cidade>_series.npz` (todas as células). **Não altera `growth_core.py` nem os JSON de `data/growth`.**

- **O corte do piloto não se transfere direto.** No piloto a normalização por cena usa a mediana de ~40 pontos; no município inteiro usa a de todas as células. O `vv_salto` por célula sai ~0,4 dB mais alto (Vitória: 25% das células passariam de 0,85 dB). Por cidade ajustou-se `salto_célula = a·salto_ponto + b` nos pontos das duas amostras (r = 0,94–0,99), SEM rótulos, e o corte 0,85 dB virou: Vitória 1,23, Vila Velha 1,33, Serra 1,04, Cariacica 1,06, Guarapari 0,90, Viana 0,80 dB.
- **Avaliação no nível da célula (rótulos simulados por IA, não campo).** Amostra 1 (corte foi escolhido nela): radar 40%/84%, combinado 79% (67–87) / 70% (63–75). Amostra 2: pipeline 67%/83%, radar 44% (32–58) / 81% (75–86), **combinado 83% (71–91) / 68% (61–74)**, contra 86%/67% do piloto por ponto: o ganho se mantém na grade municipal.
- **Fila:** células sem alta/média no óptico e radar forte: Vitória 18%, Vila Velha 11%, Serra 13%, Cariacica 13%, Guarapari 15%, Viana 20% das células com série. É grande porque o radar sozinho tem ~19% de falso alerta; priorizar por `vv_salto_db`. Guarapari e Viana incluem muita área rural/mata (não filtrada).
- Limites: ~36–42 obras por amostra, ICs largos; o mapeamento do corte depende dos pontos estratificados; sem verdade de campo.

## Etapa 2 · recomendação por célula (10/12/2026)

`recommend.py` -> `data/recommend/<cidade>.json`; `recommend_eval.py` confere contra os rótulos. Regra explícita, sem pesos inventados: **P1** óptico alta; **P2** óptico média, ou radar forte em célula com edificações acima do Censo 2022; **P3** óptico baixa, ou radar forte sem excesso de edificações. Ordena por endereços novos estimados (edificações menos endereços do Censo corrigidos). Concorrência da Anatel entra só como contexto do município (HHI, provedores, % fibra, maiores), pois não existe por célula em dado público.

Taxa de obra por prioridade nos pontos amostrados (rótulos simulados por IA, não campo; n pequeno): amostra 1 P1 56% (n=9), P2 41% (n=46), P3 16% (n=77), fora 10% (n=63); amostra 2 P1 60% (n=5), P2 50% (n=48), P3 5% (n=66), fora 10% (n=59). A ordem P1 > P2 > P3 se repete nas duas amostras. A regra do radar+excesso em P2 foi definida antes de medir, mas P1 tem poucos pontos.

Limites: o ES não tem rede nem clientes da Sintercom no repositório, então a lista diz onde há demanda nova, não onde a rede alcança; prioridade não foi validada contra venda ou instalação; as amostras são estratificadas (taxas não valem para o município todo).

### Internet medida nos locais (Ookla Open Data, 10/12/2026)

`data/speed/ookla_fixed_es_2026q3.csv` e `_2025q3.csv`: testes de velocidade de banda larga FIXA em tiles de ~610 m (bbox do ES metropolitano; lido por consulta remota, sem baixar o arquivo de 365 MB). Cada célula recomendada recebe o tile que a contém (`internet_atual`: download, upload, latência, nº de testes). Mediana de download nas células com teste: 231 a 317 Mbps nos 6 municípios; 17% (Vila Velha) a 57% (Viana) das células P1/P2 não têm nenhum teste; só 4% a 11% medem menos de 100 Mbps.

**Achado honesto:** a velocidade NÃO prediz obra (rótulos de IA, não campo): células com teste >=100 Mbps têm obra em 26% (n=211), sem teste 12% (n=144), <100 Mbps 33% (n=18, IC largo). "Sem teste" não indica área nova: indica pouca gente medindo (rural/esparso). Por isso entra como contexto na tabela e **não altera a prioridade**. Limites: mede a internet de qualquer operadora (não a da Sintercom) e depende de quem rodou teste no Speedtest.
