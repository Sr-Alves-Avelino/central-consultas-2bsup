# Piloto real da recarga — 09/12/2026, 22h16 de Brasília

A ata 6/2026 do IFBA (PNCP `10764307000112-1-000361/2025-000004`)
foi incluída no banco de produção com seis itens. A busca nativa de ARP foi
tentada primeiro; a recuperação alternativa usou os documentos revisados,
seus hashes, os resultados homologados e a elegibilidade atual no PNCP.

| Item | CATMAT | Preço gravado |
| --- | --- | ---: |
| 20 | 422019 | R$ 5,65 |
| 36 | 431290 | R$ 17,74 |
| 37 | 357200 | R$ 15,52 |
| 38 | 282595 | R$ 14,10 |
| 50 | 270149 | R$ 36,28 |
| 59 | 328792 | R$ 18,49 |

A conferência posterior encontrou os seis registros. O diário confirmou 49
linhas gravadas na transação, incluindo índices e controles. Uma segunda
consulta às fontes produziu delta zero: não foram necessárias novas inclusões.
Os testes automatizados também verificam repetição sem duplicações.

[Execução e evidência do piloto](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48446918285)

## Método implantado

- Consultar a API estruturada primeiro.
- Somente diante de falhas específicas de ausência/completude, procurar uma
  revisão documental completa e vinculada ao identificador exato da ata.
- Reconferir os PDFs por SHA-256 e os itens/resultados atuais no PNCP.
- Bloquear documentos alterados, fornecedor ambíguo, preço/quantidade divergente
  ou falta de revisão da lista integral de itens.
- Guardar a origem da recuperação e as observações disponíveis em registro de
  auditoria. Ausência de informação no campo estruturado não confirma ausência
  de notas no documento; estas continuam exigindo validação própria.
- Atualizar dados, contadores, pendência e diário na mesma transação.

A integração alternativa está disponível na recarga. Atualmente existe uma
revisão completa cadastrada: a ata do IFBA usada no piloto. As demais atas com
retorno vazio ficam com o código `document_item_review_required`, sem atribuir
itens de um pregão à ata por suposição. O piloto não comprova recuperação integral
das 75 atas nem observações completas de todos os modelos.

A retomada mantém os limites de consumo e o fim da aceleração paga previamente
autorizados. Não altera assinatura ou cobrança. A rotina posterior continua
com o perfil gratuito previsto no projeto.
