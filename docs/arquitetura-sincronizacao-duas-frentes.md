# Sincronização em duas frentes — Central de Consultas

Estudo de 09/12/2026. Status: arquitetura proposta, confrontada com o código atual e com testes de leitura das APIs. A separação descrita neste documento ainda não foi implantada. Nenhuma mudança de cobrança, agendamento ou coleta em produção foi feita neste estudo.

## Decisão de negócio

Manter duas frentes com capacidade garantida: **descobrir e incluir atas novas** e **atualizar atas já cadastradas**. A chegada de novidades não deve depender do término da revisão de todo o catálogo; as atualizações também precisam avançar quando há muitas novidades.

O fluxo atual de `initial_load.py` executa GCALC, reparos e reconciliação em sequência. Existem cursores distintos, mas eles compartilham uma execução longa. As recuperações anteriores melhoram a qualidade; elas ainda não representam dois processadores com capacidade independente.

## Referências e interpretação

- Microsoft, **Bulkhead**: separar os recursos dos trabalhos evita que um esgote a capacidade do outro.
- Microsoft, **Priority Queue**: filas com consumidores dedicados oferecem isolamento; prioridade absoluta em um único consumidor pode deixar os trabalhos menos prioritários sem atendimento.
- Microsoft, **Queue-Based Load Leveling**: uma fila persistente separa a descoberta do processamento; consumidores precisam tolerar repetição e tratar mensagens que falham persistentemente.
- Microsoft, **Incremental Loading**: registrar um marco de progresso permite trazer somente o que mudou desde a coleta anterior.
- Amazon Builders' Library, **Timeouts, retries, and backoff with jitter**: limitar tentativas, esperar progressivamente e distribuir as retomadas reduz sobrecarga em serviços instáveis.
- PNCP, comunicado 01/2025: a consulta incremental de atas por atualização foi criada para reduzir o volume de processamento das integrações.

Aplicação ao nosso caso: usar a infraestrutura existente no primeiro piloto, com filas persistentes, cotas por frente, processamento limitado e um publicador de transações curtas. A proporção de recursos e as metas abaixo são propostas de engenharia para este projeto, não números prescritos pelas referências.

## Semântica correta das datas

O manual do PNCP define `/consulta/v1/atas` como consulta por **período de vigência**, não por data de publicação. Já `/consulta/v1/atas/atualizacao` filtra **atualização global**. Essa lista contém novidades e alterações de atas antigas.

Para descobrir uma ata nova para a nossa aplicação, verificar o identificador contra o cadastro local. Para afirmar que foi publicada depois de 10/10, conferir também `dataPublicacaoPncp`. Datas de publicação, inclusão, atualização e vigência devem ficar separadas. A ata nova para o nosso cadastro pode ter publicação antiga e ainda ser relevante.

Não foi identificada, nas rotas de consulta examinadas, uma rota exclusiva de publicação de atas equivalente à publicação de contratações. A descoberta deve combinar o fluxo incremental de alterações com reconciliação periódica do universo vigente. Isso também protege contra registros publicados tardiamente ou com datas retroativas.

## Testes de leitura realizados

Janela consultada: 08/12/2026. Somente primeiras páginas, sem gravação no banco.

| Consulta | Resultado | Tempo observado |
| --- | --- | --- |
| Atualização global, página de 10 | 10 registros; total declarado 2.608; 261 páginas | 23,78 s |
| Atualização global, página de 500 | 500 registros; total declarado 2.608; 6 páginas | 18,51 s |
| Vigência, mesma janela, página de 10 | Falha de transporte ou resposta inválida | 49,20 s |

Na página de 10 alterações havia atas publicadas em 2024 e com início de vigência entre 2024 e 2025, embora a atualização global fosse de 08/12/2026. Portanto, esse retorno não pode ser contado como 2.608 atas novas.

O Swagger examinado permite páginas de 10 a 500 nessas rotas. No volume observado, páginas de 100 exigiriam 27 requisições e páginas de 500 exigem seis. É uma oportunidade de reduzir chamadas de listagem. Três chamadas não são um benchmark de disponibilidade nem permitem estimar p95 ou garantir que 500 será sempre mais rápido. O tamanho deve ser testado e mantido fixo em cada paginação; alterá-lo no meio do cursor pode pular registros.

## Fluxo proposto

