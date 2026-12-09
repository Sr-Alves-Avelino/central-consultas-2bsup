# Cadastro automático da UF dos fornecedores

A rotina `Registrar UFs dos fornecedores` consulta o Compras.gov pelo CNPJ completo, com o parâmetro obrigatório `ativo=true`. Só tenta `ativo=false` quando recebe uma página completa e vazia de ativos. Rejeita respostas de outro CNPJ, UF inválida, paginação incompleta ou localizações conflitantes.

## Dados armazenados

O próprio coletor cria, sem alterar tabelas existentes, `supplier_locations` e `supplier_location_batches`. A chave é o CNPJ completo normalizado, independente das variações do nome do fornecedor. São registrados UF, município, URL da fonte, horário da confirmação, última tentativa, próxima tentativa e situação. Não são armazenados contatos nem sócios. `source_updated_at` permanece nulo: a fonte não forneceu data de atualização cadastral nesse retorno.

CNPJs das atas próprias e participações confirmadas têm prioridade sobre o catálogo federal. A descoberta é refeita a cada execução, incluindo fornecedores novos e deduplicando todas as fontes. CPF, documento inválido e CNPJ alfanumérico ainda não suportado aparecem na contagem de documentos não processados; não recebem UF estimada. O filtro de UF do fornecedor será distinto da UF da UASG gerenciadora e do local de entrega.

## Agenda e limites

- Publicar o coletor dispara um piloto de até 20 fornecedores, limitado a dez minutos.
- Depois, o GitHub Actions agenda retomadas no minuto 23 de cada hora, de até 200 fornecedores e 25 minutos. O horário real depende da fila do GitHub e da disponibilidade da fonte.
- Cadastros confirmados são revistos após 30 dias. Ausentes nas consultas de ativos e inativos são revistos após sete dias. Falhas aguardam pelo menos uma hora e respeitam `Retry-After` quando maior.
- A janela de aceleração já autorizada termina em 09/12/2026 às 23h59 de Brasília: até lá, este coletor tem orçamento próprio de 20 mil gravações medidas por dia UTC. Depois, retorna automaticamente a 1.500, sem alterar assinatura ou cobrança. Esses limites são tetos, não metas de uso.
- Cada execução verifica o diário antes dos lotes e reserva margem. Se uma resposta de gravação ou a confirmação da medição se perder, as próximas execuções param para reconciliação, sem repetir cegamente. O limite é por este coletor, não um medidor da conta inteira.

A rotina usa uma fila exclusiva `supplier-locations`, pois escreve apenas nas duas tabelas novas. Assim não cancela nem substitui os trabalhos de carga inicial na fila `cloudflare-publication`. O orçamento gratuito adicional de 1.500 gravações cabe na margem de 5.000 das rotinas principais. Não há alteração de itens, atas, preços, quantidades, cursores ou medições dessas cargas.

Em uma falha posterior, UF, município e data da última confirmação são preservados, e a nova tentativa fica pendente. A existência de uma UF armazenada não significa atualização cadastral em tempo real. Concluir um lote também não significa completar todos os fornecedores.

## Operação e validação

```bash
# Sem credencial e sem gravação remota:
python tools/refresh_supplier_locations.py

# Com a credencial já configurada no GitHub:
python tools/refresh_supplier_locations.py --apply --max-suppliers 20 --seconds 600

python -m unittest discover -s tests -p test_supplier_locations.py -v
```

Os logs mostram CNPJs elegíveis descobertos, documentos não processados, confirmações, pendências e motivo de pausa. Os testes cobrem prioridade entre os três módulos, deduplicação, ativos/inativos, identidade exata, UF inválida, falha da fonte, preservação do cadastro anterior, retomada, orçamento e perda da resposta de gravação.

Esta etapa prepara os dados. Ainda não adiciona o filtro de UF do fornecedor à interface.
