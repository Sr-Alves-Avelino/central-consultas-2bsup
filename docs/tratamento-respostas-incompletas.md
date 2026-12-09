# Recuperação de respostas incompletas — 09/12/2026

## Diagnóstico real

Inventário somente de leitura nas filas, com saída agregada, sem documentos, descrições, valores ou payloads nos logs:

| Módulo | Categoria | Entradas encontradas | Tratativa |
| --- | --- | --- | --- |
| Federal | Redirecionamentos antigos do PNCP | 105 | Reconsultar com a rota de compra atual; prioridade para pendências sem esperar todo o histórico |
| Federal | Esfera do órgão não confirmada | 38 | Consultar o cadastro oficial do órgão pelo CNPJ exato, com `statusOrgao` obrigatório; manter pendente se inconclusivo |
| Federal | Metadados de ata ausentes na consulta por identificador | 2 | Buscar a listagem oficial por UASG e início de vigência e exigir o mesmo identificador PNCP |
| Federal | Itens incompletos | 1 | Consultar a rota geral, cruzar contrato exato e comprovar a quantidade completa |
| GCALC | Identificador PNCP ausente | 36 | Cruzar UASG, idCompra, número/ano da ata e as duas datas de vigência |
| GCALC | Número de item ausente | 10 | Descobrir os itens reais da ata, inclusive pela rota alternativa; nunca criar números de item |
| GCALC | Falha de transporte | 1 | Retomada com espera progressiva e preservação dos dados já confirmados |

As entradas das filas não equivalem necessariamente a atas distintas. Os totais descrevem o inventário consultado, não uma taxa de cobertura de toda a API.

## Validação com respostas oficiais

- Os 36 itens sem PNCP foram cruzados com 19 metadados oficiais de atas. O teste recuperou 36 identificadores únicos sem alterar descrição, item ou preço original.
- Em 33 desses itens, o fornecedor já estava informado. Dos três sem fornecedor, dois puderam ser recuperados da resposta completa de unidades participantes da UASG 160494, exigindo identidade e descrição correspondentes e um único fornecedor. Um permaneceu inconclusivo; não foi preenchido por suposição.
- A consulta alternativa recuperou os itens completos de uma ata de teste, com a quantidade igual à declarada nos metadados.
- O cadastro oficial do órgão confirmou a esfera federal de um caso de controle. Isso valida a rota e seus parâmetros, mas não significa que os 38 órgãos pendentes já foram classificados.

Essas verificações foram consultas e simulações locais: não devem ser confundidas com a gravação dos 36 casos no banco de produção.

## Proteções implementadas

1. **Cruzamento exato:** nenhuma associação por semelhança de nome. UASG, compra, ata e vigência devem coincidir; duplicidade ou contradição mantém a pendência. A proveniência fica no registro recuperado do GCALC.
2. **Paginação completa:** totais, páginas repetidas, mudanças de contagem e limites são verificados. Uma resposta parcial não autoriza substituir ou apagar itens. Na descoberta GCALC, mudanças de contagem podem reiniciar o recorte sem apagar confirmações anteriores.
3. **Vazio não comprova ausência:** uma consulta por identificador vazia tenta outra rota. Para aceitar uma ata com zero itens, é necessária comprovação explícita da quantidade. Respostas incompletas preservam os detalhes anteriores.
4. **Fornecedor ausente:** somente uma resposta completa da unidade participante, com identidade e descrição correspondentes, pode fornecer o documento faltante. Dados conflitantes permanecem pendentes.
5. **Campos essenciais:** preço ausente, inválido, negativo ou não finito, descrição ausente e número inválido impedem a confirmação. Valores nulos não viram o texto `None` no catálogo.
6. **Tentativas progressivas:** falhas de conteúdo começam em 30 minutos e aumentam até seis horas. Falhas de transporte começam em um minuto e aumentam até 15 minutos. `Retry-After` maior é respeitado. A categoria e o número de tentativas ficam na pendência.
7. **Fila de reparo:** usa cursores próprios para as filas recente e histórica, sem avançar os marcos de cobertura do histórico. Respeita as medições e limites já existentes. Atualiza o total de itens e a contagem global de pendências.
8. **Atas grandes:** acima de 200 itens, utiliza JSON em uma transação atômica em vez de centenas de comandos individuais. A linha auxiliar existe somente dentro da mesma transação. Se o conteúdo ainda exceder o limite de payload, permanece pendente; não é truncado.
9. **Gravação e retomada:** alterações e cursores continuam na mesma transação. Uma medição perdida bloqueia repetição cega. Os testes verificam rollback, preço preciso, busca textual e remoção somente após resposta completa.
10. **Sigilo do diagnóstico:** logs agregados por categoria, sem exportação dos exemplos de registros. A revisão automática bloqueou a proposta inicial de exemplos detalhados; ela foi substituída pelo diagnóstico agregado.

## Execução automática

Durante a janela paga já autorizada, cada nova rodada da carga inicial começa com até cinco minutos de GCALC e até dez minutos de reparos federais, antes da varredura geral. O fluxo antigo fixa o commit do disparo e não incorpora correções publicadas posteriormente. O novo fluxo `Recuperar pendências com cruzamentos oficiais` o substitui na mesma fila exclusiva de gravação, confere medições antes de retomar e usa checkout explícito de `main` em cada rodada. Se houver medição incerta, ele para antes de novas gravações.

A rotina diária também passa a executar um reparo limitado antes da reconciliação federal. Ela conserva o perfil gratuito como padrão e os orçamentos existentes. Não foram alteradas assinatura, cobrança ou identidade dos itens.

```bash
# Inspeção: nenhuma gravação remota
python tools/refresh_federal.py --pending-only

# Na rotina autorizada, com a credencial já configurada
python tools/refresh_federal.py --apply --pending-only --plan free --max-steps 40 --seconds 600

python -m unittest discover -s tests -q
```

A validação local passou em 100 testes. Inclui os cruzamentos, ambiguidades, paginação variável, fornecedor ausente, resposta vazia, Retry-After, limites, atas grandes, rollback e preservação dos marcos históricos.

## Limites conhecidos

Não existe garantia de sucesso quando a fonte não publica o dado necessário ou apresenta informações contraditórias. Os dez casos sem número de item, os 38 sem esfera e o fornecedor inconclusivo dependem de uma resposta verificável das rotas alternativas. Há tratativa para essas categorias, mas a recuperação de cada caso precisa ser confirmada pela execução. Pendência preservada e explicada não é marcada como sucesso.
