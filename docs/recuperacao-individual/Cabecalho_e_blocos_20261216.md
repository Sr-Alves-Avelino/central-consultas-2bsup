# Cabeçalhos e blocos de células na triagem

O leitor identifica as colunas de item, quantidade, preço unitário e total
pelos rótulos visíveis no PDF. Usa a posição dos números de item para
associar células de linhas adjacentes. Preserva as colunas entre páginas e
atualiza suas posições quando o cabeçalho reaparece. Quando há duas
colunas de quantidade, a leitura exige um rótulo explícito de máximo.
A seção termina antes do cadastro de reserva ou da seção do gerenciador.

O relatório registra página, item quando identificado, campo e causa
para células ausentes ou múltiplas, associação ambígua, falha de
conciliação e limites de seção não reconhecidos. A triagem exige
conciliação de todos os valores com o total declarado. Quando duas
extrações conciliadas discordam, a ata permanece pendente.

Nos 21 PDFs da amostra, seis conciliavam pelo leitor geométrico anterior.
Com a revisão, nove conciliaram e cruzaram com o PNCP, somando 14 itens
candidatos. Cinco atas foram lidas por cabeçalho e blocos de células,
três por grade e uma por coordenadas na mesma linha. Três atas que não
conciliavam na versão anterior passaram nesta rodada. Doze atas
continuaram pendentes. A consulta levou 36,16 segundos e fez zero
leituras e gravações no D1. Os 181 testes passaram.

O CSV registra o resultado por ata e os motivos observados. As candidatas
ainda precisam de revisão documental antes de uma simulação de inclusão.
A implementação está na branch de auditoria.
