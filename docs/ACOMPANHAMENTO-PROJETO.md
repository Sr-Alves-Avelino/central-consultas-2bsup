# Acompanhamento permanente — Central de Consultas 2º B Sup

Atualizado em 15/12/2026. Registro de continuidade autorizado pelo usuário. Esta é uma consolidação inicial, não a reprodução da tabela original de prioridades, que ainda não foi localizada.

## Diretrizes acordadas
- Priorizar inclusão de atas faltantes publicadas de 10/10 a 09/12/2026; revisar registros existentes depois.
- Somente atas federais vigentes com adesão confirmada; verificar por item, sem inferir saldo disponível.
- Preservar registros válidos, evitar duplicação e não inventar campos.
- Atualização automática diária às 03h de Brasília, sem intervenção manual ou dependência de IA para a rotina.
- Base oficial para carga inicial e cruzamento PNCP/Compras para incrementais.

## Quadro provisório de prioridades
A ordem abaixo é proposta para continuidade, não uma ordem original confirmada.

| ID | Melhoria | Estado / evidência |
|---|---|---|
| M01 | Diagnóstico individual com etapa, campo e motivo | Implementação documentada; PR #2 aplicado |
| M02 | Classificação oficial N (não se aplica) | Correção documentada; não incluir como federal |
| M03 | Aceitar variantes URL/url do PNCP | Causa relatada em 11/12; conferir implementação e testar |
| M04 | Correspondência exata PNCP/Compras e recuperação de itens | Proteções documentadas; cobertura real ainda incompleta |
| M05 | Paginação mutável e retomada de dias adiados | Implementação documentada; conclusão do bloco não confirmada |
| M06 | Retentativas e tratamento de respostas incompletas | Implementação documentada; validar execução real |
| M07 | Consolidar bloco e reprocessar pendências sem duplicação | Em andamento conforme último relatório recuperado |
| M08 | Validar automação integral da atualização diária | Pendente de comprovação ponta a ponta |

## Histórico de evidências
- 09/12: documentação registra 119 testes locais aprovados na correção de erros individuais; inspeção ampliada de 86 entradas, 25 sem correspondência e 61 fora do recorte. Não são novas inclusões.
- 11/12: relato histórico de 411 erros, 410 associados à variante URL maiúscula; validação de itens não comprovada.
- 15/12: último relatório recuperado informa 37 atas e 60 itens incluídos acumulados; 486 entradas pendentes (485 revisão de itens, 1 transporte), não necessariamente atas únicas. Dois dias completos; cursor 03/12 página 3; divergências em 04 e 07–09/12; scanComplete=false. Dados relatados, não reconferidos diretamente no D1 nesta sessão.
- Teste de 79 atas mencionado pelo usuário: resultado e evidência ainda não localizados. Não atribuir taxa de sucesso ou inclusões a esse teste sem relatório.

## Próxima ação
Conferir código, commits, workflows e artefatos recentes para reconciliar o quadro acima e localizar o teste de 79 atas. Executar testes de leitura antes de novas gravações. Não alterar a produção nesta etapa documental.

## Protocolo de continuidade
Antes de implementar, ler este documento e as referências abaixo. Após cada rodada, registrar data, commit, método, tamanho da amostra, atas únicas examinadas, recuperadas, efetivamente gravadas, itens gravados, pendências por causa, testes e próximo passo. Distinguir simulação de produção. Não declarar concluído sem evidência. Atualizar prioridades após decisão do usuário; manter histórico de decisões.

## Referências internas
- [Consolidação do bloco](consolidacao-bloco-2026-12-09.md)
- [Correção de erros individuais](correcao-erros-individuais-2026-12-09.md)
- [Tratamento de respostas incompletas](tratamento-respostas-incompletas.md)
- [Arquitetura](arquitetura-sincronizacao-duas-frentes.md)

## Atualização 15/12/2026 — triagem integral
- [Inspeção API](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49673906118): 486 examinadas, 484 sem correspondência Compras, 1 HTTP 500, 1 fora do escopo; zero gravações.
- [Triagem documental](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49679571046): 486 examinadas em 782,18 s, zero gravações. 268 revisão de tabelas, 61 cláusulas de adesão, 40 candidatas cruzadas, 38 documento/OCR, 28 versões, 18 conflito/restrição, 13 homologação, 8 localidade, 6 valores, 3 sem total, 2 permissão por item, 1 fora do escopo. [Artefato](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49679571046/artifacts/16946059082).
- PR #5 confirma implementação URL/url (M03); PR #7 preserva avanço da varredura. CSV histórico de 176 atas: 34 com linhas extraídas, 184 linhas; não equivale a inclusão.
- Próxima prioridade proposta: validar individualmente as 40 candidatas antes de gravar; depois agrupar as 268 por padrão documental. Nenhuma nova alteração funcional nesta rodada.
