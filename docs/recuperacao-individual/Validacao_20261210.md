# Validação da carga complementar em 10/12/2026

A branch de desenvolvimento partiu de `37ea44f`, com os quatro commits de
CATMAT opcional. A carga de outubro continua identificada pelo checkpoint
`new-atas-20261010-20261209-v1`. A ata IFBA 6/2026 já havia sido gravada,
com seis itens, na execução [48446918285](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48446918285).
Na consolidação inicial, a existência de itens para o identificador PNCP
faz a rotina avançar o cursor sem reimportar a ata.

## Código e evidência

- O importador por linha e a atualização atômica em lote completam códigos
  ausentes com valores positivos. Usam o documento do fornecedor na identidade
  mesmo quando a razão social muda. Um par de códigos positivos divergentes fica
  em `snapshots`, com prefixo `catalog-code-conflict:`, identificado pela
  ata, item, documento e par de códigos. Repetições preservam a primeira
  observação. Não há alteração de esquema.
- A interface identifica CATMAT/CATSER ausente. A pesquisa exata por código
  considera apenas valores positivos. A busca por descrição e UASG inclui
  os itens com código ausente.
- A recuperação documental aceita um manifesto sem TR quando nenhum item
  informa código vindo do TR. Códigos declarados no manifesto exigem o TR
  oficial com hash confirmado e a linha revisada daquele item. Na falta desse
  código, o item exato no PNCP pode informar o código do catálogo Compras.gov.br.
  Qualquer divergência entre esses dois códigos fica pendente para conferência.
- Preserve o catálogo GOV e seu checkpoint. Para o recorte ausente, use
  o PNCP para identidade, publicação, vigência, situação e esfera federal.
  Consulte os itens no módulo ARP por identificador exato e use o cruzamento
  por UASG, contratação, ata e vigência quando faltar a consulta direta.
- Se os dados estruturados forem insuficientes, revise todos os itens na ata
  oficial e registre o hash antes de cruzar os resultados homologados de cada
  item e fornecedor. Preencha `acceptsAdhesion` apenas com evidência aplicável
  ao item. A ausência fica na fila de pendências. Quantidade registrada, unidade
  e permissão por item ficam em `new-ata-item-evidence:` quando validadas.
  O saldo disponível para adesão exige comprovação própria.

## Amostra de fontes

A pasta GOV `2026/` lista os arquivos de atas e itens com data de 05/12/2026.
O CSV de atas contém 85.091 linhas. As datas máximas de inclusão, atualização
e assinatura informadas no conteúdo são 04/09/2026, 04/09/2026 e 20/10/2026,
respectivamente. Nenhum dos cinco identificadores apareceu nesse CSV.
Foram reconsultados
cinco casos de órgãos distintos do relatório arquivado, todos publicados no
recorte. Os detalhes oficiais confirmaram esfera federal, vigência e permissão
no nível da ata. Os PDFs coincidiram com os hashes arquivados.

| Ata | UASG | PNCP | Páginas do PDF |
| --- | --- | --- | --- |
| 00137/2026 | 135014 | `00348003000110-1-001337/2026-000005` | 9 |
| 00284/2026 | 160168 | `00394452000103-1-022501/2026-000002` | 7 |
| 00238/2026 | 765720 | `00394502000144-1-011264/2026-000024` | 8 |
| 00041/2026 | 195005 | `00399857000126-1-000327/2026-000004` | 10 |
| 00189/2026 | 154051 | `25944455000196-1-000100/2026-000006` | 17 |

A rodada de consultas diretas levou 33,2 s. As consultas de ata e de item
por identificador no módulo ARP retornaram zero nos cinco casos. Os PDFs
trazem cláusulas gerais de adesão, e ainda é necessário vincular a evidência
comercial e a permissão aos itens específicos. A busca pública da aplicação
devolveu HTTP 403 para as requisições feitas neste ambiente. Use o workflow
**Analisar erros individuais de atas**, opção `sample: true`, para executar
somente SELECTs no D1, medir leituras e simular o preparo da transação.

## Resultado da simulação

A execução de [diagnóstico D1](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48609461691)
encontrou 424 atas na fila, zero itens existentes para os cinco identificadores
e zero duplicidades por ata, item e documento do fornecedor nesses casos.
As cinco atas foram mantidas pendentes. Foram feitas zero gravações no D1.

Na ata 00137/2026 da Embrapa, o PDF vinculou os itens 1 e 11 ao fornecedor
da ata. Os resultados homologados do PNCP confirmaram fornecedor, preço,
quantidade, total e contratação. A razão social difere apenas nos acentos.
Os CATMAT 461603 e 484132 vieram do catálogo oficial no PNCP. A simulação
validou os dados comerciais em 2,91 s e produziu zero inclusões e zero
gravações projetadas. Os dois itens continuam com permissão individual
pendente. Para as outras quatro atas, falta completar a revisão comercial
e de adesão. São cinco atas elegíveis no nível do cabeçalho, dois itens
comercialmente validados, zero sem CATMAT entre esses dois e uma diferença
de grafia do fornecedor resolvida sem divergência de código.