```mermaid
flowchart TD
    A["PNCP e Compras.gov"] --> B["Descoberta incremental"]
    B --> C["Fila de atas novas"]
    B --> D["Fila de atualizações"]
    C --> E["Processador de novas atas"]
    D --> F["Processador de atualizações"]
    E --> G["Validação e publicação atômica"]
    F --> G
    E --> P["Pendências com retomada"]
    F --> P
    P --> C
    P --> D
    G --> H["Base consultada pelo site"]
```

As retomadas retornam à frente de origem, com orçamento limitado e horário de nova tentativa. O publicador concilia as gravações das duas frentes e protege uma ata contra uma versão mais antiga substituir a mais recente.

### Frente A — novas atas

1. Fazer a leitura incremental dos períodos recentes, percorrendo todas as páginas antes de buscar detalhes de cada ata.
2. Consultar os identificadores em lote no cadastro local. Classificar os desconhecidos como candidatos a inclusão.
3. Validar esfera federal por evidência oficial; aproveitar um cadastro de órgãos com origem e prazo de revisão. Não inferir esfera pelo nome ou prefixo da UASG.
4. Buscar vigência, permissão de adesão, itens e fornecedores somente dos candidatos elegíveis.
5. Publicar o registro quando os dados necessários estiverem completos. Exibir no acompanhamento as atas detectadas que ainda aguardam itens; não apresentá-las como disponíveis para adesão.
6. Recuperar o intervalo de 11/10 até hoje em blocos próprios, começando pelos mais recentes. O trabalho histórico não deve ocupar a capacidade reservada à descoberta diária.

### Frente B — atas existentes

1. Direcionar os identificadores já cadastrados que aparecerem no fluxo incremental para a fila de atualização.
2. Rever imediatamente cancelamento, vigência e permissão de adesão quando houver uma alteração correspondente.
3. Comparar conteúdo normalizado e gravar somente diferenças relevantes. Uma confirmação sem alteração atualiza o horário da conferência, sem reescrever todos os materiais.
4. Fazer reconciliação periódica por rotação, priorizando dados antigos, atas próximas do vencimento e registros muito consultados.
5. Prever consultas próprias para participações, itens e quantidades: não há comprovação de que toda mudança desses dados produza um evento no fluxo global da ata. Quantidade homologada continua sendo uma referência, não saldo disponível confirmado.

Atas gerenciadas e participações GCALC devem ter sua descoberta e sua manutenção identificadas nessa divisão. Não se deve esperar a reconciliação nacional inteira para executar essas rotinas menores.

## Execução, filas e consistência

O primeiro piloto pode continuar com Python, GitHub Actions, Workers e D1. Uma tabela de trabalhos no D1 pode registrar frente, identificador, versão da fonte, prioridade, estado, tentativa, próxima execução e vencimento da reserva de processamento. A avaliação de uma fila gerenciada fica para quando os volumes e a necessidade operacional a justificarem.

Requisitos da implementação:

- Processadores distintos para consultas de novas atas e de manutenção, cada um com limite de duração e capacidade mínima. Não conservar um bloqueio exclusivo de horas enquanto se espera uma API responder.
- Consultas externas fora da seção de publicação. O gravador coordena lotes curtos e justos das duas filas, atualizando catálogo, contadores e confirmação do trabalho na mesma transação.
- Reserva temporária de trabalho e recuperação de reservas vencidas. A confirmação deve exigir o mesmo token da reserva.
- Identidade e versão de fonte para deduplicação; aceitar repetição sem duplicar materiais. Uma coleta antiga que terminar depois não pode sobrescrever uma revisão mais nova.
- Ao receber uma versão nova de uma ata ainda em processamento, preservar a revisão mais recente pendente de publicação.
- Limite agregado de consultas por host e de leituras, gravações e armazenamento da conta. Isolar frentes não autoriza contornar HTTP 429 ou `Retry-After` do mesmo fornecedor.
- Começar com concorrência baixa, por exemplo um processador por frente, e ajustar depois de medir latência e erros. Reservar inicialmente 60% da capacidade operacional para novidades e 40% para manutenção; permitir empréstimo de capacidade ociosa, conservando mínimos para ambas. Recuperações difíceis consomem somente uma parcela da frente correspondente.
- Reutilizar respostas oficiais por órgão quando adequado, com procedência e validade. Se um registro continua incompleto, deixá-lo em pendência e continuar os outros.

## Progresso que pode ser comprovado

