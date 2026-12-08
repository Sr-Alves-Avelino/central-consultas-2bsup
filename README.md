# Central de Consultas — 2º B Sup

Migração em desenvolvimento para uma hospedagem Cloudflare independente do ChatGPT, com processamento externo em Python. **Este repositório ainda não contém a aplicação completa e não está pronto para publicação.** O endereço atual continua sendo utilizado durante a migração.

## Primeira etapa disponível

- Esquema compacto com atas, fornecedores e itens separados e pesquisa textual em português.
- Preparação local de um catálogo a partir de JSONL federal previamente filtrado e manifesto SHA-256.
- Comparação entre catálogos por identificadores estáveis: itens iguais não geram operações.
- Descrições completas e precisão decimal dos preços preservadas.
- Remoções retidas por padrão; somente uma extração validada e completa pode gerar um plano de exclusões.
- Testes de idempotência, alteração isolada, integridade, elegibilidade, precisão e atualização dos índices.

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

1. Adaptar a interface e as consultas para este esquema, preservando filtros e paginação.
2. Implementar o aplicador D1 com checkpoints duráveis, idempotência e medição de `rows_written` incluindo índices. O plano offline **não** estima gravações reais D1.
3. Migrar a coleta incremental e a reconciliação de arquivos oficiais para Python, preservando pendências e dados válidos.
4. Configurar rotinas GitHub Actions com orçamento compartilhado e sem cobranças habilitadas.
5. Fazer a carga inicial em etapas e validar a nova publicação antes de substituir o endereço atual ou desativar as tarefas existentes.

O limite de armazenamento e a franquia diária são critérios de projeto, não garantia de capacidade ilimitada. A carga inicial e a manutenção terão medições independentes.
