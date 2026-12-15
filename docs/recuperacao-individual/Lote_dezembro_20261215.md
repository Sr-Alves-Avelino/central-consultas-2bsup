# Lote documental de 15/12/2026

A triagem anterior examinou 494 atas e apontou 48 candidatas. A etapa
atual recuperou os PDFs de dez candidatas cujo total constava do relatório,
excluída a ata de Marabá 384/2026, já cadastrada. Cinco passaram pela
revisão integral e pela simulação de inclusão.

| UASG | Ata | Itens | Sem código | Total registrado |
| --- | --- | --- | ---: | ---: |
| 160495 | 270/2026 | 65 e 88 | 2 | R$ 41.651,70 |
| 160495 | 273/2026 | 17, 33 e 67 | 3 | R$ 86.666,72 |
| 160495 | 284/2026 | 19 | 0 | R$ 4.862,00 |
| 160495 | 281/2026 | 28 e 29 | 0 | R$ 36.960,00 |
| 160168 | 584/2026 | 27 | 0 | R$ 3.250,00 |

O total registrado é de R$ 173.390,42. A simulação levou 48,50 segundos,
leu 1.522 linhas no D1 e planejou 61 comandos SQL para o catálogo.
Nenhum dos nove itens existia no D1. A repetição em SQLite preservou
os itens e gerou zero duplicidades. A simulação fez zero gravações no D1.

A primeira simulação apontou uma divergência na grafia de um fornecedor.
O CNPJ e o nome coincidiram após desconsiderar o ponto final de LTDA.
A segunda simulação confirmou as cinco atas. O checkpoint consultado
registrava 32 atas e 51 itens incluídos, com 491 pendências. Cinco dos
dez PDFs recuperados seguem em revisão documental.

[Triagem](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49432382233)
· [Simulação final](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49623674899)

## Inclusão em produção

A execução autorizada gravou e conferiu os nove itens das cinco atas no
D1 em 15/12/2026. Cinco itens ficaram com código interno zero conforme a
regra de CATMAT opcional. As cinco reconsultas retornaram zero itens
novos. As transações principais reportaram 147 linhas gravadas.

[Execução de produção](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49641141701)

## Reconsulta após a carga

O modo `--verify-existing` da rotina operacional cruza as fontes oficiais
com os itens já cadastrados e com as evidências salvas no D1. A conferência
abrange número do item, CNPJ, preço decimal, código, quantidade registrada,
unidade de fornecimento e permissão de adesão. A reconsulta confirmou os
nove itens das cinco atas, cinco sem CATMAT, com zero inclusões propostas e
zero gravações.

A triagem documental passou a agrupar as falhas de tabela por motivo,
incluindo ausência de linhas reconhecidas, numeração repetida e contagem
acima do limite suportado pelo formato geral.

[Reconsulta em leitura](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49643452353)
