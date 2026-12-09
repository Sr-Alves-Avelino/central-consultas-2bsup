# Consulta de itens por pregão e filtro de UF

Atas gerenciadas e participações abrem uma lista única de itens por pregão,
reunindo as atas desse pregão. Busca por descrição/fornecedor, código CATMAT ou
CATSER, tipo e ordenação por descrição, preço ou número são locais. A lista
apresenta 24 registros por vez, preservando ata, item e fornecedor na identidade.
Nos detalhes aparecem ata, vigência, fornecedor e quantidades informadas.

Atas próprias carregam detalhes salvos apenas ao abrir o pregão, com duas
requisições simultâneas no máximo. Falhas deixam aviso de lista parcial e
permitem nova tentativa. Fechar o pregão cancela requisições pendentes.
As consultas não disparam coleta de fontes nem gravam dados.

O filtro Estado da gerenciadora está nos três módulos. A UF refere-se ao
cadastro da UASG, não ao local de entrega ou ao fornecedor. A tabela
lib/uasg-uf.ts contém 1.244 UASGs confirmadas no cadastro oficial PNCP em
09/12/2026, a partir de /api/pncp/v1/orgaos/{cnpj}/unidades e do campo
municipio.uf.siglaUF. Ela é uma fotografia parcial do cadastro; não é uma
consulta em tempo real e não tem atualização automática neste ajuste.
A API /modulo-uasg/1_consultarUasg retornou 404 durante a preparação.

Códigos ausentes ou conflitantes ficam em UF não identificada. Todos os
estados mantém esses registros; selecionar uma UF inclui apenas códigos
confirmados para aquela UF. A interface explicita essa limitação. A busca
federal filtra por UF no servidor antes de contar, ordenar e paginar,
com parâmetros SQL vinculados e opção específica para UF não identificada.
Nenhuma coluna ou tabela do banco é alterada por esta publicação.
