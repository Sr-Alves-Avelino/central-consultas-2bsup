# Primeiro lote de candidatas revisadas

A amostra reúne três atas com um único item na tabela registrada.
A revisão conferiu a lista completa, o preço, a quantidade e a
cláusula de adesão de cada ata. Os manifestos registram o hash do PDF,
a página da cláusula e a descrição do item.

| Ata | Identificador PNCP | Item | Quantidade registrada | Preço unitário | CATMAT |
|---|---|---:|---:|---:|---:|
| Embrapa 131/2026 | 00348003000110-1-001337/2026-000001 | 15 | 1 | R$ 196.500,00 | 302127 |
| Hospital de Guarnição de Marabá 484/2026 | 00394452000103-1-022501/2026-000004 | 20 | 50 | R$ 12,00 | 623111 |
| 20º Batalhão de Infantaria Blindado 84/2026 | 00394452000103-1-014037/2026-000037 | 108 | 900 | R$ 5,80 | Sem código confirmado |

A [simulação 48830406331](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48830406331)
confirmou as três atas ausentes no catálogo, cada uma com um item
apto. Foram lidas 1.554 linhas no D1, com zero gravações e 24,22 s
de análise. Cada ata teve nove instruções SQL previstas. Em SQLite,
as repetições mantiveram os itens iguais e sem duplicidade. Três
alterações auxiliares foram contabilizadas por repetição em cada
simulação, separadas das linhas de itens. O resultado deixa o lote
preparado para autorização específica de inclusão.

## Publicação autorizada

A [execução 48833789161](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48833789161)
incluiu os três itens em 11/12/2026. O D1 confirmou os códigos
302127 e 623111 e o código interno 0 no item 108 (CATMAT não informado).
As três transações registraram 76 linhas gravadas, incluindo as de
controle. Cada reconsulta retornou delta zero e confirmou a
idempotência do item publicado. Os 172 testes Python passaram.
