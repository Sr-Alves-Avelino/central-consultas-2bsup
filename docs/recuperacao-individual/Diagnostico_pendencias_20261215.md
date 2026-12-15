# Diagnóstico das pendências documentais de 15/12/2026

O inventário da execução 49432382233 examinou 494 atas, com 525 PDFs
identificados e aproximadamente 514 MB de documentos. O CSV tem uma linha
por ata e marca os oito casos desse inventário cuja inclusão posterior está
confirmada nos dois lotes publicados. Os números abaixo descrevem o
inventário da rodada. A fila de produção pode ter avançado depois dela.

| Resultado principal da triagem | Atas |
| --- | ---: |
| Tabela de itens pendente | 268 |
| Cláusula que permite adesão sem confirmação | 61 |
| Candidatas cruzadas com PNCP, pendentes de revisão integral | 48 |
| Extração de texto insuficiente ou documento principal ausente | 38 |
| Múltiplas versões ou anexos principais | 28 |
| Restrição à adesão ou conflito com o PNCP | 18 |
| Resultado homologado sem correspondência suficiente | 13 |
| Tabela por localidade | 8 |
| Inconsistência nos valores da linha | 6 |
| Cruzamento sem total geral independente | 3 |
| Adesão por item pendente | 2 |
| Fora do recorte | 1 |

## Reexame direto dos arquivos

Foram reexaminados os 275 PDFs correspondentes aos três grupos abaixo,
com conferência da impressão digital original. Cópias locais foram
reutilizadas quando coincidiam com o arquivo do relatório.

| Grupo original | Evidência observada com o leitor da branch | Atas |
| --- | --- | ---: |
| Nenhuma linha reconhecida | Número e valor aparecem na mesma linha, fora dos formatos aceitos | 79 |
| Nenhuma linha reconhecida | Há valor em reais no texto, sem linha com número de item detectada | 21 |
| Nenhuma linha reconhecida | A extração não identificou valor no padrão monetário esperado | 38 |
| Nenhuma linha reconhecida | O leitor da Fiocruz reconheceu a tabela | 7 |
| Total não conciliado | O leitor não identificou total geral | 70 |
| Total não conciliado | Foi detectado provável rótulo alternativo de total, ainda a confirmar | 21 |
| Total não conciliado | A soma das linhas extraídas difere do total identificado | 2 |
| Texto insuficiente | PDF sem texto extraível e com imagens grandes em todas as páginas | 27 |
| Texto insuficiente | PDF sem fontes identificadas e com imagens menores | 10 |

Os outros 30 casos do grupo principal de tabelas incluem 11 com
evidência incompleta no formato de quantidade máxima, oito com limites
entre itens agrupados indefinidos, seis com números de item repetidos e
cinco com fornecedor ou total da tabela agrupada sem confirmação.

O caso sem documento principal, PNCP 09420282000150-1-000030/2026-000001,
tem a Ata de Registro de Preços 01/2026 publicada como Outros Documentos
(tipo 16). O título e o conteúdo foram confirmados no arquivo oficial.
A elegibilidade ainda depende da revisão normal da ata.

## Prioridades

1. Agrupar as 79 atas pelas colunas que aparecem no texto e testar os
   formatos que mais se repetem. Começar pelos 21 candidatos a rótulo
   alternativo de total em paralelo, mantendo a conciliação dos valores.
2. Recuperar blocos de células dos 21 PDFs com valores sem número de
   item na mesma linha. Inspecionar o formato dos 38 em que o padrão
   monetário não foi detectado.
3. Direcionar OCR aos 37 PDFs sem texto, que somam 376 páginas. Dezesseis
   atas desse grupo pertencem à mesma contratação e formam uma amostra
   para medir a recuperação antes de processar todas as páginas.

A rodada original levou 793 segundos, com 495 linhas lidas do D1 e zero
gravações. O reexame utilizou Python e Poppler, sem chamadas de IA por
PDF e sem acessar o D1. Os resultados do reexame são evidências de
diagnóstico e ainda precisam da validação de escopo, fornecedor,
vigência e adesão para cada inclusão.

[Triagem original](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/actions/runs/49432382233)
