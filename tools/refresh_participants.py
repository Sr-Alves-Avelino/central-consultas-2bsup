"""Confirm GCALC participations, item by item, without using the retired site."""
import argparse
import copy
import datetime as dt
import json
import hashlib
import os
import re
import time

from catalog import canonical
from d1_import import D1, ROOT, measured, query
from source_recovery import metadata_for_item, recover_identity, recover_items, retry_details, supplier_from_units, validate_item
from refresh_own import (ID, TARGET, SourceError, active, load, now, official,
                         snapshot, today, validate_page)

STATE = 'refresh-participants-v1'
PREFIX = 'participation:'
DEFERRED = 'participation-retry:'
JOURNAL = '''CREATE TABLE IF NOT EXISTS participant_refresh_batches(
 cycle TEXT NOT NULL, step INTEGER NOT NULL, day TEXT NOT NULL,
 rows_written INTEGER, PRIMARY KEY(cycle,step))'''


def managers():
    # Same list as the application; prioritize the user's demonstration UASG.
    source = (ROOT / 'lib/participations.ts').read_text()
    ids = re.findall(r"\['(\d{6})',", source)
    if len(ids) != len(set(ids)) or not 1 <= len(ids) <= 30:
        raise ValueError('Lista de gerenciadoras inválida')
    return sorted(ids, key=lambda value: value != '160488')


def new_state():
    return dict(version=1, cycle=now(), day=today(), managers=managers(), manager=0,
                window=0, page=1, pages=None, expected=None, seen=0, pageIds=[],
                phase='items', items=[], item=0, unitPage=1, unitSeen=0,
                unitExpected=None, unitPages=None, matches=[], unitIds=[],
                checked=0, found=0, step=0, calls=0, status='running',
                startedAt=now(), retryAt=None, attempts=0, pendingItems=0)


def identity(item):
    return ':'.join((item['numeroControlePncpAta'], str(int(item['numeroItem'])),
                     str(item.get('niFornecedor', ''))))


def participant(row):
    return (str(row.get('codigoUnidade')) == TARGET
            and str(row.get('tipoUnidade', '')).strip().upper() == 'PARTICIPANTE'
            and not row.get('dataHoraExclusao'))


def supplier_matches(unit, item):
    # An explicit supplier must match; missing supplier is never guessed.
    doc = re.sub(r'\D', '', str(unit.get('fornecedor', '')).partition(' - ')[0])
    candidate = re.sub(r'\D', '', str(item.get('niFornecedor', '')))
    return bool(len(doc) in (11,14) and doc == candidate)


def reset_units(s):
    s.update(unitPage=1, unitSeen=0, unitExpected=None, unitPages=None, matches=[], unitIds=[], attempts=0, supplierCandidates=[])


def advance_item(s):
    s['item'] += 1
    reset_units(s)
    if s['item'] < len(s['items']):
        return
    s.update(items=[], item=0, phase='items')
    if s['page'] < max(1, s['pages']):
        s['page'] += 1
    else:
        if s['seen'] != s['expected']:
            raise SourceError('Contagem dos itens divergente; recorte não concluído.')
        s.update(window=s['window'] + 1, page=1, pages=None, expected=None, seen=0, pageIds=[])
        if s['window'] == 2:
            s.update(manager=s['manager'] + 1, window=0)
        if s['manager'] == len(s['managers']):
            s['phase'] = 'deferred'