A janela de aceleração registrada em `initial_load.py` encerrou em 09/12 às
23h59 de Brasília. A retomada em produção continua condicionada à aprovação
dos testes com itens aptos e à autorização do proprietário.

A [medição consolidada](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48610218434)
registrou 1.388 linhas lidas no D1, incluindo inventário de pendências e
checkpoint, e 14,42 s de diagnóstico, com zero gravações. O checkpoint
estava em `atas`, página 4 de 04/12/2026, com dois dias percorridos,
uma ata e seis itens incluídos e 424 atas pendentes. Essa medição cobre
as consultas do diagnóstico. O custo de uma inclusão real permanece sem
medição nesta amostra, pois nenhuma ata ficou apta a gravar.

Uma resposta vazia do módulo ARP para ata com itens existentes agora
preserva o catálogo e fica pendente. No recorte inicial, se o total
declarado de itens divergir do conjunto retornado, a rotina exige outra
evidência oficial antes de preparar a inclusão.

## Segunda amostra

Foram triados 12 casos do levantamento anterior, com leitura de textos
extraídos dos PDFs e conferência dos hashes oficiais. Um deles era o piloto
do IFBA e foi excluído da simulação de novas inclusões. A lista dos 11
identificadores restantes está em `amostra-seguimento-20261210.json`.
Consultas estruturadas de itens por UASG e vigência para seis gerenciadoras
retornaram zero registros.

Na ata 329/2026 do INTO, UASG 250057, publicada em 17/11/2026, o PNCP
informa `possibilidadeAdesao: true`. A cláusula 4.1 da página 2 da ata
veda adesão. O apostilamento corrige valores dos itens 2 e 3, sem alterar
essa cláusula. O registro revisado guarda os dois documentos oficiais,
os hashes e a cláusula em `adhesion-conflicts.json`. A divergência mantém
o caso pendente antes de qualquer alteração no catálogo.

A opção `follow_up` do workflow de diagnóstico usa somente SELECTs no D1.
Se encontrar uma ata apta e ausente do catálogo, executa o SQL de inclusão
duas vezes em SQLite descartável. O relatório confere a contagem de itens,
o número de códigos ausentes e a estabilidade dos registros após a repetição.
As alterações observadas no SQLite são um indicador local. A medição dos
índices e controles do D1 exige outra execução autorizada.

O [diagnóstico do seguimento](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48611539348)
conferiu os 11 identificadores em 31,23 s, com 1.388 linhas lidas e zero
gravações no D1. O PNCP indicou adesão no cabeçalho das 11 atas federais.
Nenhum dos identificadores tinha itens no catálogo. Não houve duplicidades.
Dez casos ficaram pendentes de revisão documental integral e um ficou
pendente por conflito explícito de adesão. Nenhum gerou SQL de inclusão.
O checkpoint continuava na página 4 de 04/12, com 424 atas pendentes.

Para preencher `acceptsAdhesion` em um manifesto documental, registre também
`adhesionEvidence.page` e `adhesionEvidence.excerpt` do PDF da ata cujo hash
foi conferido. A revisão precisa vincular a cláusula ao item correspondente.
A ausência de evidência permanece explícita na validação. O simulador
comprovou contagem e repetição com uma fixture local que continha uma ata
apta. A segunda amostra real ainda não produziu um caso positivo.

## Validação de candidata apta

