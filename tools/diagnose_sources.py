"""Read-only aggregated failure counters. No record payloads or identifiers."""
import json
import os
from d1_import import D1, ROOT


def diagnose(client):
    # Return only fixed categories and counts; never return the raw error text.
    rows=client.rows('''SELECT CASE
      WHEN id>='participation-retry:' AND id<'participation-retry;' THEN 'gcalc'
      ELSE 'federal' END module,
      CASE
       WHEN json_extract(payload,'$.kind')='identity' THEN 'missing_pncp'
       WHEN json_extract(payload,'$.kind')='discovery' THEN 'missing_item_number'
       WHEN json_extract(payload,'$.error') LIKE '%Metadados de ata incompletos%' THEN 'missing_ata_metadata'
       WHEN json_extract(payload,'$.error') LIKE '%Esfera%' THEN 'unknown_sphere'
       WHEN json_extract(payload,'$.error') LIKE '%HTTP 429%' THEN 'rate_limit'
       WHEN json_extract(payload,'$.error') LIKE '%HTTP 5%' THEN 'source_server_error'
       WHEN json_extract(payload,'$.error') LIKE '%HTTP 404%' THEN 'http_not_found'
       WHEN json_extract(payload,'$.error') LIKE '%HTTP 4%' THEN 'http_client_error'
       WHEN json_extract(payload,'$.error') LIKE '%HTTP 3%' OR json_extract(payload,'$.error') LIKE '%Redirecionamento%' OR json_extract(payload,'$.error') LIKE '%redirecionamentos%' THEN 'http_redirect'
       WHEN json_extract(payload,'$.error') LIKE '%Item incompleto%' THEN 'item_validation'
       WHEN json_extract(payload,'$.error') LIKE '%Permissão%' THEN 'missing_permission'
       WHEN json_extract(payload,'$.error') LIKE '%Vigência%' THEN 'invalid_validity'
       WHEN json_extract(payload,'$.error') LIKE '%Identificador%' THEN 'invalid_pncp'
       WHEN json_extract(payload,'$.error') LIKE '%lote atômico%' THEN 'oversized_ata'
       WHEN json_extract(payload,'$.error') LIKE '%resposta PNCP%' THEN 'empty_pncp'
       WHEN json_extract(payload,'$.error') LIKE '%indisponível%' THEN 'transport_error'
       WHEN json_extract(payload,'$.error') LIKE '%fornecedor%' THEN 'supplier_identity'
       WHEN json_extract(payload,'$.error') LIKE '%itens%' THEN 'incomplete_items'
       ELSE 'other' END category,count(*) count
      FROM snapshots WHERE (id>='federal-retry:' AND id<'federal-retry;')
       OR (id>='federal-recent-retry:' AND id<'federal-recent-retry;')
       OR (id>='participation-retry:' AND id<'participation-retry;')
      GROUP BY module,category ORDER BY module,category''')
    print(json.dumps(dict(failureCounts=rows)),flush=True)
    counts=client.rows("SELECT count(*) confirmedRecords,sum(CASE WHEN json_extract(payload,'$.identityRecovery.source')='Compras.gov/1_consultarARP' THEN 1 ELSE 0 END) recoveredIdentities,sum(CASE WHEN json_extract(payload,'$.supplierRecovery.source')='Compras.gov/3_consultarUnidadesItem' THEN 1 ELSE 0 END) recoveredSuppliers FROM snapshots WHERE id>='participation:' AND id<'participation;'")[0]
    print(json.dumps(dict(gcalcCounts=counts)),flush=True)


if __name__=='__main__':
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    diagnose(D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN','')))
