# Configuração Cloudflare e GitHub

Conta e banco D1 já informados pelo responsável estão em `wrangler.json`. Seus IDs são identificadores, não credenciais. O banco continuará vazio até a carga ser executada; cadastrar o ID não concede acesso nem transfere registros.

## Credencial de publicação

1. Entre no Cloudflare com a conta do projeto e abra **API Tokens**. A documentação atual indica **Account API tokens**; se o painel mostrar tokens de usuário, use uma credencial com acesso somente à conta do projeto.
2. Crie um token personalizado chamado `central-consultas-github`, com permissões **Account → Workers Scripts → Edit**, **Account → D1 → Edit** e **Account → Account Settings → Read**. Não selecione outras contas ou permissões de domínio: o projeto usa `workers.dev`.
3. Limite os recursos à conta específica do projeto. Caso o painel exija permissões adicionais, confira a mensagem antes de ampliá-las. Permissões não habilitam contratação de planos pagos.
4. Copie o token somente para o segredo do repositório: **GitHub → central-consultas-2bsup → Settings → Secrets and variables → Actions → New repository secret**.
5. Nome do segredo: `CLOUDFLARE_API_TOKEN`. Valor: o token copiado. Salve e não o envie por chat, screenshot, arquivo ou commit.

A credencial permite autenticar a publicação e a preparação do D1. Criá-la não executa o workflow. A coleta terá uma credencial separada, restrita ao D1, quando o aplicador estiver pronto.

## Antes de publicar

- Conferir **Actions → Validar aplicação e rotinas**.
- Concluir o aplicador incremental, a carga do banco e a coleta Python antes de considerar a migração pronta.
- Medir o consumo real D1 e preservar checkpoint; não recarregar toda a base dentro de um dia gratuito.
- Manter o site e as automações anteriores até a validação da nova publicação e das rotinas.

Fontes oficiais:

- https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/
- https://developers.cloudflare.com/d1/tutorials/import-to-d1-with-rest-api/
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