O edital da Embrapa PE 56/2026 assinala permissão no item 13.9 (página 12),
condicionada ao Termo de Referência. O Anexo I, itens 14.2 a 14.5 (página 25),
restringe as adesões a outras estatais e não identifica quantitativos de
adesão para os itens 1 e 11. A ata permanece pendente no catálogo.
[Edital com Termo de Referência](https://pncp.gov.br/pncp-api/v1/orgaos/00348003000110/compras/2026/1337/arquivos/1).
SHA-256 `c16b98d3bcb6c33bfc086ce4753e0ca760b6fc11566c85040ca477cf88a5a148`.

A ata 08/2026 do TRT da 4ª Região, UASG 080014, registra exclusivamente
o item 1 na tabela da página 1. A cláusula 3 da página 2 autoriza expressamente
a utilização da ata por órgãos não participantes mediante prévia consulta.
Como o documento assinado registra um único item, a permissão tem escopo
documental definido. A cota mencionada na tabela pertence ao certame e
nenhum item separado de cota foi atribuído a esta ata.
[Ata assinada](https://pncp.gov.br/pncp-api/v1/orgaos/00509968000148/compras/2026/3652/atas/1/arquivos/1).

O PNCP confirmou a vigência de 01/12/2026 a 01/12/2027, o resultado ativo,
o fornecedor, o preço de R$ 7.905,00, as 1.291 unidades registradas e o CATMAT
469793. O documento assinado cita o pregão 21/2026. O PNCP identifica a
compra como 315/2026, com controle `00509968000148-1-003652/2026`.
O manifesto usa o número do PNCP no campo de compra e preserva o número
do pregão no campo de referência documental. A quantidade registrada
não informa saldo de adesão.
[Compra no PNCP](https://pncp.gov.br/app/editais/00509968000148/2026/3652).

A opção `pilot` no workflow de diagnóstico faz somente SELECTs no D1
e executa o SQL de catálogo em SQLite temporário. Em uma simulação
local inicial houve um item inserido e zero duplicidades. A repetição
manteve as linhas de itens idênticas. A contagem de operações no SQLite
inclui linhas de controle e índices no ambiente isolado.

O [piloto remoto somente de leitura](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48612821647)
confirmou zero itens existentes e zero duplicidades no D1 para a ata do
TRT4. Em 9,31 s, o diagnóstico mediu 1.388 linhas lidas, incluindo a fila
e o checkpoint, e zero gravações no D1. O plano conteve nove instruções.
No SQLite, houve 18 alterações na primeira execução e três na repetição,
com a linha do item idêntica e zero duplicidades. Essas contagens locais
não medem a cobrança real do D1.

O próximo piloto com escrita deve se limitar à ata 08/2026, após autorização
específica. Antes de aplicá-lo, reconfira vigência, permissão, ausência
de itens, orçamento e diário de gravações. Depois do lote atômico, verifique
o item 1 e sua reaplicação. A janela paga anterior está encerrada. Mantenha
a retomada das demais atas separada do piloto e use o checkpoint existente.

## Piloto de escrita autorizado

Em 10/12, as execuções [inicial](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48613543137)
e [com reserva para um item](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48613839394)
pararam antes da transação. O diário contabilizava 62.022 linhas gravadas
no dia UTC, acima do teto operacional de 12.000 adotado pelo piloto.
A segunda tentativa reservou 256 linhas para a transação de um item.
Nenhum limite diário ou plano foi alterado. Os 149 testes Python passaram.

A [consulta posterior](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48613987059)
confirmou zero itens existentes e zero duplicidades no D1 para a ata do TRT4.
A nova simulação propôs um item, com zero gravações remotas. O checkpoint
continuava na página 4 de 04/12, com 424 atas pendentes. O piloto autorizado
continua pendente de saldo no diário de um dia UTC subsequente.

O proprietário autorizou o perfil pago para o piloto do TRT4. A execução
[48614578461](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48614578461)
usou o orçamento operacional pago já previsto no código e confirmou a
inclusão de exatamente um item no D1. A transação mediu 28 linhas gravadas.
A consulta posterior retornou item 1, CATMAT 469793 e preço unitário de
R$ 7.905,00. A reconsulta de preparo teve delta zero. Os 149 testes Python
passaram no workflow. O perfil pago foi aplicado a este piloto manual.

## Retomada preparada

A [conferência após o piloto pago](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48615003731)
confirmou um item do TRT4 no D1, zero duplicidades e delta zero. O
checkpoint continua na página 4 do dia 04/12, com dois dias percorridos,
duas atas e sete itens incluídos e 423 atas pendentes.

A opção manual `resume_paid` do workflow **Consolidar atas novas de
outubro a dezembro** prepara uma rodada de até 40 etapas do recorte
original, com 600 segundos no coletor. Ela compartilha o grupo de
concorrência dos escritores do catálogo, verifica o diário e exige
o checkpoint existente do mesmo recorte antes de escrever. A rotina
mantém os limites de leitura e escrita do perfil pago e o tratamento
de Retry-After. A rodada manual requer autorização para gravar no D1.
A publicação da interface continua em workflow próprio.

### Primeira rodada paga do recorte

A [execução autorizada 48615297539](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48615297539)
encerrou com sucesso no limite de 40 etapas. Todas reexaminaram pendências
vencidas e obtiveram a classificação `document_item_review_required`.
Nenhuma ata ou item foi acrescentado ao catálogo nesse lote.
A [conferência posterior](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48615891450)
confirmou página 4 de 04/12, duas atas, sete itens e 423 pendências.
O piloto do TRT4 continua com um item e zero duplicidades.

A branch passou a reservar uma etapa de descoberta após cada reexame
fora da fase exclusiva de pendências. Assim, um grande número de
reexames vencidos não consome sozinho o limite da rodada. O teste
de regressão confirma que a descoberta avança quando duas pendências
estão vencidas. O ajuste foi validado localmente com 151 testes Python.

### Segunda rodada paga do recorte

A [execução autorizada 48627124976](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48627124976)
encerrou com sucesso em 1 min 58 s e atingiu o limite de 40 etapas.
O coletor alternou 20 reexames de pendências com 20 verificações do
cursor de descoberta, todas de identificadores distintos. Os 20
reexames continuaram pendentes de revisão documental. Das 20 verificações
de descoberta, 16 foram concluídas e quatro entraram na mesma classe de
pendência. O contador de verificações concluídas passou de 3.118 para
3.134. A rodada não acrescentou atas ou itens ao catálogo.

A [conferência posterior em leitura](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48627625186)
confirmou progresso dentro da página 4 de 04/12, com duas atas e sete
itens incluídos e 427 pendências. A ata do TRT4 continua com um item e
zero duplicidades.

### Revisão dos quatro casos da segunda rodada

A triagem em leitura recuperou os quatro PDFs oficiais. O Anexo I da ata
235/2026 da UNILA (UASG 158658, pregão 67/2026) registra somente o item 3,
um micro-ondas. A cláusula 4.1 começa na página 1 e termina na página 2.
Ela prevê a adesão de órgãos não participantes, sujeita à consulta e à
aceitação do gerenciador e do fornecedor. O Anexo I identifica o item
na página 8. O PNCP confirmou fornecedor, 40 unidades e R$ 550,00 por
unidade. A linha do item no termo de referência confirma o CATMAT 402161,
ausente no detalhe do item no PNCP. O manifesto guarda os hashes e
as evidências da ata e do termo de referência oficial.

As atas 726/2026 do IF Farroupilha, 84/2026 da UFPE e 286/2026 do 50º BIS
têm PDF acessível e cláusula geral de adesão. Continuam em revisão:
a triagem não concluiu o cruzamento de todos os itens e fornecedores
da tabela registrada com os resultados homologados.

O [diagnóstico de leitura e simulação](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48628492900)
confirmou ausência da UNILA no D1 e simulou uma inclusão sem duplicidades.
A repetição preservou a linha do item. O TRT4 continuou com um único
registro. O diagnóstico leu 1.401 linhas no D1, levou 19,68 s para os
dois casos e fez zero gravações remotas. A fila continuava com 427 atas.

### Inclusão autorizada da UNILA

O [piloto pago 48629428748](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48629428748)
incluiu exatamente o item 3 da ata 235/2026. A consulta posterior ao
D1 confirmou CATMAT 402161 e preço unitário de R$ 550,00. A transação
mediu 28 linhas gravadas, incluindo seus controles. A reconsulta de
preparo retornou delta zero. Os 151 testes Python passaram no workflow.

### Triagem automatizada de documentos

A opção `document_triage` do workflow de diagnóstico lê os identificadores
da fila no D1. O extrator baixa os PDFs oficiais em diretório temporário,
usa o Poppler para localizar cláusulas e tabelas e registra páginas e hashes.
Para tabelas com uma linha reconhecida, cruza o item e a contratação com
um único resultado ativo cujo fornecedor, preço, quantidade e total
correspondam ao documento. A triagem executa duas consultas paralelas por
vez e interrompe a rodada quando a fonte pede pausa.

O relatório distingue sugestões de novos casos, divergências de adesão
e documentos ainda em revisão. Uma linha reconhecida pela extração pode
ser apenas parte de uma tabela complexa. Por isso, os novos casos cruzados
são candidatos à revisão do vínculo e das condições de adesão. O workflow
não cria manifestos de inclusão nem grava no D1. O relatório contém apenas
identidades públicas, metadados e referências às páginas dos documentos.

Nos controles oficiais, a triagem reproduziu os casos revisados da UNILA
(CATMAT 402161 conferido no termo de referência) e do TRT4 (CATMAT 469793 no
PNCP). Também localizou na página 2 do PDF do INTO a vedação que contradiz
o campo de adesão do PNCP. Passaram os 155 testes Python, incluindo a leitura
de quantidade com ponto de milhar e a retenção de divergências comerciais.

A [triagem integral](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48631338635)
examinou as 426 pendências em 12 min 16 s, com 427 linhas lidas e zero
gravações no D1. Classificou 284 casos para revisão de tabela, 56 para
revisão da cláusula de adesão, 36 para revisão do PDF ou OCR, 23 para
revisão de versões, 18 com indício de restrição ou conflito, dois para
revisão de homologação, dois para revisão de valores e cinco candidatos
com cruzamento comercial automático.

Dos cinco candidatos, a ata UNILA 269/2026 ficou pendente porque a
tabela continua em páginas sem cabeçalho e registra quatro itens. O
extrator passou a ler também essas páginas e ganhou teste de regressão.
A ata 115/2026 do Hospital de Guarnição de Florianópolis ficou pendente
porque a unidade na ata e no termo de referência é Unidade, enquanto
o detalhe do PNCP informa Embalagem ML.

As outras três atas passaram na [simulação com conferência no D1](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48672060657).
A ata 124/2026 do Hospital de Guarnição de Florianópolis registrou o
item 40 (CATMAT 301139). As atas UNILA 294/2026 e 234/2026 registraram
respectivamente os itens 9 (CATMAT 640889) e 1 (CATMAT 625996). As três
estavam ausentes no D1, e a repetição da simulação preservou as linhas
sem duplicidades. Houve zero gravações remotas, e a fila segue com 426
atas. A revisão de tabelas é a maior categoria pendente. Passaram 156
testes Python após a correção das páginas de continuação.

### Inclusão autorizada dos três itens da triagem

O [lote pago 48672525252](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48672525252)
gravou e conferiu um único item em cada ata. A ata 124/2026 do Hospital
de Guarnição de Florianópolis recebeu o item 40 (CATMAT 301139, R$ 3,75).
A ata 294/2026 da UNILA recebeu o item 9 (CATMAT 640889, R$ 1.510,18).
A ata 234/2026 da UNILA recebeu o item 1 (CATMAT 625996, R$ 7.868,53).
O D1 mediu 79 linhas gravadas nas três transações, incluindo os controles.
Cada reconsulta de preparo retornou delta zero. Os 156 testes Python
passaram no workflow.

### Tabelas com vários itens

O extrator agora confere tabelas de até 20 linhas, inclusive páginas de
continuação. Para indicar uma ata com vários itens, exige números únicos,
totais individuais coerentes, soma igual ao total do documento e
homologação correspondente para todos os itens de um mesmo fornecedor.
O cruzamento localizou os quatro itens da UNILA 269/2026 nas páginas 8 a
10. O CNPJ foi idêntico nas fontes, e a razão social veio abreviada no
PNCP com o sufixo LT. O manifesto preserva a razão social da ata e
registra a abreviação observada.

O [diagnóstico 48673653355](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48673653355)
confirmou ausência da ata no D1 e simulou quatro inclusões, itens 2, 3,
22 e 24. O Termo de Referência confirmou CATMAT 424933 para os itens 2 e
3, 602662 para o item 22 e 486664 para o item 24. O total registrado é
R$ 11.693,70. A repetição preservou os quatro itens sem duplicidades.
O diagnóstico fez zero gravações remotas e confirmou seis atas e onze
itens incluídos no recorte, com 423 pendências.

Na amostra de outros 12 casos distribuídos pelo conjunto classificado
como revisão de tabela, o extrator atual não reconheceu linhas. A
amostra não permite extrapolar a taxa de recuperação para toda a fila.
A automação demonstra que consegue validar um documento com páginas
de continuação. Outros layouts precisam de tratamento próprio. Passaram
158 testes Python.

O [piloto pago autorizado 48676201855](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48676201855)
incluiu os quatro itens da ata 269/2026 da UNILA em uma transação. A
consulta posterior confirmou os itens 2 (CATMAT 424933, R$ 900,00),
3 (CATMAT 424933, R$ 898,74), 22 (CATMAT 602662, R$ 350,00) e
24 (CATMAT 486664, R$ 1.000,00). O D1 mediu 42 linhas gravadas,
incluindo os controles do lote. A nova preparação retornou delta
zero. Os 158 testes Python passaram.

### Novos formatos de tabela

A extração passou a preservar preços com até quatro casas decimais, ler
linhas com marca entre quantidade e preço e reconhecer o número do item
na linha seguinte quando há uma única associação e o total coincide com
o total da ata. O formato com coluna Aceita adesão associa o CNPJ ao
item, inclusive quando os dois últimos dígitos aparecem na linha
seguinte. Uma linha com negativa explícita continua em revisão.

O teste em leitura reuniu os 12 casos anteriores e outros 24
identificadores distribuídos regularmente na categoria de revisão de
tabela. Foram 36 atas examinadas em 6 min 40 s. Cinco ficaram com
cruzamento comercial e 31 continuaram em revisão de tabela. A ata de
11 itens da UNILA, PNCP 11806275000133-1-000048/2026-000001, ficou
pendente de revisão integral. Os 161 testes Python passaram.

A [simulação com conferência no D1](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48678027702)
confirmou quatro atas ausentes, um item por ata, e nenhuma duplicidade
na repetição. Foram 1.384 linhas lidas em 25,37 s, com zero gravações
remotas. O checkpoint permanecia na página 4 de 04/12, com sete atas,
15 itens incluídos e 422 pendências.

| Ata | UASG | Item | CATMAT | Valor unitário |
| --- | --- | --- | --- | --- |
| 684/2026, Hospital de Guarnição de Marabá | 160168 | 2 | 471777 | R$ 5,32 |
| 784/2026, Hospital de Guarnição de Marabá | 160168 | 8 | 422392 | R$ 165,00 |
| 526/2026, Instituto Nacional de Cardiologia | 250059 | 16 | 272796 | R$ 6,48 |
| 28216/2026, UFTM | 153035 | 6 | 483860 | R$ 63,89 |

### Inclusão autorizada dos quatro itens dos novos formatos

O [lote pago 48683886177](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48683886177)
incluiu um item em cada uma das quatro atas da tabela acima. O D1
confirmou os quatro CATMAT e preços unitários, com 25 linhas gravadas
por transação, incluindo controles. As quatro reconsultas de preparo
retornaram delta zero. Os 161 testes Python passaram no workflow.

### Revisão da ata 268/2026 da UNILA

A ata assinada registra 11 itens nas páginas 8 e 9, todos do mesmo
fornecedor. A cláusula 4.1 permite adesão nas condições documentadas.
O cruzamento com a homologação confirmou os itens 1, 61, 74, 77, 78,
81, 82, 83, 84, 86 e 87 e o valor total de R$ 16.306,50. Os CATMAT
foram conferidos no Termo de Referência. Ele especifica kit de 80
peças para o item 1 e caixa de 100 lamínulas para o item 61. A
quantidade registrada permanece expressa nessas unidades de fornecimento.

A [simulação 48686822684](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48686822684)
confirmou que a ata estava ausente no D1, simulou os 11 itens e
confirmou a estabilidade dos registros na repetição, sem duplicidades.
Houve zero gravações remotas. O checkpoint permanecia na página 4
de 04/12, com 11 atas, 19 itens incluídos e 418 atas pendentes.

O [piloto pago autorizado 48688676436](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48688676436)
incluiu e conferiu os 11 itens da ata 268/2026 da UNILA em uma transação.
O D1 retornou os 11 números de item, CATMAT e preços esperados. Foram
77 linhas gravadas na transação, incluindo os controles. A reconsulta
de preparo retornou delta zero e os 161 testes Python passaram.

### Terceira rodada paga do recorte

A [execução 48691169242](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48691169242)
terminou em 2 min 31 s no limite de 40 etapas. Alternou 20 reexames
com 20 verificações de descoberta. Os 20 reexames continuaram com
revisão documental pendente. A descoberta concluiu 19 verificações
e adicionou uma pendência, elevando o contador de verificações de
3.134 para 3.153 e a fila de 417 para 418 casos. O cursor avançou
dentro da página 4 de 04/12. A rodada não incluiu itens novos.

A [conferência em leitura 48691576364](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48691576364)
confirmou dois dias concluídos, 12 atas e 30 itens incluídos no recorte,
com 418 atas pendentes. O total de itens inclui o lote da UNILA
269/2026 e as demais inclusões individuais, entre elas os 11 itens
da ata 268/2026.

### Prioridade de descoberta

Nas duas últimas rodadas, metade das 40 etapas foi usada em reexames.
Esses reexames voltaram a apontar falta de revisão documental. Enquanto
a descoberta do recorte estiver aberta, o coletor passa a reservar três
etapas de descoberta após cada reexame vencido. O saldo dessa alternância
é salvo no checkpoint e sobrevive à interrupção de uma rodada. A fase
exclusiva de pendências mantém seu comportamento. O log agora informa
também a posição dentro da página, além do número da página.

O teste de regressão executa etapas separadas, confirma três passos de
descoberta após o primeiro reexame e confirma que a pendência seguinte
volta a ser examinada. A mudança foi preparada na branch para validação
sem gravação no D1.

A [rodada paga de validação 48708965255](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48708965255)
concluiu as 40 etapas em 2 min 13 s, com 30 verificações de descoberta
e dez reexames. Na rodada anterior houve 20 etapas de descoberta e
20 reexames. O cursor salvo avançou de 417 para 447 de 500 posições
na página 4 de 04/12. O contador de verificações passou de 3.153
para 3.183. A rodada não incluiu itens novos e a fila ficou em 418.

### Leitura de colunas durante a rodada estendida

Três dos 12 PDFs da amostra passaram a ter linhas reconhecidas após
adicionar tabelas com preço antes da quantidade, colunas separadas
para quantidade máxima e mínima, e quantidade decimal antes da
descrição. Na amostra local, o reconhecimento passou de quatro para
sete PDFs com pelo menos uma linha. A nova leitura preserva a precisão
do preço e deixa a homologação decidir se quantidade, valor, fornecedor
e contratação correspondem. Os 165 testes Python passaram, e o caso
de controle com quatro itens da UNILA continuou reproduzível.

A [simulação 48710774414](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48710774414)
confirmou três atas ausentes, um item por ata e estabilidade na
repetição. O diagnóstico leu 1.378 linhas no D1 e fez zero gravações.

| Ata | UASG | Item | CATMAT | Preço unitário |
| --- | --- | --- | --- | --- |
| 215/2026, Hospital Naval Marcílio Dias | 765720 | 37 | 415887 | R$ 1,80 |
| 157/2026, UNIVASF | 154421 | 6 | 258352 | R$ 825,00 |
| 157/2026, IFSC | 158516 | 3 | 621104 | R$ 7.200,00 |

A [rodada paga estendida 48710435471](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48710435471)
usou a janela de 600 segundos com reserva de encerramento do coletor.
Em 7 min 43 s de job, confirmou 205 etapas, com 153 de descoberta e
52 reexames. O contador de verificações concluídas subiu de 3.183
para 3.306. A fila subiu de 418 para 443. O PNCP mudou a contagem
entre páginas de 04/12, então o dia ficou para reconsulta. A busca
continuou em 03/12 e salvou o cursor na posição 95 de 145 da página 2.
O total do catálogo permaneceu em 256.070 itens.

A [conferência posterior 48711462200](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48711462200)
confirmou página 2 de 03/12, dois dias concluídos, 12 atas e 30 itens
incluídos no recorte e 443 pendências. As três candidatas continuaram
ausentes e passaram novamente na simulação.

O [lote pago autorizado 48713354055](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48713354055)
incluiu um item em cada uma das três atas. O D1 confirmou os CATMAT
415887, 258352 e 621104 e os preços unitários de R$ 1,80, R$ 825,00
e R$ 7.200,00. As três transações mediram 80 linhas gravadas,
incluindo os controles. Cada reconsulta retornou delta zero.
Os 165 testes Python passaram no workflow.

### Releitura determinística de 12 PDFs em 11/12/2026

A releitura local dos mesmos 12 documentos elevou de 7 para 8 o número
de PDFs com linhas reconhecidas. Na ata PNCP
`00038174000143-1-000409/2026-000001`, da Universidade de Brasília,
o cabeçalho “Valor Unitário” ocupa duas linhas e a descrição do item 10
ocupa três. O leitor extraiu os itens 1, 6, 7, 10 e 11, com quantidade
registrada e preço unitário. O formato fica na fila documental enquanto
o total da ata não puder ser reconciliado, inclusive quando apenas uma
linha for reconhecida. A releitura usou apenas arquivos locais.

No PDF da ata `00394452000103-1-025450/2025-000009`, o cabeçalho
“Aceita adesão” está fragmentado em várias linhas. O relatório passou
a mostrar a permissão explícita e a página de cada linha reconhecida.
Na amostra real, os itens 2 e 6 indicam “Sim”. A ata continua em revisão
porque o documento também contém cadastro de reserva, e a leitura ainda
não confirma o escopo integral. As colunas de limite de adesão não são
interpretadas como saldo disponível.

### Rodada paga de 20 minutos em 11/12/2026

A [execução autorizada 48714573048](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48714573048)
terminou com sucesso em 17 min 52 s, com pausa normal pelo tempo e
reserva de encerramento do coletor. Foram confirmadas 384 etapas,
288 de descoberta e 96 de reexame. O contador de verificações passou
de 3.306 a 3.560. A rodada retomou 03/12 na página 2, posição 95 de
145, e salvou a página 3 na posição 236 de 500. Não concluiu um novo
dia nem reexaminou o dia 04/12 adiado anteriormente. A fila passou de
440 para 472 pendências. A falta de revisão documental integral foi
o único motivo de erro registrado nessa rodada, em 128 etapas.
O catálogo começou e terminou com 256.073 itens, sem alteração do
catálogo na rodada. A melhoria de leitura da coluna de adesão foi
publicada separadamente na branch após o início da coleta.

### Conferência do total de uma tabela do 2º Centro de Geoinformação

Na ata PNCP `00394452000103-1-020262/2026-000007`, o cabeçalho está
na primeira página e a tabela continua na segunda, onde termina com
“TOTAL R$ 2.111,76”. O leitor aceita esse rótulo para o formato de
cabeçalho observado, no trecho anterior à seção de órgão gerenciador.
Um total ausente, ambíguo ou incompatível mantém a ata em revisão.

Em 11/12/2026, a consulta pública ao PNCP confirmou resultados únicos
para os oito itens extraídos: 5, 6, 7, 28, 130, 152, 157 e 163.
A conferência comparou fornecedor, quantidade e valores. O PNCP
informou código de catálogo para sete itens e deixou o item 130 sem
código verificável. A triagem registrou a página 2 para os itens, a
página 3 para a cláusula de adesão e o hash do PDF. O resultado é uma
candidatura à revisão documental, sem inclusão no D1.

### Triagem documental no ciclo diário

A branch de desenvolvimento conecta a triagem ao workflow diário das
03h de Brasília. Após a etapa de carga, o job reutiliza o diagnóstico
da fila de atas novas em modo somente leitura e publica
`pending-atas-diagnosis.json` como artefato do GitHub Actions. O
relatório contém os casos, os motivos e a contagem por situação. A
triagem também pode rodar quando a carga termina sem concluir o bloco
histórico, preservando os limites e a pausa por HTTP 429 do leitor.

A publicação automática de itens por evidência documental permanece
em validação. A integração foi conferida na branch e o disparo
agendado depende da versão presente em `main`.

### Ensaio em tempo real antes da carga programada

Na branch `fix/optional-catmat-20261210`, a triagem de 12 atas consultou
os documentos e os resultados públicos. Em 30,19 s, reproduziu seis casos
revisados, confirmou uma candidata por cruzamento e encaminhou cinco
para revisão (quatro por tabela e uma por permissão de adesão).
A candidata é a ata do 2º Centro de Geoinformação com oito itens
conciliados e um código de catálogo ausente.

A [simulação no D1](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48720121577)
reconsultou três atas já incluídas. Cada uma tinha um item registrado,
zero duplicidades e delta zero na simulação. O processo reportou
1.509 linhas lidas, zero gravações e 23,37 s. O checkpoint consultado
estava em 03/12, página 3, com 472 pendências. O ensaio não disparou
a carga de produção nem alterou o agendamento.

### Retomada antecipada após o ensaio

A [rodada autorizada 48720897573](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48720897573)
terminou com sucesso em 17 min 48 s, pausada pelo tempo. Confirmou
332 etapas, sendo 249 de descoberta e 83 reexames. O contador de
verificações passou de 3.560 para 3.774. O checkpoint de 03/12 avançou
da posição 236 para 485 de 500 na página 3. A fila passou de 472 para
507 pendências e houve 118 etapas com necessidade de revisão documental.
O catálogo permaneceu com 256.073 itens e a rotina das 03h não foi alterada.

### Conferência da tabela da UnB sem total impresso

A ata PNCP `00038174000143-1-000409/2026-000001`, da Universidade de
Brasília, agora passa pela conferência com o PNCP mesmo sem total
impresso. A regra exige o cabeçalho reconhecido entre as seções 2.1 e
2.2, um único CNPJ de fornecedor identificado na seção e leitura de todas
as linhas numeradas ou com preço nesse trecho. A homologação é cruzada
com esse CNPJ e com a quantidade e o preço de cada item.

A consulta real de 11/12/2026 confirmou os cinco itens e respectivos
códigos de catálogo: 1 (619752), 6 (601778), 7 (448716), 10 (472341) e
11 (612405). A ata fica sinalizada como conferida sem total documental.
O resultado serve à revisão e não autoriza publicação. D1 não foi
consultado nem gravado durante esse teste.

### Valores e fornecedor em tabela com coluna de adesão fragmentada

Na ata PNCP `00394452000103-1-025450/2025-000009`, do Hospital de
Guarnição de Natal, a triagem passou a extrair a quantidade registrada,
o preço unitário e o total por linha junto com a permissão explícita.
A consulta ao PNCP cruza esses valores com o fornecedor indicado antes
do cabeçalho na mesma página. Sem identificação única do fornecedor ou
com valores inconsistentes, a linha segue em revisão sem consulta de
homologação. A conferência faz até 20 consultas por documento.

Em 11/12/2026, os itens 2 e 6, ambos com adesão indicada como “Sim” na
página 2, tiveram homologação confirmada. Cada item registrava 1.400
unidades, com preços unitários de R$ 38,93 e R$ 48,96 e totais de R$
54.502,00 e R$ 68.544,00. A ata permanece em revisão documental pelo
escopo da tabela e do cadastro de reserva. Os limites impressos de
adesão não são usados como saldo. O teste usou apenas fontes públicas.

### Quantidade registrada distribuída por localidade

Na ata PNCP `00394452000103-1-014600/2026-000025`, do 5º Batalhão
de Infantaria Aeromóvel, a tabela do item 49 apresenta seis parcelas
na coluna de quantidade. A regra lê essa coluna pela posição do
cabeçalho, exige um único item e fornecedor identificados no trecho
e mantém casos com células ilegíveis ou limites ambíguos em revisão.

A consulta ao PNCP em 11/12/2026 confirmou o resultado do fornecedor
com 232 unidades, soma de 50, 8, 10, 50, 40 e 74, a R$ 47,90 por
unidade e R$ 11.112,80 no total. O relatório guarda as seis parcelas
e a página de origem. A ata permanece em revisão quanto ao escopo e
à adesão por item. O ensaio não consultou nem gravou o D1.

### Tabela agrupada em várias páginas

Na ata PNCP `00394452000103-1-021891/2026-000002`, os valores
aparecem no início do bloco de descrição e o número do item aparece
mais abaixo, às vezes na página seguinte. A nova regra exige um
número único em cada bloco de valores, confere quantidade vezes preço
e reconcilia o total do fornecedor antes de consultar o PNCP. A leitura
termina antes do cadastro de reserva.

A consulta de 11/12/2026 confirmou o fornecedor, as quantidades e os
preços dos nove itens 8, 9, 10, 11, 12, 13, 17, 26 e 27. A soma foi
R$ 222.847,50. A triagem registrou a cláusula geral na página 11 e
manteve o caso como candidato à revisão. O ensaio não acessou o D1.