def advance(state, fetch, stamp, deferred=None):
    s = copy.deepcopy(state)
    writes = []
    if s['phase']=='deferred' and deferred and deferred.get('kind')=='identity':
        original=deferred['item']
        data=fetch('2_consultarARPItem',deferred['params'])
        rows=validate_page(data,deferred['params']['pagina'])
        fields=('codigoUnidadeGerenciadora','numeroAtaRegistroPreco','numeroItem','niFornecedor')
        candidates=[r for r in rows if all(r.get(k)==original.get(k) for k in fields)]
        if len(candidates)!=1:
            raise SourceError('A fonte não retornou um item único para cruzamento.')
        row=candidates[0]
        if not row.get('numeroControlePncpAta'):
            row=recover_identity(row,fetch)
        if not ID.fullmatch(str(row.get('numeroControlePncpAta',''))):
            raise SourceError('A fonte ainda não informou o identificador PNCP do item.')
        if active(row,today()):
            writes.append(snapshot(DEFERRED+identity(row),dict(item=row,retryAt=stamp),stamp))
        writes.append(query('DELETE FROM snapshots WHERE id=?',deferred['pendingKey']))
        reset_units(s)
        s.pop('deferredId',None)
    elif s['phase']=='deferred' and deferred and deferred.get('kind')=='discovery':
        ident=deferred['pncp']
        data=fetch('2.1_consultarARPItem_Id',dict(numeroControlePncpAta=ident))
        rows=validate_page(data)
        if data['totalPaginas']>1 or len(rows)!=data['totalRegistros'] or not rows:
            raw=metadata_for_item(deferred['item'],fetch)
            if raw['numeroControlePncpAta']!=ident:
                raise SourceError('Cruzamento da descoberta retornou outra ata.')
            rows=recover_items(raw,fetch)
        valid={}
        for row in rows:
            if (row.get('numeroControlePncpAta')!=ident
                    or str(row.get('codigoUnidadeGerenciadora'))!=str(deferred['item']['codigoUnidadeGerenciadora'])
                    or not str(row.get('numeroItem','')).isdigit()):
                raise SourceError('A fonte ainda não informou a identificação completa dos itens da ata.')
            if active(row,today()):
                key=identity(row)
                fields=('numeroItem','niFornecedor','descricaoItem','codigoItem','tipoItem','valorUnitario',
                        'quantidadeHomologadaItem','dataVigenciaInicial','dataVigenciaFinal')
                if key in valid and any(valid[key].get(f)!=row.get(f) for f in fields):
                    raise SourceError('Itens recuperados com dados conflitantes; pendência preservada.')
                valid[key]=row
        for key,row in valid.items():
            writes.append(snapshot(DEFERRED+key,dict(item=row,retryAt=stamp),stamp))
        writes.append(query('DELETE FROM snapshots WHERE id=?',DEFERRED+'discovery:'+ident))
        reset_units(s)
        s.pop('deferredId',None)
    elif s['phase'] == 'items':
        base = dt.date.fromisoformat(s['day'])
        start = base - dt.timedelta(days=364 if s['window'] == 0 else 729)
        end = base if s['window'] == 0 else base - dt.timedelta(days=365)
        params = dict(codigoUnidadeGerenciadora=s['managers'][s['manager']],
            dataVigenciaInicialMin=start.isoformat(), dataVigenciaInicialMax=end.isoformat(),
            pagina=s['page'], tamanhoPagina=100)
        data = fetch('2_consultarARPItem',params)
        rows = validate_page(data, s['page'])
        if s['expected'] is not None and (s['expected'] != data['totalRegistros'] or s['pages'] != data['totalPaginas']):
            raise SourceError('A contagem mudou durante a paginação; revisão do recorte necessária.')
        s['expected'], s['pages'] = data['totalRegistros'], data['totalPaginas']
        fingerprint = hashlib.sha256(canonical(rows).encode()).hexdigest()
        if fingerprint in s['pageIds'] and rows:
            raise SourceError('A fonte repetiu uma página de itens.')
        s['pageIds'].append(fingerprint)
        kept = {}
        for item in rows:
            if (str(item.get('codigoUnidadeGerenciadora')) != s['managers'][s['manager']]
                    or not start.isoformat() <= str(item.get('dataVigenciaInicial', ''))[:10] <= end.isoformat()):
                raise SourceError('A fonte retornou item fora do recorte ou inválido.')
            if not ID.fullmatch(str(item.get('numeroControlePncpAta',''))):
                key=DEFERRED+'identity:'+hashlib.sha256(canonical([params,[item.get(k) for k in ('codigoUnidadeGerenciadora','numeroAtaRegistroPreco','numeroItem','niFornecedor')]]).encode()).hexdigest()
                if any(w['params'][0]==key for w in writes):continue
                writes.append(snapshot(key,dict(kind='identity',item=item,params=params,pendingKey=key,
                    retryAt=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5)).isoformat(),
                    error='Identificador PNCP ausente na fonte; item não confirmado.'),stamp))
                continue
            if not str(item.get('numeroItem','')).isdigit():
                # Keep incomplete source rows visible as pending atas, without
                # stalling all valid candidates on this page or inventing an item.
                if active(item,s['day']):
                    pending_key=DEFERRED+'discovery:'+item['numeroControlePncpAta']
                    if not any(w['params'][0]==pending_key for w in writes):
                        writes.append(snapshot(pending_key,
                            dict(kind='discovery',pncp=item['numeroControlePncpAta'],item=item,
                                 retryAt=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5)).isoformat(),
                                 error='A fonte não informou o número do item.'),stamp))
                continue
            key = identity(item)
            if active(item, s['day']):
                fields=('numeroItem','niFornecedor','descricaoItem','codigoItem','tipoItem','valorUnitario',
                        'quantidadeHomologadaItem','dataVigenciaInicial','dataVigenciaFinal')
                if key in kept and any(kept[key].get(f)!=item.get(f) for f in fields):
                    raise SourceError('Itens repetidos com dados conflitantes; conferência necessária.')
                kept[key]=item
        s.update(seen=s['seen'] + len(rows), items=list(kept.values()), item=0, phase='units')
        if not kept:
            # advance_item increments an index; empty page needs no item count.
            advance_item(s)
    elif s['phase'] in ('units', 'deferred'):
        if s['phase'] == 'deferred':
            if deferred is None:
                s.update(status='complete', completedAt=stamp)
                return s, writes
            item = deferred['item']
            # A deferred item is read afresh from its first units page.
            if not s.get('deferredId'):
                reset_units(s)
                s['deferredId'] = identity(item)
        else:
            item = s['items'][s['item']]
        data = fetch('3_consultarUnidadesItem', dict(numeroAta=item['numeroAtaRegistroPreco'],
            unidadeGerenciadora=str(item['codigoUnidadeGerenciadora']),
            numeroItem=str(item['numeroItem']), pagina=s['unitPage'], tamanhoPagina=100))
        rows = validate_page(data, s['unitPage'])
        if s['unitExpected'] is not None and (s['unitExpected'] != data['totalRegistros'] or s['unitPages'] != data['totalPaginas']):
            raise SourceError('A contagem de unidades mudou durante a paginação.')
        s['unitExpected'], s['unitPages'] = data['totalRegistros'], data['totalPaginas']
        fingerprint = hashlib.sha256(canonical(rows).encode()).hexdigest()
        if fingerprint in s['unitIds'] and rows:
            raise SourceError('A fonte repetiu uma página de unidades.')
        s['unitIds'].append(fingerprint)
        for row in rows:
            # Validate fields supplied by the source; never accept a conflicting identity.
            if ((row.get('numeroAta') is not None and str(row['numeroAta']) != str(item['numeroAtaRegistroPreco']))
                    or (row.get('numeroItem') is not None and str(row['numeroItem']).lstrip('0') != str(item['numeroItem']).lstrip('0'))
                    or (row.get('unidadeGerenciadora') is not None and str(row['unidadeGerenciadora']) != str(item['codigoUnidadeGerenciadora']))):
                raise SourceError('A fonte retornou unidades de outro item.')
            if participant(row) and not item.get('niFornecedor'):
                s.setdefault('supplierCandidates',[]).append(row)
            elif participant(row) and supplier_matches(row, item):
                s['matches'].append(row)
            elif participant(row) and not str(row.get('fornecedor','')).strip():
                raise SourceError('Participação sem identificação do fornecedor; confirmação anterior preservada.')
        s['unitSeen'] += len(rows)
        if s['unitPage'] < max(1, s['unitPages']):
            s['unitPage'] += 1
        else:
            if s['unitSeen'] != s['unitExpected']:
                raise SourceError('Lista de unidades incompleta; confirmação anterior preservada.')
            if not item.get('niFornecedor'):
                item=supplier_from_units(item,s.get('supplierCandidates',[]),TARGET)
                s['matches']=[row for row in s['supplierCandidates'] if supplier_matches(row,item)]
            validate_item(item)
            key = identity(item)
            signatures = {canonical({k:r.get(k) for k in ('codigoUnidade','tipoUnidade','fornecedor',
                'quantidadeRegistrada','saldoRemanejamentoEmpenho','dataHoraExclusao')}) for r in s['matches']}
            if len(signatures) > 1:
                raise SourceError('Mais de uma participação correspondente; exige conferência.')
            if s['matches']:
                confirmed = max(s['matches'], key=lambda r:str(r.get('dataHoraAtualizacao','')))
                record = dict(item, participation=confirmed, confirmedAt=stamp, scanStartedAt=s['startedAt'])
                writes.append(snapshot(PREFIX + key, record, stamp))
                s['found'] += 1
            else:
                # Recoverable public snapshot only, after complete source evidence.
                writes.append(query('DELETE FROM snapshots WHERE id=?', PREFIX + key))
            writes.append(query('DELETE FROM snapshots WHERE id=?', DEFERRED + key))
            if deferred and not deferred['item'].get('niFornecedor'):
                writes.append(query('DELETE FROM snapshots WHERE id=?',DEFERRED+identity(deferred['item'])))
            s['checked'] += 1
            if s['phase'] == 'deferred':
                reset_units(s)
                s.pop('deferredId', None)
            else:
                advance_item(s)
    else:
        raise ValueError('Fase desconhecida')
    s.update(step=s['step'] + 1, calls=s['calls'] + 1, retryAt=None, error=None, lastAdvancedAt=stamp, attempts=0)
    return s, writes


