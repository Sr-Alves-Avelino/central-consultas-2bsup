# Carga acelerada — Workers Paid

Plano Paid confirmado no painel da conta 7c86474c69433646b264a242eb7f3df5
em 08/12/2026. Ciclo exibido: 08/12/2026 a 08/01/2027.
O uso pago foi autorizado para concluir o catálogo já preparado.

## Execução

Workflow manual `Carga acelerada no plano pago` (.github/workflows/load-paid.yml),
sempre na main. Não habilita assinatura, não altera credenciais e não agenda
novas execuções pagas. Compartilha a exclusão de execução com carga gratuita
e publicação. O modo `pilot` avança até 3 lotes de 100 itens para medir o D1 real;
o modo `full` retoma com lotes de até 250 itens, até concluir, alcançar 10.000
lotes ou 5 horas de processamento. O job tem tempo máximo de 330 minutos.

CLI equivalente:

```bash
python tools/d1_progressive.py --catalog data/catalog.sqlite --plan paid --batch-size 250 --max-batches 10000 --seconds 18000
```

O segredo de acesso continua somente no GitHub. A fonte é a mesma release,
com o mesmo hash do checkpoint. Nenhum registro existente é excluído. O lote
é reduzido antes do envio se o JSON ultrapassar 500 KB; descrições e preços
permanecem íntegros. Erro de rede após envio nunca gera repetição automática.

## Orçamento e compatibilidade com o gratuito

O perfil pago usa limite operacional acumulado de 5 milhões de gravações para
todo o catálogo, incluindo lotes anteriores em qualquer dia. A reserva por
lote é pelo menos 5 mil ou 100 vezes o tamanho solicitado. Leituras registradas
pela importação têm limite acumulado de 250 milhões. Não são tetos de fatura
nem medição de outras aplicações da conta. A operação pode parar antes do
limite de consumo para preservar margem. Continua pausando se houver lote
sem confirmação de medição, mesmo que o dia UTC tenha mudado.

Mantém a pausa acima de 450 MB para preservar espaço para eventual retorno
ao gratuito. A carga local preparada tem aproximadamente 107 MB; o tamanho
efetivo remoto precisa ser conferido ao final.

Sem `--plan paid`, continuam os limites do modo gratuito. A rotina diária
gratuita permanece disponível e não recebe automaticamente os limites pagos.
Ao concluir a carga, novas execuções não regravam os itens. Antes do downgrade,
verificar tamanho, consumo de manutenção e compatibilidade das consultas com
o plano gratuito. Retornar ao gratuito não conclui a coleta incremental,
que ainda precisa ser implementada.

## Verificação

Testes cobrem lotes maiores, redução por tamanho com descrições integrais,
retomada sem duplicação, orçamento acumulado entre dias, bloqueio após resposta
perdida, separação dos perfis e contagens finais. A conclusão exige contagens
remotas de atas e itens iguais às da fonte. A cobertura não será marcada como
atualizada até reconciliar as fontes oficiais.
