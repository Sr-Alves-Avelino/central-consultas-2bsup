# Extração geométrica na triagem de atas

Quando a leitura habitual não concilia as linhas com o total, a triagem pode
reagrupar as palavras pela posição no PDF com Poppler TSV e recorrer às
grades desenhadas com pdfplumber. O processamento exige limites reconhecidos
da seção registrada, um fornecedor identificado, números de item únicos e
conciliação de quantidade, preço e total. Divergência entre duas extrações
conciliadas mantém o caso pendente. O detector examina as primeiras oito
páginas e recupera até 20 itens por ata. O teste de limites impede que as
linhas do cadastro de reserva entrem na lista.

Nos 79 PDFs do estudo, cinco fecharam o total com os limites exigidos.
Quatro conciliaram por coordenadas e uma por grade. Em leitura contra
o PNCP, três atas somaram 13 itens candidatos à revisão. As duas restantes
ficaram pendentes de homologação.

| PNCP da ata | Itens | Extração |
| --- | ---: | --- |
| 00394452000103-1-023183/2026-000009 | 6 | Grade |
| 03277610000125-1-000399/2026-000007 | 4 | Coordenadas |
| 03277610000125-1-000399/2026-000008 | 3 | Coordenadas |

O OCR em português examina as duas primeiras páginas de um PDF sem texto
e registra sinais para revisão. No teste da ata
00394452000103-1-020669/2026-000004, reconheceu 5.795 caracteres nessas
páginas, com zero linhas de item. A extração por OCR não promove a ata a
candidata nesta versão. O workflow de triagem instala tesseract com idioma
português e pdfplumber junto com o Poppler.

Os 180 testes passaram. A verificação usou PDFs oficiais e a API do PNCP
sem acessar o D1. A versão está na branch de auditoria.
