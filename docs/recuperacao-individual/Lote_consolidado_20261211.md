# Lote consolidado de candidatas

Foram revisadas 15 atas. Onze têm um único item confirmado na própria
ata e passaram na simulação. O relatório abaixo apresenta preço e
quantidade registrados, sem estimar saldo para adesões.

| UASG | Ata | Item | Quantidade | Preço unitário | CATMAT |
|---|---|---:|---:|---:|---:|
| 135014 | 132/2026 | 3 | 4 | R$ 85.000,00 | 105570 |
| 135014 | 134/2026 | 12 | 15 | R$ 3.374,37 | 484132 |
| 135014 | 136/2026 | 6 | 1 | R$ 2.508,51 | 263849 |
| 160445 | 115/2026 | 79 | 550 | R$ 6,10 | — |
| 160445 | 117/2026 | 6 | 250 | R$ 3,48 | — |
| 160445 | 120/2026 | 49 | 56 | R$ 65,00 | — |
| 160445 | 125/2026 | 5 | 195 | R$ 13,80 | — |
| 160445 | 126/2026 | 36 | 2.250 | R$ 1,05 | — |
| 160206 | 129/2026 | 5 | 3 | R$ 460,44 | 606828 |
| 160488 | 96/2026 | 231 | 97.741 | R$ 5,99 | 465549 |
| 160168 | 884/2026 | 24 | 10.000 | R$ 0,15 | 392369 |

Valor total registrado de R$ 994.392,47. A
[simulação 48845060239](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48845060239)
confirmou os 11 itens ausentes no D1, cinco sem CATMAT e zero
duplicidades em SQLite. A repetição manteve os itens estáveis.
Foram planejadas 99 instruções SQL, incluindo controles, e
foram lidas 1.548 linhas do D1, sem gravações. A análise levou 69 s.

Quatro atas ficaram em revisão antes da simulação:

- `00394452000103-1-020265/2026-000003`, item 14. O PDF mistura descrição
  de absorvente de óleo e identificação de limpador multiuso.
- `00394452000103-1-020265/2026-000005`, item 10. A descrição indica 50 L
  e a coluna do modelo indica 60 L.
- `00394452000103-1-021912/2026-000005`, item 20. O PDF indica
  compatibilidade Brother e o PNCP descreve equipamento Pantum.
- `00394452000103-1-022501/2026-000005`, item 27. O PDF indica teste
  qualitativo por imunocromatografia e o PNCP descreve análise
  quantitativa por quimioluminescência.

## Publicação autorizada

A [primeira execução](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48846127124)
gravou a primeira ata e parou na comparação textual do preço.
A rotina passou a comparar valores decimais. A
[retomada](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48846530404)
conferiu a ata já gravada sem reinserção e publicou as outras dez.
O D1 confirmou os 11 itens, cinco com CATMAT não informado.
As 11 reconsultas retornaram delta zero. As dez inclusões da retomada
mediram 250 linhas gravadas, incluindo controles. Os 173 testes
Python passaram na retomada.
