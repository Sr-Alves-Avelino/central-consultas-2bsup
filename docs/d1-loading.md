# Carga progressiva gratuita

A consulta de possíveis adesões já está publicada em
https://central-consultas-2bsup.consultas-2bsup.workers.dev/.
As atas próprias e participações já têm coleta no novo ambiente. Este documento
registra o importador inicial; para a manutenção atual, veja [a rotina diária](federal-updates.md).

## Demonstração conferida em 08/12/2026

Central de Atas → Possíveis adesões → UASG 179087 → Pesquisar.
Resultado conferido na interface: 13 itens da ata 90004/2026 do Banco Central,
com preço, fornecedor e link do PNCP. Os 13 itens existentes para essa ata no
catálogo de origem foram carregados. A fonte é de 10/10/2026, filtrada em
07/12/2026; não equivale a uma consulta atual de todas as informações do PNCP.

## Continuação

Workflow `Continuar carga gratuita`, na main, mantido apenas para recuperação
manual após a conclusão da carga. O antigo agendamento das 21h20 foi retirado.
Sem intervenção do usuário a cada lote. Usa a release do catálogo, sem depender
da expiração do artifact, e confere o mesmo SHA-256 usado no piloto.

O agendamento limita cada execução a 200 lotes de até 10 itens. O diário
persistente é consultado antes de cada lote e interrompe antes de ultrapassar
o orçamento operacional de 20 mil gravações, reservando margem de 5 mil para
o lote seguinte. Leituras da importação têm limite operacional de 1 milhão;
o tamanho do banco é acompanhado com pausa acima de 450 MB.
Esses controles medem a importação, não todas as aplicações da conta.
Outras consultas, publicação e serviços também podem consumir a franquia.
Não há alteração de plano nem habilitação de cobrança.

Atas, itens, índices, checkpoint e informações de cobertura são gravados no
mesmo lote transacional. A consulta só mostra itens já confirmados. A revisão
muda durante a carga: paginações antigas devem ser reiniciadas para não misturar
versões. Resposta perdida ou confirmação de medição ausente bloqueia a
continuação pelo restante do dia UTC, preservando o que foi confirmado.

A rotina do piloto antigo recusa a fase progressiva, evitando interpretar o
novo checkpoint como conclusão. Ao concluir, são conferidas as contagens
remotas de atas e itens. A carga inicial concluída continua sem alegar
atualização completa das fontes. A rotina programada concluída não regrava os
dados; a coleta e reconciliação incremental ainda precisam ser implementadas.

## Estado confirmado

- Piloto: 20 atas, retomada de 10 para 20.
- Primeira carga progressiva: 30 itens, checkpoint records/30; 215 gravações
  reportadas nos três lotes. Execução 48158873899 concluída com sucesso.
- Publicação com consulta parcial: execução 48159008945 concluída com sucesso.
- Agenda reduzida para uma execução diária após revisão automática rejeitar
  quatro execuções por dia; a configuração reduzida foi aceita.
- A carga ampliada de hoje terminou com sucesso na execução 48159486366:
  1.900 itens confirmados, checkpoint records/1900. Foram 187 lotes adicionais
  e 12.836 gravações reportadas nessa execução, além dos pilotos e margens do
  diário. Pausa automática pelo orçamento operacional diário; retomada diária
  configurada. O banco reportou 1.040.384 bytes ao fim da execução.

Não estimar prazo total pela velocidade do piloto: índices, cotas diárias,
leituras e distribuição dos registros influenciam a duração. O limite de 200
lotes por dia corresponde a no máximo 2.000 itens/dia, e pode ser menor.
Com esse limite, carregar 255.861 itens exige pelo menos 128 dias de execução;
interrupções ou pausas podem aumentar esse prazo. As consultas parciais já estão
disponíveis enquanto a carga avança. Ajustes futuros exigem medição da cota
compartilhada antes de aumentar o volume.
