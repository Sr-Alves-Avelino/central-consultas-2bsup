# Participações GCALC — UASG 160494

A coleta GCALC integra **Atualizar dados diariamente**, às 3h de Brasília
(`0 6 * * *` UTC), sujeita a atrasos e à fila compartilhada. O workflow
**Atualizar participações GCALC** permanece disponível apenas manualmente. Consulta diretamente o Compras.gov.br;
não usa o site descontinuado nem escreve por uma rota pública do aplicativo.

O levantamento cobre as 15 gerenciadoras de `lib/participations.ts`, começando
por 160488, e inícios de vigência nos últimos 730 dias. Para cada item vigente,
percorre todas as páginas das unidades. Só confirma tipo PARTICIPANTE,
UASG 160494, fornecedor identificado e correspondente, sem exclusão.
O documento do fornecedor é separado do nome antes de comparar; números na
razão social não alteram o documento. Linhas que diferem somente em metadados
de catálogo não duplicam uma participação. Quantidades conflitantes ou
fornecedor ausente geram pendência, preservando a confirmação anterior.

Valores decimais, descrições, quantidade registrada e saldo informado são
preservados. Esses saldos são os declarados na fonte na data individual de
conferência; não representam reserva ou garantia de disponibilidade.

Os itens confirmados são salvos individualmente em snapshots `participation:`.
O resumo `participants` e o progresso são atômicos com a confirmação. A aplicação
lê os registros individualizados, filtra vigência, exclusão, UASG e fornecedor,
e mantém os filtros locais e agrupamento por pregão/ata. É necessário publicar
essa versão do Worker para exibir o novo armazenamento. O painel mostra o
levantamento parcial enquanto houver páginas ou tentativas pendentes.

Falhas de item são isoladas após duas tentativas; HTTP 429 e `Retry-After`
pausam a coleta. A conclusão também reconfere registros anteriormente confirmados
que a descoberta deixou de retornar. Ausência na descoberta, isoladamente,
nunca apaga uma confirmação. Somente a leitura completa das unidades do item
pode retirar esse snapshot público; falhas preservam os dados. Snapshots de
atas próprias e o catálogo federal não são alterados pela coleta GCALC.

Cada transação tem no máximo 500 KB; descrições não são truncadas. O progresso
e o diário de medição ficam no D1. Uma resposta perdida do D1 bloqueia repetição,
mesmo em outro dia. Divergência de totais entre páginas bloqueia a conclusão
do recorte para revisão. Há limites de 5 horas, 30 mil etapas por execução e
450 MB de armazenamento observado. O processo retoma do checkpoint em execuções
posteriores. Concluir um recorte antigo não marca o módulo como atualizado hoje.

O agendamento usa orçamento operacional gratuito: 20 mil gravações por dia UTC,
reserva de 5 mil, compartilhado com a carga inicial e as atas próprias. Pode
precisar de vários dias para completar a descoberta; agendamento diário não
garante que todo o recorte seja reconferido em 24 horas. No plano pago ativo,
uma execução manual pode selecionar `paid` (5 milhões de gravações operacionais
compartilhadas no dia). `pilot` limita a 20 etapas; `full` permite continuar até
os limites. O campo não altera a assinatura nem impõe teto à fatura da conta.
O retorno ao gratuito requer conferir o consumo real de manutenção.

Inspeção sem gravação: `python tools/refresh_participants.py`.
Execução autenticada: `python tools/refresh_participants.py --apply`.
Credencial somente no segredo GitHub já existente.

O catálogo federal de possíveis adesões ainda depende de outra rotina de
reconciliação/coleta incremental. Sua carga inicial concluída não representa
atualização automática das fontes.

Referência: [Swagger oficial Compras.gov.br](https://dadosabertos.compras.gov.br/swagger-ui/index.html),
`2_consultarARPItem` e `3_consultarUnidadesItem`, módulo ARP.

## Validação e primeira execução

Os 53 testes Python, os testes Node de busca/participações, TypeScript e build
passaram localmente e no GitHub. A revisão do proprietário autorizou explicitamente
publicar a nova versão do site. A publicação [48210341343](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48210341343)
concluiu com sucesso.

O piloto [48210060231](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48210060231)
confirmou 19 registros, sem pendências, e pausou no limite de 20 etapas. O site
mostrou 19 itens da ata 00058/2025, pregão 90008/2025, UASG 160488, com participação
da UASG 160494, fornecedor, preço, quantidade e saldo. O item 1 exibiu preço
R$ 3,47 e quantidade/saldo informado de 500. Isto é uma conferência pontual,
não conclusão do levantamento das 15 gerenciadoras.

A continuação [48210674776](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48210674776)
foi iniciada em modo full/paid, retomando o checkpoint do piloto. O estado vigente
deve ser consultado no site e nos logs; não tratar o início da execução como
carga concluída. A reconciliação federal continua pendente.

Linhas de descoberta sem número de item são isoladas como pendências por ata,
sem impedir os candidatos válidos da mesma página. A ata é consultada novamente
no endpoint de itens antes de tentar confirmar unidades. Um identificador não é
inventado. O caso real da ata 00017/2026 (UASG 160462) motivou essa proteção.
Esperas de Retry-After não consomem a quantidade de etapas configurada.