def summary(s, count, pending, stamp):
    complete = s['status'] == 'complete' and not pending and s['day'] == today()
    scan = {k: s.get(k) for k in ('managers','manager','phase','checked','found','status','lastAdvancedAt','completedAt')}
    scan['pendingItems'] = pending
    return dict(ready=count > 0, complete=complete, count=count, pending=pending,
        lastAttemptAt=stamp, lastCompletedAt=stamp if complete else None,
        lastConfirmedAt=s.get('lastConfirmedAt'), scans=[scan], storage='participation-snapshots-v1',
        note=f"Participações confirmadas item a item para a UASG {TARGET}. Descoberta: inícios de vigência nos últimos 730 dias, nas {len(s['managers'])} gerenciadoras acompanhadas. Levantamento {'concluído no recorte' if complete else 'parcial'}.",
        message=None if complete else 'Levantamento em andamento; ausência de resultados não comprova ausência de participações.')


def usage(client, day):
    allowed=('import_batches','own_refresh_batches','participant_refresh_batches','federal_refresh_batches')
    found=client.rows("SELECT name FROM sqlite_master WHERE type='table' AND name IN(?,?,?,?)",*allowed)
    tables=[r['name'] for r in found if r['name'] in allowed]
    if not tables:return 0
    sql=' UNION ALL '.join(f'SELECT COALESCE(SUM(rows_written),0) spent,COUNT(*)-COUNT(rows_written) uncertain FROM {t} WHERE day=?' for t in tables)
    row=client.rows('SELECT SUM(spent) spent,SUM(uncertain) uncertain FROM ('+sql+')',*([day]*len(tables)))[0]
    if row['uncertain']:raise RuntimeError('Medição pendente de outro escritor; não repetir automaticamente.')
    return row['spent']


