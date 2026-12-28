# Atualização automática do catálogo federal

O workflow **Atualizar dados diariamente** inicia às 3h de Brasília
(`0 6 * * *` UTC). Executa, em sequência: atas próprias, catálogo federal,
participações GCALC. O início pode atrasar por disponibilidade do GitHub ou
pela fila compartilhada `cloudflare-publication`. Os agendamentos separados
foram substituídos por esta rotina única: o GitHub pode descartar execuções
pendentes quando vários workflows disputam o mesmo grupo. Os workflows
anteriores continuam disponíveis manualmente, sem cron.

## Recuperação inicial e rotina posterior

A recuperação federal começa na data real da fonte (`sourceAt`/manifesto),
10/10/2026 na base inicial, incluindo esse dia. Não presume que carregar os
arquivos antigos tenha atualizado as fontes. Percorre todas as páginas de
`/api/consulta/v1/atas/atualizacao`, dia a dia, até a data de início do ciclo.
Depois reconfere as atas salvas ainda vigentes até o maior identificador
existente no início do ciclo. Novas execuções retomam o checkpoint.

Um novo ciclo revisita os últimos três dias do ciclo anterior e continua até
o dia atual. Alterações exclusivas de itens podem não aparecer na atualização
da ata no PNCP; por isso a reconciliação das atas salvas é necessária. Mesmo
ao concluir o ciclo, a cobertura global permanece explicitamente parcial:
não há garantia de completude de todos os sistemas oficiais. `syncThrough`
registra apenas o último dia cujas páginas foram percorridas, e não uma
garantia de reconferência de todos os itens nessa data.

Para continuar a carga já autorizada, há um encadeamento único: quando a
execução GCALC **48215678043** terminar com sucesso, o workflow atualiza as
atas próprias e inicia a recuperação federal em modo `full/paid`. A primeira rodada e até onze continuações sequenciais usam até 90 minutos
federais e até 15 minutos GCALC por rodada, com reconferência das atas próprias
entre rodadas. A janela temporária termina até 09/12/2026 às 23h59 de Brasília.
O recorte federal de ontem/hoje é priorizado em checkpoint separado antes do
histórico; `recentThrough` não substitui o avanço contínuo `syncThrough`.
A conclusão do job GCALC pode deixar cursor ou pendências: as rodadas também
retomam esse trabalho. A fila inicial pode manter o cron regular aguardando.
Veja [a previsão para 07h30 e os atrasos possíveis](apresentacao-2026-12-09.md).
Essa condição
é restrita ao identificador exato da execução atual e não aplica o perfil pago
ao restante das execuções. No cron diário, apenas a etapa de consolidação
histórica de 10/10 a 09/12 usa `paid`, por até 600 segundos ou 500 etapas.
Ela exige o checkpoint já salvo. Atas próprias, reconciliação federal e
GCALC mantêm o perfil padrão `free` no cron. Nenhuma assinatura é
contratada, renovada ou cancelada pelo código. Não há publicação da interface
envolvida: a API atual já lê os registros e os metadados que a rotina grava.

## Evidências e alterações

Cada ata é identificada pelo número PNCP completo. A rotina confere esfera
federal, cancelamento, permissão de adesão e vigência no PNCP; lê metadados
e todos os itens no Compras.gov.br. A esfera pode ser confirmada pela compra
quando ausente na ata. Classificações oficiais não federais ficam em cache
por até sete dias, evitando chamadas repetidas para órgãos fora do recorte.
A permissão e vigência de atas federais sempre são consultadas novamente.

O critério de adesão continua o do catálogo: permissão da ata no PNCP, itens
não excluídos e sem proibição explícita na resposta do item. Isso não confirma
saldo de adesão, não reserva quantidade e não substitui a análise na fonte.
Não é implementada aqui uma consulta de saldo item a item. O site mantém a
informação de que quantidades/saldos não são pesquisados nesse módulo.

Descrições e preços decimais são preservados. Identidade do item inclui ata,
número e documento do fornecedor. Duplicações apenas de metadados de catálogo
são eliminadas; dados comerciais conflitantes bloqueiam aquela ata. O hash da
resposta normalizada evita regravar itens e índices que permanecem iguais.
Mudança de nome do fornecedor não duplica um item existente. A revisão usada
na paginação só muda quando há possível alteração dos dados consultáveis.

