import {stateCodes,stateOf} from '../lib/geography.ts';
import {filtersOf,normal} from '../lib/adhesion-search.ts';

export interface Database {
 prepare(sql:string):{
  bind(...args:unknown[]):ReturnType<Database['prepare']>;
  first<T=any>():Promise<T|null>;
  all<T=any>():Promise<{results:T[]}>;
 };
}

function sqlNormal(column:string){
 let value=`COALESCE(${column},'')`;
 for(const [letters,plain]of [['áàâãÁÀÂÃ','a'],['éêÉÊ','e'],['íÍ','i'],['óôõÓÔÕ','o'],['úüÚÜ','u'],['çÇ','c']])
  for(const letter of letters)value=`replace(${value},'${letter}','${plain}')`;
 return `lower(${value})`;
}
const orders:Record<string,[string,string,string]>={
 expiry:['a.end','ASC','Próximos vencimentos'],expiry_desc:['a.end','DESC','Vencimentos mais distantes'],
 price_asc:['CAST(i.price AS REAL)','ASC','Menor preço unitário'],price_desc:['CAST(i.price AS REAL)','DESC','Maior preço unitário'],
 start_desc:['a.start','DESC','Início de vigência mais recente'],start_asc:['a.start','ASC','Início de vigência mais antigo'],
 description:[sqlNormal('i.description'),'ASC','Descrição de A a Z']
};
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo'}).format(new Date());
const encode=(data:unknown)=>btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(data)))).replaceAll('+','-').replaceAll('/','_').replaceAll('=','');
function decode(value:unknown){
 if(typeof value!=='string'||value.length>5000||!/^[-\w]+$/.test(value))throw Error('Página inválida. Reinicie a pesquisa.');
 try{return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(value.replaceAll('-','+').replaceAll('_','/')),x=>x.charCodeAt(0))));}
 catch{throw Error('Página inválida. Reinicie a pesquisa.');}
}

export async function metadata(db:Database){
 const result=await db.prepare('SELECT key,value FROM metadata').all<{key:string,value:string}>();
 return Object.fromEntries(result.results.map(row=>[row.key,JSON.parse(row.value)]));
}