def run(client, fetch=official, max_steps=30000, seconds=18000, plan='free'):
    if plan not in ('free','paid') or not 1 <= max_steps <= 50000 or not 1 <= seconds <= 18000:
        raise ValueError('Limites inválidos')
    budget = 20000 if plan == 'free' else 5000000
    client.batch([query(JOURNAL), query('CREATE INDEX IF NOT EXISTS participant_refresh_day ON participant_refresh_batches(day)')])
    s = load(client, STATE)
    if not s or (s['status'] == 'complete' and s['day'] != today()):
        s = new_state()
    deadline = time.monotonic() + seconds
    completed_steps=0
    while completed_steps<max_steps:
        if s['status'] == 'complete':
            return dict(status='complete', checked=s['checked'], found=s['found'])
        if time.monotonic() + 50 >= deadline:
            return dict(status='paused', reason='time', checked=s['checked'])
        if client.rows('SELECT step FROM participant_refresh_batches WHERE rows_written IS NULL LIMIT 1'):
            raise RuntimeError('Lote sem medição confirmada; não repetir automaticamente.')
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        if usage(client, day) + 5000 > budget:
            return dict(status='paused', reason='daily_write_budget', checked=s['checked'])
        if s.get('retryAt'):
            delay = (dt.datetime.fromisoformat(s['retryAt']) - dt.datetime.now(dt.timezone.utc)).total_seconds()
            if delay > 0:
                if delay > 300 or time.monotonic() + delay + 50 >= deadline:
                    return dict(status='paused', reason='source_retry', retryAt=s['retryAt'])
                # Small waits keep progress observable, respecting the source deadline.
                time.sleep(min(delay, 30))
                continue
        deferred = None
        if s['phase'] == 'deferred':
            key = DEFERRED + s['deferredId'] if s.get('deferredId') else None
            rows = client.rows('SELECT id,payload FROM snapshots WHERE id=?', key) if key else client.rows("SELECT id,payload FROM snapshots WHERE id>=? AND id<? ORDER BY json_extract(payload,'$.retryAt'),id LIMIT 1", DEFERRED, DEFERRED+'\uffff')
            deferred = json.loads(rows[0]['payload']) if rows else None
            if deferred is None:
                # Revalidate previously confirmed records even when discovery no
                # longer returns them. Absence from discovery never deletes data.
                old = (client.rows('SELECT payload FROM snapshots WHERE id=?',PREFIX+s['deferredId'])
                       if s.get('deferredId') else client.rows('''SELECT payload FROM snapshots
                       WHERE id>=? AND id<? AND COALESCE(json_extract(payload,'$.scanStartedAt'),'')<>?
                       AND substr(json_extract(payload,'$.dataVigenciaFinal'),1,10)>=?
                       ORDER BY id LIMIT 1''',PREFIX,PREFIX+'\uffff',s['startedAt'],today()))
                if old:
                    deferred=dict(item=json.loads(old[0]['payload']),retryAt=now())
            if deferred and dt.datetime.fromisoformat(deferred['retryAt']) > dt.datetime.now(dt.timezone.utc):
                return dict(status='paused', reason='pending_items', retryAt=deferred['retryAt'])
        stamp = now()
        try:
            next_s, writes = advance(s, fetch, stamp, deferred)
            if any(w['params'] and str(w['params'][0]).startswith(PREFIX) and w['sql'].startswith('INSERT') for w in writes):
                next_s['lastConfirmedAt'] = stamp
        except SourceError as error:
            next_s = copy.deepcopy(s)
            attempts = s.get('attempts',0) + 1
            retry = error.retry_at or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=60)).isoformat()
            next_s.update(step=s['step'] + 1, attempts=attempts, error=str(error), retryAt=retry)
            writes = []
            if s['phase']=='items' and attempts>=2 and ('contagem mudou' in str(error) or 'repetiu uma página' in str(error)):
                next_s.update(page=1,pages=None,expected=None,seen=0,pageIds=[],items=[],item=0)
            if s['phase']=='deferred' and deferred and deferred.get('kind') in ('discovery','identity') and 'HTTP 429' not in str(error) and not error.retry_at:
                details=retry_details(error,int(deferred.get('attempts',0))+1)
                writes.append(snapshot(deferred.get('pendingKey') or DEFERRED+'discovery:'+deferred['pncp'],dict(deferred,error=str(error),**details),stamp))
                next_s.update(retryAt=None,attempts=0)
            elif s['phase'] in ('units','deferred') and attempts >= 2 and 'HTTP 429' not in str(error) and not error.retry_at:
                item = deferred['item'] if deferred else s['items'][s['item']]
                details=retry_details(error,int((deferred or {}).get('attempts',0))+1)
                writes.append(snapshot(DEFERRED + identity(item), dict(item=item,error=str(error),**details),stamp))
                if s['phase'] == 'units':
                    advance_item(next_s)
                else:
                    reset_units(next_s)
                    next_s.pop('deferredId', None)
                next_s.update(retryAt=None, attempts=0)
        count = client.rows('SELECT count(*) n FROM snapshots WHERE id>=? AND id<?', PREFIX, PREFIX+'\uffff')[0]['n']
        # Changes in this transaction are reflected exactly in the public summary.
        for write in writes:
            key = write['params'][0] if write['sql'].startswith('INSERT') else write['params'][0]
            if isinstance(key,str) and key.startswith(PREFIX):
                exists = bool(client.rows('SELECT id FROM snapshots WHERE id=?', key))
                count += (0 if exists else 1) if write['sql'].startswith('INSERT') else (-1 if exists else 0)
        pending = client.rows('SELECT count(*) n FROM snapshots WHERE id>=? AND id<?', DEFERRED, DEFERRED+'\uffff')[0]['n']
        for write in writes:
            key = write['params'][0]
            if isinstance(key,str) and key.startswith(DEFERRED):
                exists = bool(client.rows('SELECT id FROM snapshots WHERE id=?', key))
                pending += (0 if exists else 1) if write['sql'].startswith('INSERT') else (-1 if exists else 0)
        next_s['pendingItems'] = pending
        next_s['found'] = count
        payload = summary(next_s, count, pending, stamp)
        writes += [snapshot(STATE, next_s, stamp), snapshot('participants',payload,stamp),
            query('INSERT INTO participant_refresh_batches(cycle,step,day) VALUES(?,?,?)',s['cycle'],s['step'],day)]
        if len(canonical(writes).encode()) > 500000:
            raise ValueError('Lote excede 500 KB; dados preservados sem truncamento.')
        result = client.batch(writes)
        cost = measured(result)
        client.batch([query('UPDATE participant_refresh_batches SET rows_written=? WHERE cycle=? AND step=? AND rows_written IS NULL',cost+10,s['cycle'],s['step'])])
        if any(r.get('meta',{}).get('size_after',0) > 450000000 for r in result):
            return dict(status='paused',reason='storage')
        s = next_s
        completed_steps+=1
        print(canonical(dict(status=s['status'],phase=s['phase'],manager=s['manager'],
            checked=s['checked'],found=count,pending=pending,error=s.get('error'))),flush=True)
    return dict(status=s['status'],reason='max_steps',checked=s['checked'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--plan',choices=('free','paid'),default='free')
    parser.add_argument('--max-steps',type=int,default=30000)
    parser.add_argument('--seconds',type=int,default=18000)
    args = parser.parse_args()
    if not args.apply:
        print(canonical(dict(mode='inspection-only',managers=managers(),remoteWrites=0)))
        return
    config=json.loads((ROOT/'wrangler.json').read_text())
    binding=next(d for d in config['d1_databases'] if d['binding']=='DB')
    client=D1(config['account_id'],binding['database_id'],os.environ.get('CLOUDFLARE_API_TOKEN',''))
    print(canonical(run(client,plan=args.plan,max_steps=args.max_steps,seconds=args.seconds)))


if __name__=='__main__':
    main()
