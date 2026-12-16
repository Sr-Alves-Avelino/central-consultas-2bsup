# Lote de atas recuperadas pela leitura de tabelas

Nove atas e 14 itens foram revisados nos PDFs oficiais. As quatro atas
da UTFPR da contratação 75101873000190-1-000542/2026, sequenciais 39, 40,
52 e 53, restringem adesão a órgãos vinculados ao Ministério da Educação.
A cláusula consta na página 2 das duas primeiras e na página 1 das duas
últimas. A triagem registra a restrição antes de cruzar os itens.

| UASG | Ata | Itens | Valor registrado |
| --- | --- | --- | ---: |
| 160416 | 87/2026 | 17, 36, 64 e 107 | R$ 37.490,00 |
| 160399 | 334/2026 | 38 e 39 | R$ 120.000,00 |
| 781000 | 72/2026 | 1 e 2 | R$ 179.850,00 |
| 112408 | 416/2026 | 17 | R$ 26.000,00 |
| 158719 | 16/2026 | 4 | R$ 16.380,00 |

A simulação considerou aptas as cinco atas e os dez itens, com total
registrado de R$ 379.720,00. Oito itens ficaram sem CATMAT confirmado.
Os dez estavam ausentes do D1. A repetição em SQLite preservou os
itens com zero duplicidades. Foram planejados 65 comandos SQL para o
catálogo. A simulação levou 37,13 segundos, leu 1.612 linhas do D1 e
fez zero gravações.

O checkpoint lido registrava 37 atas e 60 itens incluídos, com 536
pendências. Nos 12 casos que já haviam ficado pendentes na amostra
de 21, o primeiro diagnóstico registrou cinco sem total único
identificado, quatro sem colunas identificadas, dois sem fornecedor
único na seção e um sem número de item identificado.

[Simulação do lote](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49838778997)

## Inclusão em produção em 16/12/2026

A publicação autorizada incluiu e conferiu cinco atas e dez itens no D1.
Oito itens ficaram sem CATMAT confirmado. A reconsulta de todas as atas
retornou zero itens novos. As transações principais reportaram 151
linhas gravadas.

[Execução de produção](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49841788300)
