# Caso resolvido quanto ao acesso aos dados: IFBA, ata 6/2026

- Identificador: `10764307000112-1-000361/2025-000004`.
- Gerenciadora: UASG 158410 — IFBA/Campus Eunápolis.
- Pregão no documento da ata: 90009/2025. O campo número da compra no PNCP apresenta `9`; essa diferença fica registrada, sem alterar o identificador PNCP da compra.
- Fornecedor da ata: INOVARE GOURMET LTDA — CNPJ 31.206.933/0001-63.
- A tabela integral da ata contém seis itens, nas páginas 1–2. O Termo de Referência informa os respectivos CATMAT.

| Item | Material (resumo) | CATMAT | Unidade na ata | Quantidade registrada | Preço registrado | Total |
| --- | --- | --- | --- | ---: | ---: | ---: |
| 20 | Copo escolar em aço inox, 200 ml | 422019 | UND | 600 | R$ 5,65 | R$ 3.390,00 |
| 36 | Faca chef profissional, 10 polegadas | 431290 | UND | 4 | R$ 17,74 | R$ 70,96 |
| 37 | Faca chef profissional, 8 polegadas | 357200 | UND | 6 | R$ 15,52 | R$ 93,12 |
| 38 | Faca chef profissional, 6 polegadas | 282595 | UND | 6 | R$ 14,10 | R$ 84,60 |
| 50 | Faca de mesa em aço inox | 270149 | PACOTE (12 UND) | 25 | R$ 36,28 | R$ 907,00 |
| 59 | Espátula curva profissional em aço inox | 328792 | UND | 2 | R$ 18,49 | R$ 36,98 |
| **Total** | | | | | | **R$ 4.582,66** |

## Conferência executada

1. A lista de itens veio da própria ata, não de todos os itens do pregão.
2. O documento da ata e o TR foram baixados dos links oficiais vinculados no PNCP. Seus SHA-256 estão no manifesto de revisão.
3. Para cada um dos seis itens, o detalhe e os resultados do PNCP foram consultados pelo número exato. O fornecedor, o preço homologado, o quantitativo e o total correspondem à tabela da ata.
4. Cada CATMAT foi conferido na mesma linha do respectivo item no TR. O campo equivalente do JSON do PNCP veio nulo; não se preencheu por semelhança textual.
5. As descrições detalhadas da ata foram preservadas no arquivo recuperado. Descrições genéricas do catálogo estruturado apresentam diferenças e não substituem a especificação contratada.
6. O preço usado é o registrado/homologado. Por exemplo, no item 20 o estimado é R$ 6,00 e o registrado é R$ 5,65. O programa rejeita divergência entre resultado e documento revisto.
7. A soma dos seis totais é R$ 4.582,66, igual ao total geral da ata.

## Resultado e limites

Os seis registros foram recuperados, cruzados e normalizados no arquivo
`ifba-ata-6-2026-recovered.json`. **Não foram publicados no banco.**
A varredura continua pausada por determinação do usuário. O procedimento é
individual e exige revisão integral do documento de cada ata; não permite
associar todos os itens de um pregão a uma única ata.

Quantidade registrada não confirma saldo disponível para adesão. A validação
foi feita com respostas oficiais obtidas nesta sessão; eventual publicação
posterior deve reconferir cancelamento, vigência e permissão na fonte.

## Fontes oficiais efetivamente acessadas

- [Documento da ata](https://pncp.gov.br/pncp-api/v1/orgaos/10764307000112/compras/2025/361/atas/4/arquivos/1)
- [Termo de Referência](https://pncp.gov.br/pncp-api/v1/orgaos/10764307000112/compras/2025/361/arquivos/4)
- [Detalhe da ata](https://pncp.gov.br/api/pncp/v1/orgaos/10764307000112/compras/2025/361/atas/4)
- [Exemplo: detalhe do item 20](https://pncp.gov.br/api/pncp/v1/orgaos/10764307000112/compras/2025/361/itens/20)
- [Exemplo: resultados do item 20](https://pncp.gov.br/api/pncp/v1/orgaos/10764307000112/compras/2025/361/itens/20/resultados)

## Reprodução local, sem gravação no banco

```bash
python tools/recover_reviewed_ata.py \
  --manifest docs/recuperacao-individual/ifba-ata-6-2026-manifest.json \
  --cache /caminho/para/respostas-e-documentos-oficiais \
  --output /caminho/para/arquivo-revisado.json
```

O cache contém os arquivos originais indicados em `cacheFiles`, os detalhes de
cada item e seus resultados. Documentos ou preços divergentes interrompem a
validação. A cópia privada dos PDFs não foi publicada no repositório: o relatório
fornece os links oficiais e as impressões digitais dos documentos usados.
