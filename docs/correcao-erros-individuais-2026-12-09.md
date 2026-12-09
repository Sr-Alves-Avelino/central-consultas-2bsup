# Erros individuais de inclusão — 09/12/2026

## Causas reproduzidas nas fontes oficiais

A investigação consultou 12 candidatas reais da primeira página de atualizações
PNCP de 09/12, com publicação no bloco autorizado. Não houve acesso autenticado
à fila D1 nesta sessão; essa amostra não equivale ao inventário das 145 pendências.
Nenhuma gravação no catálogo foi realizada.

1. **Código oficial N ignorado pelo programa.** CIS-AMUREL
   (`02715882000105-1-000057/2026-000006`) e CINCATARINA
   (`12075748000132-1-000076/2026-000022`) retornam `orgaoEntidade.esferaId=N`
   tanto no detalhe da ata como na compra. O cadastro Compras, consultado com
   CNPJ exato e status ativo/inativo, retorna zero órgãos nesses casos.
   O programa aceitava somente F/E/M/D; produzia assim uma falsa pendência de
   classificação. O manual PNCP define N como **Não se aplica**. No recorte
   exclusivamente federal, N é uma classificação oficial fora do recorte,
   não uma autorização para inferir F. O CIS-AMUREL também retorna
   `possibilidadeAdesao=false`, evidência suficiente para exclusão antecipada.
2. **Ausência de correspondência entre fontes, e não campo ausente.**
   Ministério da Defesa (`03277610000125-1-000387/2026-000012`, UASG 112408)
   e IFBA (`10764307000112-1-000361/2025-000004`, UASG 158410) retornam
   esfera F, vigência corrente e adesão permitida no detalhe PNCP. O Compras
   retornou zero nas consultas `1.1_consultarARP_Id`, `1_consultarARP`
   por UASG e início exato de vigência, e `2.1_consultarARPItem_Id`.
   Uma nova consulta à primeira ata retornou HTTP 503; isso é uma falha de
   serviço distinta da resposta vazia observada anteriormente.
   Não há evidência para atribuir a ausência a atraso, filtro incorreto ou
   cadastro errado: a OpenAPI confirma os parâmetros utilizados.

O arquivo `diagnostico-casos-reais-2026-12-09.json` contém a reconsulta de quatro
casos com o código corrigido, somente com identidades públicas, nomes de campos,
contagens e estados. Não contém documentos de fornecedores, descrições ou preços.

## Alterações preparadas

- Reconhecer N na ata, compra, cadastro alternativo e cache do órgão, sem
  incluí-lo entre órgãos federais. Campo vazio ou valor desconhecido continua
  pendente; não se presume classificação pelo nome do órgão.
- Cancelamento, negativa explícita de adesão ou vigência válida fora do período
  atual dispensam chamadas de classificação. Datas inválidas não são presumidas.
- Separar ausência de ata, correspondência múltipla, UASG inválida, página parcial,
  identidade divergente, divergência de itens, campo inválido, JSON inválido,
  falha de transporte e cada status HTTP.
- Salvar `errorCode`, `stage` e `details` na pendência e no cursor; manter a
  mensagem legível, próxima tentativa e número de tentativas. Os detalhes
  registram endpoint, campo e contagens, sem payloads comerciais.
- Usar códigos estruturados no diagnóstico agregado, preservando leitura de
  pendências antigas que ainda têm apenas a mensagem.
- Disponibilizar inspeção individual de leitura: consulta as pendências salvas,
  reavalia cada identidade e gera relatório incremental. A amostra padrão
  distribui os casos por categoria, e `--limit` permite analisar todo o inventário.
  O relatório distingue total encontrado, total examinado e inventário completo.
  HTTP 429 ou Retry-After interrompe a inspeção, sem contornar espera da fonte.

## Limites e aplicação

Os registros federais sem correspondência no Compras continuam pendentes com
motivo específico. Não se associam todos os itens de uma compra a uma ata por
suposição; a publicação exige identidade e completude verificáveis.

As pendências antigas ganham detalhes quando forem reconsultadas; esta mudança
não reescreve retrospectivamente as evidências que não foram coletadas.

As correções e a inspeção estão preparadas para revisão. A tentativa de enviar
diretamente à branch principal foi bloqueada pela revisão automática. Não se
aplicaram alterações no banco, nem se alteraram cobrança, janela paga ou limites.
A inspeção autenticada da fila e a retomada com o código corrigido dependem da
aplicação desta mudança. Os testes locais passam em 115 casos, incluindo avanço
após uma ata de esfera N e persistência dos novos detalhes na pendência.

## Referências oficiais

- [Manual PNCP — domínio esferaId, inclusive N](https://www.gov.br/pncp/pt-br/pncp/manuais/versoes-anteriores-do-manual-do-pncp/ManualdeIntegraoPNCPVerso2.2.7.pdf/@@display-file/file)
- [OpenAPI Compras](https://dadosabertos.compras.gov.br/v3/api-docs)
- [Detalhe CIS-AMUREL](https://pncp.gov.br/api/pncp/v1/orgaos/02715882000105/compras/2026/57/atas/6)
- [Detalhe CINCATARINA](https://pncp.gov.br/api/pncp/v1/orgaos/12075748000132/compras/2026/76/atas/22)
- [Detalhe Ministério da Defesa](https://pncp.gov.br/api/pncp/v1/orgaos/03277610000125/compras/2026/387/atas/12)
- [Detalhe IFBA](https://pncp.gov.br/api/pncp/v1/orgaos/10764307000112/compras/2025/361/atas/4)