Somente evidência oficial completa de cancelamento, não permissão, expiração,
órgão fora do recorte ou lista completa de itens permite retirar registros
desse cache público. Atas próprias e snapshots GCALC não são alterados. Uma
falha, resposta vazia contraditória, item de outra ata, preço inválido ou
lista incompleta preserva os registros anteriores. Ausência numa página de
atualizações nunca autoriza exclusão em massa.

## Retomada e consumo

Dados, cursor, diário de medição e metadados são gravados na mesma transação
D1. Uma resposta perdida bloqueia repetição, inclusive no dia seguinte, até
reconciliar a medição. Uma falha da fonte não é tratada como ausência. Após
duas tentativas, falhas de uma ata são isoladas em pendências e as demais
continuam; HTTP 429 e `Retry-After` pausam a coleta. Totais que mudam entre
páginas obrigam a releitura daquele dia antes de avançar a cobertura.

O cron gratuito compartilha a conta de gravações com as outras rotinas.
O federal para ao atingir 12 mil gravações compartilhadas menos a reserva de
5 mil, deixando capacidade para GCALC no teto operacional de 20 mil por dia
UTC. Há também limite federal de 1 milhão de leituras medidas por dia, com
reserva de 10 mil. Esses contadores não medem toda a conta nem consultas dos
visitantes. Em modo pago manual ou no encadeamento único, os limites são
5 milhões de gravações compartilhadas, reserva de 25 mil e 100 milhões de
leituras federais. São limites operacionais, não teto de fatura.

Cada transação de ata tem no máximo 480 KB/850 instruções, dentro do limite
de 500 KB com controle e metadados. Atas maiores ficam pendentes para
fracionamento específico; não são truncadas. A rotina para ao observar
450 MB no D1. O piloto usa cinco etapas; a continuação permite até cinco
horas/30 mil etapas. O cron dá até duas horas ao federal e duas ao GCALC,
mais vinte minutos às atas próprias. Pode levar vários ciclos para recuperar
o histórico: agendamento diário não garante atualização integral em 24h.

Inspeção sem gravação: `python tools/refresh_federal.py`.
Execução autenticada: `python tools/refresh_federal.py --apply`.
Credencial somente no segredo GitHub existente.

## Antecipar um teste dos três módulos

Execução manual, modo `test`: reconfere o ciclo já concluído das atas próprias,
executa cinco etapas federais e cinco GCALC, preservando os checkpoints ainda
em andamento. O cron das 3h não é alterado. O teste é curto e não equivale à
conclusão das cargas. `check_updates.py` verifica medições pendentes antes das
coletas; a conferência final exige estado dos três módulos sem erro da fonte.
Se interromper uma carga para testar, aguardar seu encerramento e aprovar essa
verificação de retomada antes de prosseguir. Nunca repetir um lote não medido.