Separar dois marcos: **listagem percorrida e enfileirada** e **dados completos publicados**. O primeiro só avança depois de todas as páginas da janela terem sido lidas e os trabalhos gravados de forma durável. O segundo precisa indicar as lacunas ainda abertas. Enfileirar não equivale a atualizar o site.

Campos mínimos de acompanhamento:

| Frente | Indicadores |
| --- | --- |
| Novas atas | Janelas percorridas, candidatos desconhecidos, atas completas incluídas, publicações posteriores a 10/10, candidatos sem itens, idade do trabalho mais antigo |
| Atas existentes | Alterações detectadas e aplicadas, cobertura de reconferência nas últimas 24 horas, registros aguardando manutenção, distribuição da idade da última conferência |
| Ambas | Tempo fonte → site, tempo na fila, p50/p95 das consultas, erros por rota, tentativas, consumo medido e estimativa de término baseada na vazão real |

Um percentual de registros reconferidos hoje não é o percentual de toda a base que está correta. Também não se deve calcular a cobertura do GCALC somando pendências de atas inteiras com itens individuais.

## Frequência e compromisso de atualização

Preservar 03h de Brasília como rotina principal inicialmente. Para perseguir um limite estrito de 24 horas desde a disponibilidade na API, uma única execução diária não basta em todos os cenários: uma publicação logo depois da coleta ainda exige o tempo de processamento do dia seguinte. Recomenda-se avaliar verificações incrementais adicionais, por exemplo a cada seis horas, como mudança posterior de agendamento.

Usar inicialmente uma sobreposição de 72 horas nas janelas incrementais e reconciliações mais amplas periódicas. É uma escolha de projeto a validar com a fonte, não uma garantia contra qualquer publicação retroativa.

O prazo de reconferir toda a base pode ser de dias, enquanto as novidades continuam entrando. O tempo total é a soma de atraso do órgão ao publicar, exposição pela API, descoberta, espera na fila e validação. O sistema deve medir sua própria parte e tornar as indisponibilidades da fonte visíveis.

## Implantação proposta e critérios de aceitação

1. Criar filas e indicadores, validando descoberta sem alterar o catálogo público.
2. Comparar a descoberta com páginas oficiais e confirmar amostras de atas publicadas depois de 10/10. Definir a capacidade usando medições reais.
3. Ativar o processador de novidades e o publicador com deduplicação, mantendo os dados atuais consultáveis.
4. Migrar a manutenção para sua fila e retirar a execução sequencial longa da coordenação dessas frentes.
5. Testar falhas, concorrência, retomada e consumo antes de ampliar o ritmo.

Aceitar a arquitetura somente quando novidades continuarem avançando durante manutenção longa, manutenção tiver progresso com fila de novidades cheia, uma falha isolada não travar outras atas, reinícios não perderem trabalhos, versões antigas não sobrescreverem versões novas e os limites da conta forem respeitados.

Não se recomenda migrar de plataforma nem contratar um serviço novo antes desse piloto. Também não se pode assegurar a mesma vazão no plano gratuito sem medir o volume diário de mudanças e seu custo. Este estudo não estende a janela paga nem altera sua data de encerramento.

## Fontes primárias

- [Microsoft — Bulkhead](https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead)
- [Microsoft — Priority Queue](https://learn.microsoft.com/en-us/azure/architecture/patterns/priority-queue)
- [Microsoft — Queue-Based Load Leveling](https://learn.microsoft.com/en-us/azure/architecture/patterns/queue-based-load-leveling)
- [Microsoft — Incremental Loading](https://learn.microsoft.com/en-us/fabric/data-factory/tutorial-incremental-copy-data-warehouse-lakehouse)
- [Microsoft — Rate Limiting](https://learn.microsoft.com/en-us/azure/architecture/patterns/rate-limiting-pattern)
- [Amazon Builders' Library — Timeouts, retries, and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)
- [PNCP — Comunicado de consulta incremental de atas](https://www.gov.br/pncp/pt-br/central-de-conteudo/comunicados/2025/no-01-2025-implantacao-da-consulta-as-atas-de-registro-de-precos-por-data-de-atualizacao-no-pncp)
- [PNCP — Manual de Consultas, seção 6.5](https://www.gov.br/pncp/pt-br/pncp/manuais/ManualPNCPAPIConsultasVerso1.0.pdf/@@display-file/file)
- [PNCP — Swagger de Consultas](https://pncp.gov.br/api/consulta/swagger-ui/index.html)
