# Prioridade: consolidar o bloco até 09/12/2026

Pedido do usuário: primeiro cadastrar as atas que faltam desde a referência de 10/10; revisar as atas já cadastradas depois. O escopo de possíveis adesões continua federal, vigente e com permissão confirmada. Este modo não amplia o produto para atas estaduais/municipais ou sem adesão.

## Mudança aplicada

- Uma carga própria percorre o intervalo de **10/10/2026 a 09/12/2026**, incluindo 10/10 como sobreposição de segurança. Começa pelo dia mais recente e avança para trás.
- Usa o fluxo de atualização global do PNCP para descobrir candidatos, mas filtra a **data de publicação** antes da consulta detalhada. Alterações recentes de atas publicadas antes do bloco ficam para a etapa de manutenção.
- Compara os identificadores em lote e pula atas que já têm materiais no catálogo, sem reconsultar seus detalhes ou substituir seus dados. Uma guarda adicional confere novamente antes de incluir cada ata.
- Consulta os detalhes somente dos candidatos ausentes. Confirma esfera federal, vigência, adesão, itens e fornecedores nas fontes oficiais. A publicação também é validada no detalhe oficial, sem inferir a data a partir da vigência.
- Salva progresso, metadados dos candidatos e pendências da carga em chaves próprias. Pendências antigas da revisão federal e do GCALC são preservadas e ficam para depois.
- Mantém o tamanho de página em 500 ao longo do novo cursor. Os cursores anteriores não são convertidos nem deslocados.

## O que significa concluir

O intervalo contém 61 dias, contando as duas pontas. Percorrer todos os dias não significa automaticamente ter todos os itens completos. O acompanhamento distingue dias percorridos, atas incluídas, itens incluídos, registros já existentes, publicações fora do bloco e pendências de inclusão.

A conclusão do bloco exige **todas as páginas percorridas e nenhuma pendência dessa inclusão**. Dados incompletos da fonte continuam explícitos; não são inventados nem marcados como concluídos.

A referência antiga de atualização do catálogo não é avançada indevidamente: a revisão dos registros existentes foi adiada. O cadastro de candidatas pendentes fica separado das atas completas disponíveis para consulta de materiais.

## Execução

A janela inicial paga passa a executar exclusivamente essa carga. A rotina diária também a retoma primeiro; a manutenção do catálogo existente e do GCALC fica condicionada à conclusão do bloco. São preservados os orçamentos e o encerramento da aceleração às 23h59 de Brasília de 09/12. O agendamento diário continua com perfil gratuito por padrão, sem alteração de assinatura.

A nova versão do workflow substitui a execução anterior na mesma fila exclusiva de gravação. Antes de retomar, verifica os pontos salvos e as medições. Respostas de gravação sem confirmação continuam bloqueando repetição cega.

## Inspeção e testes

```bash
# Somente informação, sem gravações:
python tools/refresh_federal.py --missing-only

# Dentro da rotina autorizada, com credencial já configurada:
python tools/refresh_federal.py --apply --missing-only --plan free --seconds 7200
```

Os testes verificam intervalo fixo e ordem decrescente, publicação distinta de vigência, descarte de publicações antigas antes de consultas detalhadas, preservação de atas existentes, retomada sem reiniciar, conclusão sem repetir a carga e isolamento de registros incompletos. O modo usa o diário transacional e os limites existentes.
