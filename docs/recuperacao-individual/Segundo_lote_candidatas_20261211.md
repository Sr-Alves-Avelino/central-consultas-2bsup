# Segundo lote de candidatas revisadas

As três atas da Embrapa, UASG 135014 e pregão 56/2026, têm um único
item na tabela da própria ata. A verificação conferiu a cláusula 4.1,
os totais e os resultados oficiais. Os manifestos registram as páginas
e os hashes dos PDFs.

| Ata | Item | Quantidade registrada | Preço unitário | CATMAT |
|---|---:|---:|---:|---:|
| 132/2026 | 3 | 4 | R$ 85.000,00 | 105570 |
| 134/2026 | 12 | 15 | R$ 3.374,37 | 484132 |
| 136/2026 | 6 | 1 | R$ 2.508,51 | 263849 |

A [simulação 48839519965](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48839519965)
confirmou as três atas ausentes do catálogo e prontas para inclusão.
A repetição em SQLite manteve as linhas de itens estáveis, sem
duplicidades. Cada caso previu nove instruções SQL. Foram 1.548 linhas
lidas no D1, zero gravações e 21,57 s de análise. O checkpoint indicou
18 atas e 36 itens incluídos na carga prioritária, com 504 pendências.
