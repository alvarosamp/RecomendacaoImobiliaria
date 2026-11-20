# Ficha "Vale a pena?" + radar mensal de obras

## Intenção
O construtor de Pouso Alegre decide se uma área compensa olhando **margem** e **preço do m²**. Hoje a ficha de terreno diz se pode construir, quanto cabe, o risco e o custo de obra (CUB), mas não diz se vale a pena. O diferencial do Urbia é mostrar, com satélite e dados abertos, onde o mercado está se mexendo, com atualização que portais de anúncios não têm.

## Metas
1. A ficha ganha o passo **"5. Vale a pena?"**: o usuário digita preço do terreno e preço de venda do m²; o custo do m² já vem do CUB e pode ser editado; o Urbia calcula a margem.
2. O **radar de obras** roda todo mês e mostra "obras novas desde a última leitura" no mapa e na ficha.
3. O menu do perfil Construtora fica só com o fluxo: Onde construir, Mapa, Validar uso, Minhas análises, Equipes.

## Foco
O produto serve a qualquer tipo de obra; galpão é só um uso. O construtor que vai validar só constrói galpão, então ele valida os números do uso industrial. Os parâmetros dos outros usos entram marcados como não validados até alguém do ramo confirmar. O radar é de "obras novas de grande porte", não de galpões.

## Fora do escopo
- Prever preço de venda ou valorização do terreno.
- Guardar ou mostrar preços de mercado de terceiros sem fonte.
- Mexer nos menus dos outros perfis.
- Detectar casas isoladas (ver restrições).

## Anti-metas (seria falha mesmo funcionando)
- Qualquer R$ de venda que o usuário não digitou.
- Texto que prometa lucro ou "terreno seguro".
- Radar que mostre "obra nova" sem dizer a data da leitura e a confiança.

## Restrições
- Não há preço real de Pouso Alegre na base. Toda receita vem do que o usuário digita.
- O radar usa Sentinel-2 (10 m): só vê telhado a partir de cerca de 1.000 m² (galpões, conjuntos). Casas isoladas não aparecem. A ficha deve dizer isso.
- A atualização mensal só roda sozinha quando a API e o banco estiverem online.
- Não mexer em `isp-demo/`. Commits só com ok do usuário.

## Abordagens consideradas
- **A. Só radar:** rápido e honesto, mas não responde "compensa?".
- **B. Ficha com resultado + radar mensal (escolhida):** dá a margem que ele olha e mantém o satélite como diferencial, sem inventar preço.
- **C. Esperar base de preços reais:** completo, mas sem dado hoje.

## Decisões
Do usuário: abordagem B com radar mensal; o foco é margem e preço do m²; o construtor é a primeira fonte de preço.

Minhas escolhas (conferir):
- **Cálculo** em função pura em `warehouse_site.py`, com endpoint `GET /api/warehouses/viability`, testado em Python; o front só mostra.
- **Fórmula:** receita = área vendável × preço do m²; custo = área construída × custo do m² + terreno + outros custos; margem = receita − custo, em R$ e em % da receita.
- **Área construída** vem da ficha (CA básico, ou projeção para galpão). **Área vendável** = 85% da construída (editável).
- **Outros custos** (projetos, taxas, comercialização) = 12% da obra (editável).
- **Semáforo da margem:** verde acima de 20%, amarelo de 10% a 20%, vermelho abaixo de 10%, em `config/viability.json`, marcado como referência e não regra.
- **Sensibilidade:** mostrar também a margem se o preço de venda cair 10%.
- **Radar mensal:** comando `radar-monthly` que roda a detecção com a cena mais recente, compara com a leitura anterior e grava `observed_at` e "novo desde a leitura anterior". Agendamento fica para a API online.
- **Menu Construtora:** home, warehouses, map, legal, cases, teams.

## Para quem for construir
- Reaproveitar `buildable_area`, `construction_cost` e `detect-warehouses`.
- Testes: margem com números conhecidos, preço zero ou ausente, limites do semáforo, radar sem leitura anterior.
- Escolher como guardar as leituras do radar (tabela nova ou coluna em `geo.warehouse_footprints`).

## Ajuste durante a execução
- A ficha de terreno traz só a nota sobre o limite do radar (telhados a partir de ~1.000 m²). "Obras novas perto do terreno" na ficha fica para uma próxima versão; o radar aparece no mapa.
- Decisão do executor: `reports` permanece no menu da Construtora (o PDF da ficha usa `window.print`, então pode sair depois).
