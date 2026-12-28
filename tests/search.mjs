import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import {search} from '../src/search.ts';

const sqlite=new DatabaseSync(':memory:');
sqlite.exec(readFileSync(new URL('../db/schema.sql',import.meta.url),'utf8'));
const db={prepare(sql){const statement=sqlite.prepare(sql);let args=[];return {bind(...values){args=values;return this;},async first(){return statement.get(...args)||null;},async all(){return {results:statement.all(...args)};}};}};
const meta=(k,v)=>sqlite.prepare('INSERT OR REPLACE INTO metadata VALUES(?,?)').run(k,JSON.stringify(v));
await assert.rejects(search(db,{filters:{text:'papel'}}),/carga inicial/);
meta('ready',true);meta('revision','test-1');meta('complete',false);
const ata=sqlite.prepare('INSERT INTO atas(pncp,uasg,unit_name,ata,purchase,year,objeto,start,end) VALUES(?,?,?,?,?,?,?,?,?)');
ata.run('00394452000103-1-000001/2026-000001','160455','Unidade São Paulo','1/2026','90001','2026','Material de escritório','2026-01-01','2099-01-01');
ata.run('00394452000103-1-000002/2026-000001','160494','2º B Sup','2/2026','90002','2026','Papel','2026-01-01','2099-01-01');
ata.run('00394452000103-1-000003/2026-000001','160488','Outra unidade','3/2026','90003','2026','Material de escritório','2020-01-01','2021-01-01');
sqlite.prepare('INSERT INTO suppliers(document,name) VALUES(?,?)').run('12345678000100','Fornecedor São João');
const item=sqlite.prepare('INSERT INTO items(ata_id,item,supplier_id,code,kind,description,price) VALUES(?,?,1,123,?,?,?)');
for(let n=1;n<=27;n++)item.run(1,n,'Material',n===1?'Papel branco A4':'Caneta azul',String(n));
item.run(2,1,'Material','Papel do próprio batalhão','1');
item.run(3,1,'Material','Papel vencido','1');

sqlite.prepare('INSERT INTO snapshots (id,payload,checked_at) VALUES (?,?,?)')
 .run('ata-adhesion-inferred:00394452000103-1-000001/2026-000001',
      JSON.stringify({items:[[1,'12345678000100']]}),'2026-12-15');
let r=await search(db,{filters:{code:'123'},pageSize:10,order:'price_asc'});
assert.equal(r.totalCount,27);assert.equal(r.rows.length,10);assert.equal(r.rows[0].valorUnitario,1);
assert.equal(r.rows[0].adesaoInferida,true);
assert.equal(r.rows[1].adesaoInferida,false);
const seen=r.rows.map(x=>x.numeroItem);
while(r.nextCursor){r=await search(db,{filters:{code:'123'},pageSize:10,order:'price_asc',cursor:r.nextCursor});seen.push(...r.rows.map(x=>x.numeroItem));}
assert.equal(seen.length,27);assert.equal(new Set(seen).size,27);
r=await search(db,{filters:{text:'escritorio'},pageSize:100});assert.equal(r.totalCount,27);
r=await search(db,{filters:{text:'papel'}});assert.equal(r.totalCount,1);
meta('initialLoadComplete',false);meta('count',29);meta('expectedCount',255861);
r=await search(db,{filters:{text:'papel'}});assert.equal(r.initialLoadPending,true);assert.equal(r.loadedCount,29);assert.equal(r.expectedCount,255861);
r=await search(db,{filters:{unitName:'sao paulo',supplier:'sao joao',ata:'1/2026',purchase:'90001',year:'2026',item:'1'}});assert.equal(r.totalCount,1);
r=await search(db,{filters:{code:'123',minPrice:'5',maxPrice:'7'},order:'price_desc'});assert.deepEqual(r.rows.map(x=>x.valorUnitario),[7,6,5]);
r=await search(db,{filters:{code:'123'},pageSize:10});const cursor=r.nextCursor;
meta('revision','test-2');await assert.rejects(search(db,{filters:{code:'123'},pageSize:10,cursor}),/base ou os filtros/);
await assert.rejects(search(db,{filters:{uasg:"160490' OR 1=1"}}),/seis dígitos/);
await assert.rejects(search(db,{filters:{code:'123'},order:'DROP TABLE items'}),/Ordenação/);
assert.equal(sqlite.prepare('SELECT count(*) n FROM items').get().n,29);
r=await search(db,{filters:{uf:'SP',code:'123'},pageSize:10,order:'price_asc'});assert.equal(r.totalCount,27);
assert.equal(r.rows[0].ufGerenciadora,'SP');
const stateCursor=r.nextCursor;
r=await search(db,{filters:{uf:'SP',code:'123'},pageSize:10,order:'price_asc',cursor:stateCursor});assert.equal(r.rows[0].valorUnitario,11);
r=await search(db,{filters:{uf:'RJ',code:'123'}});assert.equal(r.totalCount,0);
await assert.rejects(search(db,{filters:{uf:'SP OR 1=1'}}),/Estado inválido/);
sqlite.prepare("UPDATE atas SET uasg='999999' WHERE id=1").run();
r=await search(db,{filters:{uf:'unknown',code:'123'}});assert.equal(r.totalCount,27);
r=await search(db,{filters:{uf:'SP',code:'123'}});assert.equal(r.totalCount,0);
sqlite.prepare('UPDATE items SET code=0, description=? WHERE ata_id=1 AND item=1').run('Papel branco A4');
await assert.rejects(search(db,{filters:{code:'0'}}),/CATMAT/);
r=await search(db,{filters:{text:'papel branco'}});
assert.equal(r.rows[0].codigoItem,0);
r=await search(db,{filters:{code:'123'}});
assert.equal(r.totalCount,26);
sqlite.prepare('INSERT INTO snapshots (id,payload,checked_at) VALUES (?,?,?)')
 .run('reviewed-recovery:00394452000103-1-000001/2026-000001',
      JSON.stringify({documentAta:'552/2027'}),'2026-12-28');
r=await search(db,{filters:{ata:'552/2027',item:'1'}});
assert.equal(r.rows[0].numeroAtaRegistroPreco,'1/2026');
assert.equal(r.rows[0].numeroAtaDocumento,'552/2027');
r=await search(db,{filters:{ataYear:'2027',item:'1'}});
assert.equal(r.totalCount,1);
r=await search(db,{filters:{ata:'1/2026',item:'1'}});
assert.equal(r.totalCount,1);
sqlite.close();
console.log('Buscas: vigência, UASG, acentos, objeto, descrição, filtros, ordenação, paginação e revisão aprovados.');
