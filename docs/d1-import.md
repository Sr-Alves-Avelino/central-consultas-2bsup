# Importação inicial retomável

A publicação está disponível, mas o banco começa sem os dados. Este importador
prepara a etapa da carga federal compacta. Ainda não substitui a coleta nem a
reconciliação incremental e não importa os módulos de atas gerenciadas e
participações.

## Inspeção sem acesso remoto

```bash
python tools/d1_import.py --catalog data/catalog.sqlite
```

Confere integridade, contagens e identidades, e calcula SHA-256 do catálogo.
Não exige token nem acessa a rede. Use um catálogo produzido por `catalog.py
build`, com a fonte e o manifesto íntegros. O arquivo deve ficar imutável
durante a carga. Uma extração íntegra não comprova atualização até hoje.

## Piloto no D1

Depois de preparar `db/schema.sql`, disponibilize `CLOUDFLARE_API_TOKEN` apenas
no ambiente autorizado do executor. Nunca inclua a credencial no comando,
no catálogo, nos arquivos ou no Git. O destino vem de `wrangler.json`.

```bash
python tools/d1_import.py --catalog data/catalog.sqlite --apply
```

O padrão é apenas um lote de até dez atas. O importador primeiro importa atas,
depois itens. Use o mesmo arquivo e o mesmo comando para retomar. O checkpoint
fica no próprio D1. Para avançar mais lotes, existe `--max-batches`; só aumente
depois de medir o piloto no D1 real.

Todos os executores de escrita devem usar uma mesma exclusão de execução no
GitHub Actions, incluindo publicação/preparação de esquema. **Há um workflow manual para o piloto; nenhuma
agenda de carga está habilitada nesta etapa.** Não há alteração de plano pago.

## Interrupções e preservação

- Dados e checkpoint de cada lote são gravados na mesma transação. Uma guarda
  rejeita um executor com checkpoint antigo. Não use `BEGIN`/`COMMIT` na API.
- Falha de rede não gera repetição automática. Na retomada, o checkpoint remoto
  informa o que foi confirmado. Se a medição se perder, as escritas param pelo
  restante do dia UTC, preservando o avanço já confirmado.
- Registros iguais não são regravados. Correção do nome do fornecedor não
  duplica um item. Preços mantêm a precisão textual e descrições não são cortadas.
- Não há exclusões nem limpeza da base. Um banco com dados sem checkpoint ou um
  arquivo diferente do associado ao checkpoint exige reconciliação explícita.
- Somente a conclusão de todos os lotes libera a pesquisa inicial. A cobertura
  continua `complete=false`, sem data de atualização completa, até reconciliar
  as fontes. Os módulos próprios/participantes continuam independentes.

## Consumo

O diário remoto registra `rows_written` retornado pelo D1, que inclui índices,
com margem adicional para a confirmação do próprio diário. O padrão pausa
antes de iniciar um novo lote quando o consumo registrado mais a margem por
lote ultrapassa 20 mil. Esse é um **limiar operacional**, não um teto garantido:
o custo de um lote só é conhecido depois da resposta, e outras aplicações,
consultas, criação de esquema e armazenamento não estão incluídos nesse diário.
A margem padrão de 5 mil não é uma estimativa certificada do custo de FTS5.

A carga extensa exige medição real, orçamento compartilhado de leituras e
escritas da conta, fiscalização de armazenamento e execução distribuída em dias.
Os testes SQLite verificam SQL, transações e retomada; não medem faturamento D1.

## Verificações realizadas nesta etapa

Testes locais cobrem retomada, lote revertido por erro, resposta perdida após
commit, falha de confirmação da medição, execução concorrente com checkpoint
antigo, repetição sem duplicação, troca de catálogo, proteção de dados existentes,
pausa pelo orçamento, precisão e atualização do índice de pesquisa.

Fontes técnicas:

- https://developers.cloudflare.com/api/resources/d1/subresources/database/methods/query/
- https://developers.cloudflare.com/d1/sql-api/sql-statements/
- https://developers.cloudflare.com/d1/platform/pricing/

## Execução pelo GitHub sem expor o token

O workflow manual **Importar catálogo no D1** recebe o ID de um artifact deste
mesmo repositório, contendo somente `catalog.sqlite`, e o SHA-256 conferido.
Ele baixa e inspeciona o arquivo; por padrão não grava no D1. A opção `apply`
executa somente um lote piloto usando o segredo já cadastrado no GitHub.
A carga compartilha a exclusão de execução com o workflow de publicação.

O artifact precisa ser disponibilizado por uma rotina autorizada de preparação
antes da execução. Esse workflow não recebe URL arbitrária, não gera a extração
oficial e não envia dados locais sozinho. Não foi executado no D1 nesta etapa.
A repetição usa o mesmo artifact e hash; retenha o arquivo até a carga terminar.
Não habilite agenda antes de implementar coleta e orçamento compartilhado.
