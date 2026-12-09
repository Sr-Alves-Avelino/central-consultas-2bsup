# Atualização das atas gerenciadas — UASG 160494

A coleta consulta o Compras.gov.br diretamente, sem usar o site anterior.
O agendamento está em **Atualizar dados diariamente**, `0 6 * * *` UTC,
às 3h de Brasília. **Atualizar atas do batalhão** permanece apenas manual.
O GitHub pode atrasar o início. Não há coleta disparada por visitantes do site.

Percorre todas as páginas de atas com término entre a data da coleta e os
729 dias seguintes, em duas janelas de 365 dias. Mantém somente atas vigentes
da UASG 160494, não excluídas. Depois consulta os itens de cada ata. Não aplica
o filtro de adesão às atas próprias. Uma compra continua agrupada em um card.

As atas e os itens são validados por identificador, UASG, duplicação, paginação
e contagem. Valores decimais e descrições são preservados. A lista principal
só é substituída após conferir todos os detalhes. Uma falha não apaga os dados
anteriores nem permite marcar a coleta como completa. As contagens representam
o recorte da API, não garantia de completude de todos os sistemas oficiais.

O progresso e a medição ficam no D1. A rotina retoma no próximo agendamento se
parar por tempo, orçamento ou falha da fonte. Respeita `Retry-After`; sem esse
cabeçalho espera pelo menos cinco minutos antes de nova tentativa. O workflow
diário não insiste em uma fonte indisponível. Uma resposta perdida do D1 bloqueia
repetição até a medição ser reconciliada. Mudanças na contagem entre páginas
bloqueiam a conclusão para revisão, preservando o último levantamento.

Compartilha o grupo `cloudflare-publication` com os outros escritores. O modo
diário usa orçamento operacional de 20 mil gravações, descontando a carga inicial
do mesmo dia UTC, com reserva de 5 mil. A primeira execução manual pode usar
`paid`, orçamento de 5 milhões, enquanto o plano pago estiver ativo. Esse campo
não contrata, renova ou cancela assinatura. O agendamento sempre usa `free`.
O script limita cada transação a 500 KB e interrompe ao observar 450 MB no D1.
Não trunca dados para fazê-los caber.

Comando de inspeção (sem gravação): `python tools/refresh_own.py`.
Execução autenticada: `python tools/refresh_own.py --apply`.
Credencial somente no segredo GitHub já existente.

Esta rotina atualiza **atas gerenciadas**. Não atualiza o catálogo federal de
possíveis adesões nem descobre participações GCALC. Esses módulos continuam
com cobertura e datas independentes.

Referência técnica: [Swagger oficial](https://dadosabertos.compras.gov.br/swagger-ui/index.html),
endpoints `1.2_consultarARP_FimVigencia` e `2.1_consultarARPItem_Id` do módulo ARP.

## Primeira execução confirmada

A execução [48207211539](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48207211539)
terminou com sucesso em 08/12/2026 às 22h45 de Brasília: 50 atas e 50 detalhes
conferidos. O site mostrou 50 atas agrupadas em 4 pregões. A ata 35001/2025,
do pregão 90035/2025, exibiu os 13 registros de itens e fornecedores.
Os 43 testes Python e a validação completa da aplicação passaram no GitHub.
O agendamento está na branch principal, sem depender de publicação da interface.