export async function search(db:Database,body:any){
 const meta=await metadata(db);
 if(meta.ready!==true)throw Error('A carga inicial ainda está em preparação.');
 const f=filtersOf(body.filters),date=today(),order=String(body.order||'expiry'),sort=orders[order];
 if(!sort)throw Error('Ordenação inválida.');
 const pageSize=Number(body.pageSize??50);
 if(![10,25,50,100].includes(pageSize))throw Error('Quantidade por página inválida.');
 const revision=String(meta.revision||meta.manifest?.sha256||''),signature=JSON.stringify({f,date,order,pageSize,revision});
 if(body.dataset&&body.dataset!==revision)throw Error('A base mudou. Reinicie a pesquisa.');
 const cursor=body.cursor==null?null:decode(body.cursor);
 if(cursor&&(cursor.signature!==signature||!Number.isSafeInteger(cursor.id)||cursor.id<1||!Number.isSafeInteger(cursor.total)||cursor.total<0))throw Error('A base ou os filtros mudaram. Reinicie a pesquisa.');
 const where=['a.uasg<>?','a.start<=?','a.end>=?'],args:unknown[]=['160494',date,date];
 if(f.uf){const codes=stateCodes(f.uf);where.push('a.uasg '+(f.uf==='unknown'?'NOT IN':'IN')+' (SELECT value FROM json_each(?))');args.push(JSON.stringify(codes));}
 if(f.uasg){where.push('a.uasg=?');args.push(f.uasg);}
 if(f.code){where.push('i.code=?');args.push(Number(f.code));}
 if(f.kind){where.push('i.kind=?');args.push(f.kind);}
 let candidates='';const searchArgs:unknown[]=[];
 if(f.text){
  const tokens=normal(f.text).match(/[\p{L}\p{N}]+/gu)||[];
  if(!tokens.length)throw Error('Informe palavras para pesquisar.');
  const match=tokens.map(t=>'"'+t+'"*').join(' AND ');
  candidates='candidates AS MATERIALIZED (SELECT rowid id FROM item_fts WHERE item_fts MATCH ? UNION SELECT ix.id FROM items ix WHERE ix.ata_id IN(SELECT rowid FROM ata_fts WHERE ata_fts MATCH ?))';
  searchArgs.push(match,match);
 }
 if(f.supplier){
  const document=f.supplier.replace(/[^a-zA-Z0-9]/g,'');
  if(/^\d{11}$/.test(document)||/^[a-zA-Z0-9]{14}$/.test(document)&&/\d/.test(document)){where.push('UPPER(s.document)=?');args.push(document.toUpperCase());}
  else{where.push('instr('+sqlNormal('s.name')+',?)>0');args.push(normal(f.supplier));}
 }
 if(f.unitName){where.push('instr('+sqlNormal('a.unit_name')+',?)>0');args.push(normal(f.unitName));}
 if(f.ataYear||f.ata){
  const [number,year]=(f.ata||'').split('/');
  const yearFilter=year||f.ataYear;
  const matches=(field:string)=>[
   ...(number?[`CAST(${field} AS INTEGER)=?`]:[]),
   ...(yearFilter?[`substr(${field},-4)=?`]:[]),
   ...(year&&f.ataYear&&year!==f.ataYear?['0']:[]),
  ].join(' AND ');
  const params=[...(number?[Number(number)]:[]),...(yearFilter?[yearFilter]:[])];
  const documentAta="json_extract(review.payload,'$.documentAta')";
  where.push(`((${matches('a.ata')}) OR EXISTS(SELECT 1 FROM snapshots review
   WHERE review.id='reviewed-recovery:'||a.pncp AND ${matches(documentAta)}))`);
  args.push(...params,...params);
 }
 if(f.purchase){where.push('CAST(a.purchase AS INTEGER)=?');args.push(Number(f.purchase));}
 if(f.year){where.push('a.year=?');args.push(f.year);}
 if(f.item){where.push('i.item=?');args.push(Number(f.item));}
 for(const [key,column,op]of [['startFrom','a.start','>='],['startTo','a.start','<='],['endFrom','a.end','>='],['endTo','a.end','<=']] as const){if(f[key]){where.push(column+op+'?');args.push(f[key]);}}
 if(f.minPrice!==undefined){where.push('CAST(i.price AS REAL)>=?');args.push(Number(f.minPrice));}
 if(f.maxPrice!==undefined){where.push('CAST(i.price AS REAL)<=?');args.push(Number(f.maxPrice));}
 const from=(candidates?' FROM candidates c JOIN items i ON i.id=c.id':' FROM items i')+' JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id WHERE ';
 const prefix=candidates?'WITH '+candidates+' ':'';
 const total=cursor?.total??Number((await db.prepare(prefix+'SELECT COUNT(*) n'+from+where.join(' AND ')).bind(...searchArgs,...args).first())?.n||0);
 if(cursor){where.push(`(${sort[0]}${sort[1]==='ASC'?'>':'<'}? OR (${sort[0]}=? AND i.id>?))`);args.push(cursor.value,cursor.value,cursor.id);}
 const result=await db.prepare(prefix+`SELECT i.*,a.pncp,a.uasg,a.unit_name,a.ata,a.purchase,a.year,a.objeto,a.start,a.end,s.document,s.name,${sort[0]} sort_value`+from+where.join(' AND ')+` ORDER BY ${sort[0]} ${sort[1]},i.id ASC LIMIT ?`).bind(...searchArgs,...args,pageSize+1).all();
 const selected=result.results.slice(0,pageSize),last=selected.at(-1);
 const inferred = new Set<string>();
 const documentNumbers = new Map<string,string>();
 if(selected.length){
  const ids=[...new Set(selected.map(r=>r.pncp))];
  const keys=ids.flatMap(id=>['ata-adhesion-inferred:'+id,'reviewed-recovery:'+id]);
  const snapshots=await db.prepare(`SELECT id,
   CASE WHEN id LIKE 'reviewed-recovery:%' THEN json_extract(payload,'$.documentAta') ELSE payload END value
   FROM snapshots WHERE id IN (SELECT value FROM json_each(?))`).bind(JSON.stringify(keys)).all();
  for(const {id,value} of snapshots.results){
   if(id.startsWith('reviewed-recovery:')){
    if(typeof value==='string') documentNumbers.set(id.slice('reviewed-recovery:'.length),value);
   }else{
    const pncp=id.slice('ata-adhesion-inferred:'.length);
    for(const [item,document] of JSON.parse(value).items) inferred.add(JSON.stringify([pncp,item,document]));
   }
  }
 }
 const rows=selected.map(r=>({ufGerenciadora:stateOf({codigoUnidadeGerenciadora:r.uasg}),esferaId:'F',numeroControlePncpAta:r.pncp,numeroControlePncpCompra:r.pncp.replace(/-\d+$/,''),codigoUnidadeGerenciadora:r.uasg,nomeUnidadeGerenciadora:r.unit_name,numeroAtaRegistroPreco:r.ata,numeroAtaDocumento:documentNumbers.get(r.pncp)||null,numeroCompra:r.purchase,anoCompra:r.year,objeto:r.objeto,numeroItem:r.item,niFornecedor:r.document,nomeRazaoSocialFornecedor:r.name,codigoItem:r.code,tipoItem:r.kind,descricaoItem:r.description,valorUnitario:Number(r.price),dataVigenciaInicial:r.start,dataVigenciaFinal:r.end,aceitaAdesao:true,adesaoInferida:inferred.has(JSON.stringify([r.pncp,r.item,r.document])),adesaoConsultadaEm:meta.sourceAt||meta.manifest?.sourceAt}));
 return {mode:'indexed',status:'complete',rows,filters:f,order,orderLabel:sort[2],pageSize,totalCount:total,checked:rows.length,pages:1,checkedAt:meta.checkedAt||null,sourceAt:meta.sourceAt||meta.manifest?.sourceAt,syncThrough:meta.syncThrough||null,initialLoadPending:meta.initialLoadComplete===false,loadedCount:Number(meta.count||0),expectedCount:Number(meta.expectedCount||meta.count||0),updatePending:meta.complete!==true,scope:'federal',dataset:revision,nextCursor:result.results.length>pageSize&&last?encode({signature,id:last.id,total,value:last.sort_value}):null,note:'Base federal salva. Confira a cobertura e a atualização. O saldo de adesão pode ser consultado separadamente por item.'};
}
