# Comparação de extração geométrica nos 79 PDFs

A amostra contém os 79 casos em que o diagnóstico encontrou número de item
e valor na mesma linha, com zero atas totalmente validadas pelo ajuste
anterior. O ensaio usou até quatro páginas por PDF. Cada detector precisava
encontrar pelo menos uma linha com número do item, quantidade, preço e
total aritmeticamente consistentes. Em seguida, houve teste de soma contra
um único total reconhecido no documento.

| Método | Atas com ao menos uma linha consistente | Atas com soma conciliada |
| --- | ---: | ---: |
| Coordenadas por palavra do Poppler TSV | 33 | 7 |
| Coordenadas por palavra do PyMuPDF | 33 | 7 |
| Grade por traços do PyMuPDF 1.26.6 | 44 | 8 |
| Grade por traços do pdfplumber 0.11.9 | 44 | 6 |
| Grade inferida pelo alinhamento do texto, PyMuPDF | 8 | 0 |
| Grade inferida pelo alinhamento do texto, pdfplumber | 8 | 0 |

A combinação das saídas que fecharam o total gerou oito atas para o
cruzamento. Três atas e 13 itens coincidiram com o fornecedor, quantidade,
preço e total do resultado oficial do PNCP.

| PNCP da ata | Itens cruzados |
| --- | ---: |
| 00394452000103-1-023183/2026-000009 | 6 |
| 03277610000125-1-000399/2026-000007 | 4 |
| 03277610000125-1-000399/2026-000008 | 3 |

Duas atas falharam no cruzamento da homologação e três não tiveram os
limites da seção documental confirmados. A extração Poppler TSV e o
agrupamento das palavras levaram 3,25 s na amostra, sem as consultas ao
PNCP. Os experimentos com grades avaliaram o tempo do detector com as
páginas já abertas. Esses tempos servem como referência local.

A proposta é usar coordenadas do Poppler na seção assinada, reconstruir
colunas pelo cabeçalho e linhas pelas faixas verticais e usar um detector
de grades quando houver traços que delimitem células. O OCR em português
atende aos documentos sem texto. Cada resultado ainda depende da
verificação de vigência, adesão por item, escopo e ausência de
duplicidades. A conciliação do total sozinha não garante que toda a tabela
foi extraída nem que o lote está pronto para inclusão. O ensaio não
gravou no D1.

[Comparação anterior](https://github.com/Sr-Alves-Avelino/central-consultas-2bsup/commit/1acf546)
· [Opções de extração do pdfplumber](https://github.com/jsvine/pdfplumber#extracting-tables)