Referências: [API de consultas PNCP](https://pncp.gov.br/api/consulta/swagger-ui/index.html),
[manual de integração PNCP](https://pncp.gov.br/manual/pt-br/latest/ata_de_registro_de_preco/consultar_ata_de_registro_de_preco.html)
e [Swagger Compras.gov.br](https://dadosabertos.compras.gov.br/swagger-ui/index.html).

## Teste antecipado de 08/12/2026

A execução 48214586891 reconferiu as 50 atas próprias e iniciou a recuperação
federal, mas reprovou a conferência final por uma linha GCALC sem número de item.
A correção isolou a linha como pendência, preservando os candidatos válidos.

A execução [48215228095](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48215228095)
passou em todos os passos, incluindo a conferência final de medições e estados:
50 atas próprias, 255.870 itens no catálogo federal, 170 itens GCALC conferidos,
97 confirmações salvas e uma pendência de identificação na fonte. A execução
foi curta e não comprova conclusão das cargas históricas. Os 69 testes Python
e a validação de TypeScript/build passaram.

Após o teste, o GCALC foi retomado na execução 48215678043. O encadeamento
pago único foi atualizado para esse identificador. O cron das 3h permanece.

## Retomada da fila histórica

Enquanto ainda há dias ou páginas para descobrir, uma reconsulta
intercalada de pendência é seguida por três etapas de descoberta. O
contador é salvo no mesmo checkpoint do cursor. Casos com código
`document_item_review_required` ficam na fila documental e voltam à
reconsulta quando houver manifesto de revisão integral da ata no
repositório. As demais pendências seguem o tempo de reconsulta já salvo.

Se a varredura terminar e a fila tiver apenas casos esperando revisão
documental, o coletor informa `document_review_required`. A carga
continua incompleta e os registros da fila ficam preservados. Os logs
informam posição, tamanho da página e se a etapa foi um reexame.

### Triagem comum e conferência pós-carga

O agendamento das 03h de Brasília, os modos manuais da atualização
diária e as retomadas federais chamam o workflow reutilizável de
triagem. As etapas documentais do workflow consultam o D1 em leitura.
A triagem reaproveita falhas determinísticas de extração quando a versão
do leitor e o hash do documento coincidem. Mudanças nos metadados de
elegibilidade são verificadas antes de reutilizar a classificação.

O relatório do GitHub Actions inclui o diagnóstico de PDFs e a conferência
das 25 recuperações documentais mais recentes. Para diagnosticar uma
amostra sem consultar o D1, acione `inspect-pending-atas.yml` com
`control_only`. Para conferir apenas os itens já gravados, use
`verify_only`. As rotinas de retomada e conciliação são disparadas
manualmente para evitar iniciar gravações durante a publicação de código.

A recuperação documental exige permissão confirmada por item, revisão
integral da lista e evidência do documento. Quantidade registrada e
unidade ficam nas evidências da ata. Nas gravações individuais e em
lote, um código oficial complementa um código ausente. Um código válido
existente é preservado diante de ausência ou divergência na fonte.
Divergências são registradas uma vez em `catalog-code-conflict:`.

### Reconferência enquanto o bloco histórico está aberto

O workflow diário reserva duas etapas para o catálogo existente mesmo
quando a consolidação de 10/10 a 09/12 ainda tem pendências. A primeira
consulta o recorte recente do PNCP e só reprocessa atas já cadastradas.
A segunda percorre diretamente as atas vigentes por identificador do
catálogo. Cada etapa tem seu próprio checkpoint, até 360 segundos e
40 passos. Ambas usam o perfil operacional da atualização diária e
respeitam a medição e a pausa por limite da fonte. O horário permanece
03h de Brasília.

O piloto `tools/inspect_adhesion_balance.py` usa a API pública do
Compras.gov.br em leitura. Confere a correspondência da ata PNCP com
o número/ano e a UASG, depois procura um único registro ativo com item,
unidade e fornecedor correspondentes. Um saldo ausente, incompleto
ou ambíguo fica sem confirmação. O saldo explícito zero é válido.
O piloto do IFBA 6/2026 retornou `ata_identity_unconfirmed`.
O piloto ainda não publica saldos no catálogo nem presume que
quantidade registrada, saldo de empenho ou adesões aprovadas possam
substituir o campo oficial de saldo de adesões.

### Consulta de saldo de adesão por item

O botão da aba Adesões consulta o Compras.gov.br para um item vigente
do catálogo por vez. A resposta confirma a ata pelo identificador PNCP
e exige correspondência de UASG, item, fornecedor e unidade. A
consulta faz somente leituras no D1 e não altera o catálogo.

Se a unidade 160494 consta como não participante e tem saldo explícito
no registro correspondente, a interface mostra o saldo informado pela
fonte. Quando só há o limite explícito dessa unidade, a estimativa
exige uma única gerenciadora com saldo confirmado, um fornecedor
correspondente e a lista completa de aprovações da unidade para o item.
A interface usa o menor valor entre saldo da gerenciadora e limite do
órgão após descontar as quantidades já aprovadas. Casos com estruturas
de múltiplas unidades participantes seguem sem confirmação até que haja
uma regra validada para esses saldos.

O cálculo é identificado como limite estimado e tem data de consulta.
Resposta vazia, divergente, incompleta ou indisponível fica sem saldo
confirmado. Zero no catálogo só aparece com saldo explícito da fonte.

Quando a evidência da ata está salva, a consulta também apresenta a
quantidade registrada, com unidade e data da conferência. Se ela não
existe, a consulta pelo identificador PNCP em
`2.1_consultarARPItem_Id` pode apresentar a quantidade homologada do
fornecedor. É obrigatório confirmar ata, UASG, item e fornecedor.
Os valores aparecem com os respectivos rótulos de referência e não
alimentam o cálculo de saldo.

No teste da ata 344/2025, UASG 160495, item 1, o Compras.gov.br
retornou 5.000 como quantidade homologada do mesmo fornecedor do
catálogo. As consultas de saldo por unidade e adesões aprovadas
ultrapassaram o prazo de resposta naquele ensaio.

## Contatos comerciais dos fornecedores

Na busca para adesão, “Fornecedor e dados da ata” exibe os contatos comerciais revisados em `lib/supplier-contacts.ts`. A vinculação combina o identificador PNCP da ata e o CNPJ completo do fornecedor. A tela mostra a data da conferência e o link do PDF com a página da evidência. O piloto cobre as atas 87/2026 (UASG 160416) e 16/2026 (UASG 158719), cujos PDFs têm os respectivos hashes registrados em `docs/recuperacao-individual/`.

Para ampliar a cobertura, confira se o telefone ou e-mail pertence ao fornecedor na seção da ata que identifica seu CNPJ. Registre somente os canais comerciais confirmados e acrescente a referência da página. Fornecedores sem evidência exibem “Contato comercial não informado”. A consulta pública `/modulo-fornecedor/1_consultarFornecedor` do Compras.gov.br documenta telefone e e-mail, mas devolveu HTTP 404 na conferência de 17/12/2026. A exibição funciona com as evidências incluídas no código e dispensa consultas externas e alterações no D1.

## Manutenção diária durante a consolidação inicial

A rotina de 03h de Brasília mantém a consolidação federal no início da execução. No modo diário ou de teste, atas próprias e participações GCALC retomam seus checkpoints mesmo com o bloco federal incompleto. Cada coletor recebe até 600 segundos no modo diário, e o GCALC também tem limite de 40 etapas por execução. Os perfis de escrita existentes, a conferência dos lotes e a serialização das gravações continuam sendo aplicados. Uma falha de execução ou uma medição de escrita incerta interrompe a sequência para conferência.

O resumo da execução no GitHub Actions registra quais etapas rodaram e exibe os checkpoints antes e depois da rodada, incluindo data, página, índice, dias percorridos, inclusões acumuladas e pendências do bloco. Os resultados dos coletores de atas próprias e GCALC indicam pausas por tempo, orçamento ou espera da fonte. A atualização federal geral continua vinculada à conclusão do bloco histórico.

Quando acionado manualmente no modo `daily`, o bloco prioritário também exige um checkpoint existente e usa a janela de até 600 segundos e 500 etapas das rodadas agendadas. O disparo manual usa o perfil selecionado na execução. Os modos manuais de piloto, teste e carga completa mantêm seus orçamentos específicos.

O resumo da triagem no GitHub Actions mostra a fila observada no início, quantas atas foram examinadas e a frequência de cada resultado e motivo técnico. Atas sem exame ficam em um total separado, e candidatas cruzadas ainda exigem evidência suficiente para inclusão. Esse resumo usa somente as contagens do relatório já produzido pelo coletor e pode ser lido sem baixar o artefato.

## Conferência semanal do repositório oficial

O workflow `check-arp-repository.yml` está programado para sábados às 09h de Brasília. Ele baixa os CSVs de atas e itens do ano corrente e compara cabeçalhos e linhas, incluindo duplicatas e ignorando a ordem das linhas. O resumo do GitHub Actions informa se houve mudança de conteúdo e mostra a assinatura e a atualização mais recentes. A primeira execução do ano, ou após perda do cache, cria uma referência para a próxima rodada. Uma falha de download ou de validação preserva a última referência válida. A conferência não aciona importações nem grava no D1.

## Simulação do lote documental revisado

O workflow manual `preview-reviewed-batch.yml` consulta as fontes oficiais para revalidar os manifestos de lista completa e compara os itens ao D1 em modo somente leitura. Usa o recorte de publicação de 10/10 a 09/12 e exige adesão confirmada por item. O resumo informa atas examinadas, candidatas, já cadastradas, divergências, itens novos sem código e leituras medidas. Preço divergente, fornecedor diferente para o mesmo número de item, códigos positivos divergentes ou itens extras no D1 encaminham a ata para conferência. Uma resposta HTTP 429 ou com prazo de nova tentativa interrompe a sequência e contabiliza as atas não examinadas. A simulação não aprova nem publica os itens.

## Adesão inferida de outro item da mesma ata

Quando a consulta confirma a elegibilidade da ata e pelo menos um de seus itens ativos permite adesão, os demais itens sem resposta individual podem entrar na busca. A regra preserva recusas expressas, exclusões, conflitos documentais conhecidos e os critérios de vínculo, quantidade registrada, unidade e identidade do fornecedor. Sem item de referência confirmado, a resposta ausente continua pendente. Os registros publicados com essa evidência são marcados como **Adesão a confirmar** e a Central orienta a conferir o item com o órgão gerenciador.

A carga guarda o número do item de referência junto da evidência. Quando a fonte confirma diretamente a permissão ou informa uma restrição, a recorrência atualiza a classificação. A simulação em lote conta quantos itens candidatos dependem dessa regra. Pendências antigas cuja busca principal falhou por falta de confirmação de adesão podem receber nova consulta após a regra entrar em vigor. O armazenamento usa os snapshots do D1.

## Seleção do próximo lote a partir da triagem

A triagem documental agora cruza as atas com itens reconhecidos e PDF identificado com o catálogo, por identificador PNCP. Atas com algum item no D1 saem da seleção de recuperação inicial. Entre as ausentes, o seletor prioriza o total documental identificado e as atas com menos itens reconhecidos, limitadas a 20 por rodada. O resumo lista os identificadores e itens. O artefato conserva as páginas e o hash do documento. Essa etapa somente lê o D1. O lote ainda precisa passar por revisão documental e pela simulação de inclusão, que aplica a regra de adesão vigente.

## Descoberta diária durante a carga histórica

A rotina das 03h executa uma etapa de descoberta de atas novas e alteradas no PNCP no modo diário, mesmo quando o bloco de 10/10 a 09/12 tem pendências. Usa o checkpoint de consultas recentes já existente e revisita dois dias ao avançar a janela. A primeira execução sem checkpoint inicia nos dois dias anteriores. O orçamento da etapa é de até 600 segundos e 40 passos. A validação continua cruzando Compras.gov.br, PNCP e manifestos revisados quando necessários.

As falhas por ata são persistidas em uma fila de nova tentativa. O coletor respeita a data de retorno e intercala as revisões vencidas com a descoberta. Pendências futuras não bloqueiam o fechamento da janela de descoberta. Falhas gerais de fonte e o limite de escrita ou leitura continuam condicionando a execução. O resumo da rodada registra o checkpoint recente separado do checkpoint histórico.

### Triagem das pendências recentes

A triagem documental intercala as filas recente e histórica por identificador PNCP. Quando uma ata aparece nas duas filas, ela é examinada uma vez com a janela recente. A fila histórica preserva o recorte 10/10 a 09/12. As pendências recentes podem ser examinadas desde 10/10 até a data atual, com as mesmas verificações de vigência, esfera, documento e adesão. O resumo informa quantas atas de cada fila foram examinadas.

O seletor reserva até cinco das vinte vagas para candidatas da fila recente ausentes no D1. Quando há menos candidatas recentes, as vagas restantes seguem a priorização documental existente. A simulação de manifestos revisados também aceita publicações até a data atual. A triagem, a seleção e a simulação são somente leitura.

## Numeração diferente no PNCP e no PDF

A triagem mantém a candidata quando o PDF apresenta um número alternativo único e os itens passam pelo cruzamento documental e de homologação. Mais de um número explícito na mesma primeira página exige conferência. Quando a revisão confirma o vínculo com a contratação e com os itens, o manifesto guarda a numeração do PDF junto do endereço e do SHA-256 do documento. A recuperação documental preserva o identificador PNCP e o número do cadastro original. A interface apresenta, por exemplo, «553/2026 ou 552/2026» e registra qual fonte informou cada número. Os filtros aceitam os dois números.

Caso verificado no Instituto Nacional de Cardiologia, UASG 250059, contratação 00394544000185-1-000034/2027. A ata 552/2026 no PNCP tem anexo com o título 553/2026 e registra o item 8 do fornecedor Hassen Raad. A ata 553/2026 no PNCP tem anexo com o título 552/2026 e registra os itens 6 e 7 da Nutritiva. Os anexos têm hashes distintos e os três itens foram cruzados com a homologação da contratação. Os dois registros são mantidos separados.
