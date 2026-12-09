"""Read-only aggregated failure counters. No record payloads or identifiers."""
import json
import os
import datetime as dt
from zoneinfo import ZoneInfo
from d1_import import D1, ROOT


def diagnose(client):
    from discovery_control import discovery_control
    print(json.dumps(dict(discoveryControl=discovery_control()),ensure_ascii=False),flush=True)
    # Return only fixed categories and counts; never return the raw error text.
    rows=client.rows('''SELECT CASE
      WHEN id>='new-ata-retry:' AND id<'new-ata-retry;' THEN 'new_atas'
      WHEN id>='participation-retry:' AND id<'participation-retry;' THEN 'gcalc'
      ELSE 'federal' END module,
      CASE
       WHEN json_extract(payload,'$.errorCode') IS NOT NULL AND json_extract(payload,'$.errorCode')<>'legacy_source_error' THEN json_extract(payload,'$.errorCode')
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
       OR (id>='new-ata-retry:' AND id<'new-ata-retry;')
      GROUP BY module,category ORDER BY module,category''')
    print(json.dumps(dict(failureCounts=rows)),flush=True)
    counts=client.rows("SELECT count(*) confirmedRecords,sum(CASE WHEN json_extract(payload,'$.identityRecovery.source')='Compras.gov/1_consultarARP' THEN 1 ELSE 0 END) recoveredIdentities,sum(CASE WHEN json_extract(payload,'$.supplierRecovery.source')='Compras.gov/3_consultarUnidadesItem' THEN 1 ELSE 0 END) recoveredSuppliers FROM snapshots WHERE id>='participation:' AND id<'participation;'")[0]
    print(json.dumps(dict(gcalcCounts=counts)),flush=True)
    day=dt.datetime.now(ZoneInfo('America/Sao_Paulo')).date()
    cutoff=dt.datetime.combine(day,dt.time(),ZoneInfo('America/Sao_Paulo')).astimezone(dt.timezone.utc).isoformat()
    coverage=client.rows("""SELECT count(*) savedCurrentItems,
      COALESCE(sum(CASE WHEN c.eligible=1 AND c.checked_at>=? THEN 1 ELSE 0 END),0) recheckedTodayItems,
      count(DISTINCT a.pncp) savedCurrentAtas,
      count(DISTINCT CASE WHEN c.eligible=1 AND c.checked_at>=? THEN a.pncp END) recheckedTodayAtas
      FROM items i JOIN atas a ON a.id=i.ata_id LEFT JOIN federal_ata_checks c ON c.pncp=a.pncp
      WHERE a.start<=? AND a.end>=? AND a.uasg<>'160494'""",cutoff,cutoff,day.isoformat(),day.isoformat())[0]
    print(json.dumps(dict(savedFederalCoverage=coverage,day=day.isoformat())),flush=True)
    own=client.rows("""SELECT json_extract(payload,'$.count') count,
      json_extract(payload,'$.complete') complete,json_extract(payload,'$.lastCompletedAt') lastCompletedAt,
      json_extract(payload,'$.lastAttemptAt') lastAttemptAt FROM snapshots WHERE id='own'""")
    state=client.rows("""SELECT json_extract(payload,'$.phase') phase,
      json_extract(payload,'$.checked') checked,json_extract(payload,'$.found') found,
      json_extract(payload,'$.pendingItems') pending,json_extract(payload,'$.lastAdvancedAt') lastAdvancedAt
      FROM snapshots WHERE id='refresh-participants-v1'""")
    dates=client.rows("SELECT key,value FROM metadata WHERE key IN ('count','sourceAt','syncThrough','recentThrough')")
    print(json.dumps(dict(ownCoverage=own,gcalcScan=state,federalDates=dates)),flush=True)


    newer=client.rows("""SELECT count(DISTINCT a.pncp) currentFederalAtas,
      count(DISTINCT CASE WHEN a.start>'2026-10-10' THEN a.pncp END) startsAfterOctober10,
      COALESCE(sum(CASE WHEN a.start>'2026-10-10' THEN 1 ELSE 0 END),0) itemsStartingAfterOctober10,
      max(a.start) latestStartDate
      FROM items i JOIN atas a ON a.id=i.ata_id
      WHERE a.uasg<>'160494' AND a.start<=date('now','-3 hours') AND a.end>=date('now','-3 hours')""")[0]
    print(json.dumps(dict(federalNewerDates=newer)),flush=True)

    block=client.rows("SELECT value FROM metadata WHERE key='newAtasBlock'")
    if block:print(json.dumps(dict(newAtasBlock=json.loads(block[0]['value']))),flush=True)

if __name__=='__main__':
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    diagnose(D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN','')))
