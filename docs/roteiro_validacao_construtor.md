# Roteiro de validação com o construtor (2 horas)

Objetivo: saber se a ficha de terreno da Urbia bate com o que ele já viveu na prefeitura e se ele pagaria.
Regra: ele usa sozinho; quem acompanha só anota onde ele trava.

## Antes (quem prepara)
1. Escolher 5 terrenos que ele conhece: 2 bons, 2 ruins, 1 duvidoso. Anotar endereço e área.
2. Conferir 3 fichas contra a Lei 6.476/2021 (zona, coeficiente, taxa de ocupação, recuos).
3. Abrir os 34 galpões "novos" no Google Earth e marcar real / falso / duvidoso.

## Durante
| # | Pergunta | Resposta |
|---|---|---|
| 1 | Abriu "Onde construir" e entendeu o que fazer sem ajuda? (sim/não, onde travou) | |
| 2 | Terreno 1: a zona e o uso permitido batem com a prefeitura? | |
| 3 | Terreno 1: a área que pode construir bate com o projeto aprovado? | |
| 4 | Terreno 2: o risco (água, encosta) bate com o que ele sabe do local? | |
| 5 | O custo de obra (CUB) está na faixa do que ele orça? Diferença em % | |
| 6 | Qual informação falta para decidir comprar o terreno? (preço, aprovação, venda) | |
| 7 | A ficha em PDF serve para mostrar a sócio ou banco? O que faltou? | |
| 8 | Quanto pagaria por ficha? Por mês? | |
| 9 | A margem calculada bate com a sua conta de galpão? (preencha terreno, preço de venda do m² e custo) | |
| 10 | As obras novas do radar são reais? (abra 3 no Google Earth) | |

O construtor amigo só constrói galpão: ele valida o uso industrial. Para residencial e comercial, procure um segundo construtor; esses parâmetros aparecem como não validados.

## Depois
- Erros de zona ou parâmetro: corrigir em `config/plan_director_pouso_alegre.json`.
- Custo fora da faixa: ajustar `config/construction_cost.json` (valor, mês, fonte).
- Anotar os 3 dados que ele pediu e priorizar.
