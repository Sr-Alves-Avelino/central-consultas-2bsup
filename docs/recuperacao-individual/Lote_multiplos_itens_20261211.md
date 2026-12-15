# Primeira revisão de atas com múltiplos itens

Foram conferidas três candidatas, com doze itens nas tabelas.
A ata 384/2026 do Hospital de Guarnição de Marabá passou na revisão
da lista integral e da cláusula 4.1, ambas na página 2.

| Item | Unidade | Quantidade registrada | Preço unitário | CATMAT |
|---|---|---:|---:|---:|
| 19 | Teste | 100 | R$ 21,78 | 437626 |
| 23 | Pacote com 100 conjuntos | 50 | R$ 199,90 | 427286 |

A [simulação 48848414207](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48848414207)
confirmou a ata ausente do catálogo e os dois itens estáveis na
repetição em SQLite, sem duplicidade. Foram lidas 1.526 linhas no D1
e previstas 13 instruções SQL. O ensaio fez zero gravações.

Duas atas permaneceram em revisão:

- `00394452000103-1-020262/2026-000007`, 2º Centro de Geoinformação.
  O item 6 aparece como alicate reto de 6 a 7 polegadas no PDF e
  curvo de 5 polegadas no PNCP. O item 157 tem bitola e tipo de
  fixação divergentes nas duas fontes.
- `00394452000103-1-021891/2026-000004`. A tabela registra a dimensão
  de 120 cm no item 29, mas a descrição do PNCP indica cerca de
  90 × 90 cm. A divergência permanece pendente.

## Ampliação da simulação

A nova amostra inclui Marabá 384/2026 (itens 19 e 23) e duas atas da
Universidade Federal Rural do Semi-Árido, UASG 153033, pregão 18/2026.
A ata 148/2026 registra uma impressora Braille a R$ 24.989,22 no
item 3. A ata 149/2026 registra 40 transceptores a R$ 480,00 no
item 4. A ata 150/2026 ficou pendente porque a velocidade das portas
e o orçamento de alimentação PoE do switch no PDF divergem do PNCP.

A [simulação 49611178145](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49611178145)
confirmou três atas ausentes do D1, quatro itens aptos e nenhuma
duplicidade na repetição. O total registrado é R$ 56.362,22.
Foram previstos 31 comandos SQL e lidas 1.528 linhas, sem gravações.
O lote segue reservado para consolidação e autorização posterior.

## Inclusão autorizada em 15/12/2026

O D1 recebeu os quatro itens revisados em três atas. A conferência
confirmou os itens 19 e 23 de Marabá 384/2026, o item 3 da UFERSA
148/2026 e o item 4 da UFERSA 149/2026. A reconsulta das duas atas da
UFERSA retornou zero itens novos. Marabá já estava gravada na primeira
execução e foi confirmada sem nova gravação na retomada.

O D1 armazena 199,90 como 199.9. A conferência posterior agora compara
o valor decimal. A execução ficou registrada na branch operacional.

[Primeira gravação](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49622018652)
· [Retomada e conferência no D1](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49622294204)
