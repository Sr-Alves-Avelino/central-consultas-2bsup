# Primeira rodada de leitura de formatos e totais

A amostra tem 100 PDFs do diagnóstico de 15/12/2026. São 79 com número
e valor visíveis na mesma linha e 21 com possíveis rótulos alternativos
de total. As versões anterior e ajustada foram comparadas nos mesmos
arquivos. O CSV registra as contagens e a conciliação de cada ata.

| Medida | Antes | Depois |
| --- | ---: | ---: |
| Atas com linhas conciliadas com o total do documento | 0 | 12 |
| Atas adicionais com linhas reconhecidas sem conciliação | 0 | 3 |

A leitura passou a reconhecer rótulos de total dentro da seção assinada,
quantidades inteiras impressas com parte decimal zero e células de
quantidade máxima separadas da linha de preço. O preço, a quantidade
impressa e o total da linha precisam concordar. O cadastro de reserva
fica fora da leitura desse formato.

Das 15 atas com ganho na comparação, 11 cruzaram com o PNCP e somam 36
itens candidatos. Duas ficaram pendentes por falta de correspondência
na homologação, nos itens 61 da contratação 010697/2026 e 5 da
023183/2026. Duas ainda precisam conciliar seus totais, nas contratações
022611/2026 e 025456/2025. A consulta levou 37,96 segundos e não acessou
o D1. As 11 atas candidatas ainda precisam de revisão documental antes
de uma simulação de inclusão. A amostra foi selecionada pelos motivos
do diagnóstico e não permite estimar a taxa geral de inclusão.

Os 178 testes passaram. A implementação está na branch de auditoria.
