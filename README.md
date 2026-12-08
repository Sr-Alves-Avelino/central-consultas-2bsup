# Central de Consultas — 2º B Sup

Migração em desenvolvimento para uma hospedagem Cloudflare independente do ChatGPT, com processamento externo em Python. **A interface e a API de leitura estão preparadas; a carga remota e as rotinas de coleta ainda não estão concluídas.** O endereço atual continua sendo utilizado durante a migração.

## Primeira etapa disponível

- Esquema compacto com atas, fornecedores e itens separados e pesquisa textual em português.
- Preparação local de um catálogo a partir de JSONL federal previamente filtrado e manifesto SHA-256.
- Comparação entre catálogos por identificadores estáveis: itens iguais não geram operações.
- Descrições completas e precisão decimal dos preços preservadas.
- Remoções retidas por padrão; somente uma extração validada e completa pode gerar um plano de exclusões.
- Testes de idempotência, alteração isolada, integridade, elegibilidade, precisão e atualização dos índices.
- Interface React independente do ChatGPT, com identidade visual e filtros preservados.
- API Cloudflare para consultar o catálogo compacto, ordenar, paginar e verificar uma ata no PNCP.
- Configuração do banco D1 criado para o projeto e workflow manual de publicação, sem publicação automática a cada push.
- Nenhuma rota pública de escrita; a nova coleta deverá usar a API autenticada do Cloudflare.

Não há token, base de dados, dados internos ou senha neste repositório. Os exemplos e testes usam dados fictícios. Os comandos abaixo são locais, não publicam nem gravam no Cloudflare.

## Executar

Python 3.11 ou superior, com SQLite/FTS5. Não requer bibliotecas externas.

```bash
python -m unittest discover -s tests -v
python tools/catalog.py build --source data/items.jsonl --manifest data/manifest.json --as-of 2026-12-07 --output data/catalog-20261207.sqlite
python tools/catalog.py compare --previous data/catalog-anterior.sqlite --current data/catalog-20261207.sqlite --output data/plan.jsonl
```

A data `--as-of` deve ser a data em que a extração foi filtrada. Para a primeira carga, omita `--previous`. Para incluir ausências como exclusões após conferir a completude da fonte, use `--allow-removals`. Um manifesto íntegro comprova a integridade da extração recebida, não a completude de todo o PNCP.

## Etapas seguintes

1. Validar a interface e a API na hospedagem real após configurar a credencial.
2. Implementar o aplicador D1 com checkpoints duráveis, idempotência e medição de `rows_written` incluindo índices. O plano offline **não** estima gravações reais D1.
3. Migrar a coleta incremental e a reconciliação de arquivos oficiais para Python, preservando pendências e dados válidos.
4. Configurar rotinas GitHub Actions com orçamento compartilhado e sem cobranças habilitadas.
5. Fazer a carga inicial em etapas e validar a nova publicação antes de substituir o endereço atual ou desativar as tarefas existentes.

O limite de armazenamento e a franquia diária são critérios de projeto, não garantia de capacidade ilimitada. A carga inicial e a manutenção terão medições independentes.

## Aplicação web e configuração

```bash
npm install
npm run check
node --experimental-strip-types tests/search.mjs
npm run build
npx wrangler deploy --dry-run
```

O `wrangler.json` contém somente identificadores não secretos da conta e do banco. A interface é compilada como arquivos estáticos; somente `/api/*` passa pelo Worker. Os ícones locais foram preservados, sem depender do antigo domínio. A página inicial pode abrir antes da carga; os módulos informam preparação até que os dados e sua cobertura sejam efetivamente confirmados.

Veja [a configuração da credencial](docs/cloudflare-setup.md). A publicação é manual em **Actions → Publicar no Cloudflare**. Não acione ainda para substituir o site atual: a migração dos dados e das rotinas precisa ser concluída. O workflow prepara as tabelas sem apagar dados existentes e publica um endereço `workers.dev`; não compra domínio nem habilita plano pago.
