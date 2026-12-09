# Central de Consultas — 2º B Sup

**Orientação vigente de 09/12/2026:** a varredura federal está pausada por determinação do proprietário, inclusive nas rotinas automáticas. A prioridade é a recuperação individual das atas já pendentes. Foram acessados 94 documentos oficiais de 75 atas; três casos exigiram OCR. A ata 6/2026 do IFBA teve seis itens cruzados com os resultados homologados e CATMAT do TR, sem publicação no banco. Veja o [relatório por ata](docs/recuperacao-individual/Relatorio_Acesso_75_Atas_20261209.md). O controle da pausa está em `config/federal-discovery.json`; não retomar a varredura sem nova orientação do proprietário.

Endereço operacional único: **https://central-consultas-2bsup.consultas-2bsup.workers.dev/**.

Em 08/12/2026, por decisão do proprietário, o site anterior foi retirado do acesso público e mantido somente para o proprietário, com os dados preservados. Todas as automações que escreviam nele estão pausadas. Não reativar essas rotinas nem utilizar o site anterior como destino de manutenção. Veja [o registro da descontinuação](docs/site-anterior-descontinuado.md).

A carga inicial federal de possíveis adesões foi concluída em 08/12/2026 às 19h25 de Brasília: **255.861 registros de itens importados e validados**, em banco remoto de 114.688.000 bytes. A consulta está disponível no endereço operacional. **A rotina de atualização federal foi implementada; a recuperação do histórico foi iniciada no teste antecipado e seguirá após a carga GCALC atual. O levantamento GCALC permanece em andamento, com participações confirmadas já disponíveis.** Os arquivos oficiais deste catálogo são de 10/10/2026; conclusão da importação não comprova atualidade das fontes.

## Atas gerenciadas

Em 08/12/2026 às 22h45 de Brasília, a coleta direta do Compras.gov.br concluiu **50 atas vigentes da UASG 160494**, agrupadas em **4 pregões**, com os detalhes de todas as atas conferidos. A ata 35001/2025 foi aberta no site e seus 13 registros foram exibidos corretamente. A coleta de atas próprias integra a rotina **Atualizar dados diariamente**, às **3h de Brasília**, com progresso salvo e preservação dos dados em falhas. O recorte cobre términos de vigência nos próximos 730 dias; isso não comprova completude de todos os sistemas oficiais. Veja [a rotina](docs/own-updates.md).

## Participações GCALC

A versão que exibe confirmações individualizadas foi publicada com autorização do proprietário em 08/12/2026. O piloto concluiu 19 itens confirmados da UASG 160494 na ata 00058/2025, pregão 90008/2025 da gerenciadora 160488; os itens, preços, fornecedores, quantidades e saldos foram conferidos no site. A primeira continuação foi pausada para antecipar o teste da rotina diária. Após o teste aprovado, a carga das 15 gerenciadoras foi retomada em [48215678043](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48215678043). **O levantamento permanece parcial até concluir páginas e pendências.** A rotina está programada diariamente às 3h de Brasília, com retomada e orçamento operacional gratuito; isso não garante reconferência integral em 24h. Veja [escopo, proteção e limites](docs/participant-updates.md).

## Atualização automática unificada

**Atualizar dados diariamente** substitui os agendamentos separados: às 3h de Brasília, processa atas próprias, catálogo federal e GCALC, com progresso salvo e orçamento compartilhado. A primeira recuperação federal está encadeada exclusivamente à conclusão bem-sucedida da execução GCALC 48215678043, usando o perfil pago já autorizado. Esse encadeamento é único; a aceleração inicial inclui até doze rodadas sequenciais e termina até 09/12 às 23h59 de Brasília. Cada rodada prioriza alterações de ontem/hoje, retoma o histórico e dá até 15 minutos adicionais às pendências GCALC. O cron posterior usa o perfil gratuito. O federal recupera alterações PNCP desde a data real da fonte e reconfere as atas salvas. Testes com fontes reais preservaram os 13 itens da ata usada na demonstração em uma base local; 73 testes Python passaram. **Isso não significa que o histórico federal já foi recuperado ou que a cobertura esteja integralmente atualizada.** Veja [escopo, fila e limites](docs/federal-updates.md).

Veja [a situação, previsão e limites para a apresentação de 09/12 às 07h30](docs/apresentacao-2026-12-09.md).

## Teste antecipado dos três módulos

A execução [48215228095](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48215228095) terminou com sucesso em 08/12/2026 às 23h45 de Brasília: 50 atas próprias reconferidas, base federal com 255.870 itens e GCALC avançando após isolar uma linha sem número de item da UASG 160462 como pendência. O teste exige medições confirmadas e estados sem erro de execução nos três módulos. Foi uma execução curta; a recuperação histórica e o levantamento GCALC permanecem parciais. O cron das 3h foi preservado.

## Carga no plano pago

