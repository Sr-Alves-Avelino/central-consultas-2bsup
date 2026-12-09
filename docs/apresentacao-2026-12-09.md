# Situação e previsão para 09/12/2026, 07h30 — Brasília

## O que está comprovado

O teste 48215228095 terminou com sucesso em 08/12 às 23h45: 50 atas próprias
agrupadas em 4 pregões, 255.870 registros federais carregados, 170 candidatos
GCALC conferidos, 97 participações confirmadas e uma pendência de identificação
na fonte. São números desse teste, não uma contagem final da carga em andamento.
A carga GCALC foi retomada na execução 48215678043.

Foi identificado e corrigido um bloqueio causado por uma linha da ata
00017/2026, UASG 160462, sem número de item. A linha fica pendente, sem impedir
os candidatos válidos da mesma página. Um item não é inventado para completar
a contagem. A revisão não transforma pendência de fonte em ausência de dados.

## Aceleração inicial autorizada

Após a execução GCALC atual terminar com sucesso, o workflow existente inicia
a carga federal. A prioridade passa a ser o dia anterior e o dia corrente;
depois retoma o histórico desde a fonte inicial de 10/10/2026 e a reconferência
das atas salvas. Checkpoints separados evitam perder o progresso histórico.
Os contadores globais são relidos ao alternar as duas etapas, evitando contagem
duplicada. Alterações recentes não são apresentadas como cobertura contínua
de todo o histórico.

Há uma primeira rodada e até onze continuações sequenciais, cada uma com até
90 minutos de processamento federal, sem escritores simultâneos. Entre as
rodadas, as atas próprias são reconferidas. Cada rodada também reserva até
15 minutos para retomar o cursor e as pendências GCALC que restarem, pois
sucesso do job não significa necessariamente descoberta integral concluída. A janela recente volta a ser
percorrida quando sua conclusão tem pelo menos uma hora. Isso reduz o atraso
durante a carga inicial, mas não oferece atualização em tempo real.

O modo temporário termina até 09/12 às 23h59 de Brasília, com margem antes do
fim da janela. Fora dela, as continuações não fazem gravações. O cron regular
das 3h mantém o perfil gratuito. A assinatura Cloudflare não é alterada pelo
código. Os limites de consumo, armazenamento e confirmação de transações
continuam ativos; plano pago não significa processamento sem limites.

## Tempo de processamento: medições e estimativas

| Caso | Medido no teste | Estimativa com fonte saudável | Limitação |
|---|---|---|---|
| Atas gerenciadas | 50 atas e todos os detalhes em cerca de 2 minutos | Alguns minutos para volume semelhante | Novas atas, páginas e falhas podem ampliar o tempo |
| GCALC | Etapas de itens levaram aproximadamente 3–8 segundos | Ordem de 1–2 horas por 1.000 candidatos a conferir | Candidatos não são participações; cada item pode exigir várias páginas de unidades |
| Federal | Etapas de atas levaram aproximadamente 3–6 segundos, com variação por cache e chamadas à fonte | Ordem de 1–3 horas por 1.000 atas a processar | Metadados, itens, duplicações, órgãos fora do recorte e falhas alteram muito o ritmo |
| Reconciliação federal nacional | Catálogo inicial tem cerca de 54 mil atas, além da recuperação de alterações posteriores | Ordem de dias se uma parcela grande precisar de consulta individual | Não há promessa de cobertura nacional integral até 07h30 |

As faixas são extrapolações de amostras pequenas dos logs, não SLA nem previsão
fechada. O total bruto da API inclui duplicações, itens vencidos/excluídos e
registros sem participação; não pode ser convertido diretamente em resultados
úteis. Ainda não há uma contagem consolidada de todos os candidatos restantes
que permita fixar um horário de conclusão GCALC ou nacional.

## Quanto uma alteração pode demorar para aparecer

| Camada | Atraso que pode ocorrer |
|---|---|
| Órgão → PNCP/Compras.gov.br | Variável; depende de publicação, integração e correção na origem. Não foi confirmado SLA específico para as APIs usadas |
| Fonte → nossa coleta regular | Até quase 24h de espera pelo próximo ciclo diário, mais fila e processamento, se o ciclo conseguir concluir |
| Carga inicial acelerada | Resultados confirmados aparecem durante a execução. Entre rodadas, pode haver cerca de 105 minutos mais processamento/fila antes de nova passagem pelo recorte recente |
| Pendências de uma ata/item | Nova tentativa após o prazo salvo, respeitando Retry-After; pode atravessar ciclos se a origem continuar incompleta |
| Registro salvo → tela aberta | É necessário recarregar a lista salva/pesquisa; isso lê o banco e não dispara nova coleta |
| Franquia gratuita após o retorno | Se o orçamento interromper o ciclo, o atraso pode superar 24h. O consumo de manutenção precisa ser medido antes do downgrade |

O GitHub documenta atrasos em agendamentos sob alta carga e possibilidade de
descarte de tarefas. Portanto, 3h é o horário programado de início, não garantia
de conclusão nem de início exato. Durante a carga inicial, a fila pode manter
o cron regular aguardando a recuperação paga; não há dois escritores disputando
os mesmos registros.

## Como apresentar com precisão

Pode-se demonstrar as atas próprias, os itens GCALC efetivamente confirmados e
a pesquisa federal rápida. Deve-se mostrar a data de conferência e informar
que a recuperação/reconciliação nacional está em andamento. Quantidade de itens
carregados não é quantidade de itens reconferidos hoje. Em possíveis adesões,
o saldo disponível não é verificado automaticamente item a item. As quantidades
e saldos do GCALC são os informados na fonte na data individual da confirmação.
As autorizações para adesão e disponibilidade precisam de conferência na fonte.

Referências externas:
- [PNCP: responsabilidade dos órgãos pela atualização](https://www.gov.br/pncp/pt-br/pncp/perguntas-e-respostas/).
- [GitHub: atrasos de workflows agendados](https://docs.github.com/en/actions/how-tos/troubleshoot-workflows).

Evidências de execução:
- [Teste aprovado](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48215228095).
- [Carga GCALC retomada](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/48215678043).