O Workers Paid foi confirmado em 08/12/2026. Para a carga inicial acelerada, usar **Actions → Carga acelerada no plano pago**: `pilot` mede três lotes de 100 itens; `full` retoma até concluir, com lotes adaptativos de até 250 itens. O perfil pago usa orçamento acumulado de 5 milhões de gravações para o catálogo, não o antigo limite diário de 20 mil. A integridade, o checkpoint, a medição, a proteção contra duplicações e a pausa por tamanho são preservados. Veja [os parâmetros e limites](docs/d1-paid-load.md).

A execução completa [48172715510](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48172715510) terminou com sucesso às 19h25 de Brasília, após o piloto [48172468812](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48172468812). O checkpoint está em `done`, com 255.861 itens esperados e confirmados. O painel confirmou a conclusão e a pesquisa de UASG 179087 retornou os 13 registros da ata 90004/2026.

O importador gratuito inicial foi mantido somente para recuperação manual, sem agendamento. A manutenção diária usa a rotina unificada. O retorno ao plano gratuito requer conferir armazenamento, consumo e capacidade de recuperar as pendências dentro dos limites. Não ativar plano pago, renovar ou cancelar assinatura por inferência de instruções deste repositório.

## Primeira etapa disponível

- Esquema compacto com atas, fornecedores e itens separados e pesquisa textual em português.
- Preparação local de um catálogo a partir de JSONL federal previamente filtrado e manifesto SHA-256.
- Comparação entre catálogos por identificadores estáveis: itens iguais não geram operações.
- Descrições completas e precisão decimal dos preços preservadas.
- Remoções retidas por padrão; somente uma extração validada e completa pode gerar um plano de exclusões.
- Testes de idempotência, alteração isolada, integridade, elegibilidade, precisão e atualização dos índices.
- Interface React independente do ChatGPT, com identidade visual e filtros preservados.
- API Cloudflare para consultar o catálogo compacto, ordenar, paginar e verificar uma ata no PNCP.
- Configuração do banco D1 criado para o projeto e workflow manual de publicação, sem publicação automática a cada push.
- Nenhuma rota pública de escrita; as coletas usam a API autenticada do Cloudflare.

O código-fonte não contém credenciais ou dados internos. Os exemplos e testes usam dados fictícios. A release do catálogo contém dados públicos preparados para a carga inicial. Os comandos abaixo são locais, não publicam nem gravam no Cloudflare.

## Executar

Python 3.11 ou superior, com SQLite/FTS5. Não requer bibliotecas externas.

```bash
python -m unittest discover -s tests -v
python tools/catalog.py build --source data/items.jsonl --manifest data/manifest.json --as-of 2026-12-07 --output data/catalog-20261207.sqlite
python tools/catalog.py compare --previous data/catalog-anterior.sqlite --current data/catalog-20261207.sqlite --output data/plan.jsonl
```

A data `--as-of` deve ser a data em que a extração foi filtrada. Para a primeira carga, omita `--previous`. Para incluir ausências como exclusões após conferir a completude da fonte, use `--allow-removals`. Um manifesto íntegro comprova a integridade da extração recebida, não a completude de todo o PNCP.

## Etapas seguintes

1. Preservar o checkpoint concluído, o catálogo e o hash. O workflow **Continuar carga gratuita** é somente manual, não regrava o catálogo concluído e não coleta dados novos. Veja [a rotina e seus limites](docs/d1-loading.md).
2. Acompanhar a conclusão da descoberta GCALC e as pendências da fonte. As rotinas de atas próprias e participantes já estão programadas; preservar a distinção entre dados ausentes e levantamento incompleto.
3. Acompanhar a execução da recuperação federal e a reconciliação das atas salvas; a rotina foi implementada, mas o processamento histórico e suas pendências precisam ser concluídos. As rotinas pausadas do site antigo não atualizam o banco novo.
4. Medir o consumo compartilhado da conta antes de ampliar o orçamento diário. Não habilitar cobrança sem autorização expressa.

O limite de armazenamento e a franquia diária são critérios de projeto, não garantia de capacidade ilimitada. A carga inicial e a manutenção terão medições independentes.

## Aplicação web e configuração

```bash
npm install
npm run check
node --experimental-strip-types tests/search.mjs
npm run build
npx wrangler deploy --dry-run
```

O `wrangler.json` contém somente identificadores não secretos da conta e do banco. A interface é compilada como arquivos estáticos; somente `/api/*` passa pelo Worker. Os ícones locais foram preservados, sem depender do antigo domínio. A página inicial pode abrir antes da carga; os módulos informam preparação até que os dados e sua cobertura sejam efetivamente confirmados.

Veja [a configuração da credencial](docs/cloudflare-setup.md). A publicação é manual em **Actions → Publicar no Cloudflare**. O novo endereço já é o destino operacional; o site anterior foi descontinuado. O workflow prepara as tabelas sem apagar dados existentes e publica um endereço `workers.dev`; não compra domínio nem habilita plano pago.
