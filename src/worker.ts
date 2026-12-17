import {metadata,search,type Database} from './search';
import {MANAGERS} from '../lib/participations';
import {adhesionBalance, awardedQuantity, registeredQuantity, type BalanceItem, type Source} from './adhesion-balance';
import {participationRows} from './participants';

type Env={DB:Database,ASSETS:{fetch(request:Request):Promise<Response>}};
const json=(body:unknown,status=200)=>Response.json(body,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo'}).format(new Date());
async function snapshot(env:Env,id:string){
 const row=await env.DB.prepare('SELECT payload,checked_at FROM snapshots WHERE id=?').bind(id).first();
 return row?{...JSON.parse(row.payload),checkedAt:row.checked_at}:null;
}
async function input(request:Request){
 const reader=request.body?.getReader();if(!reader)return {};
 let bytes=0;const chunks:Uint8Array[]=[];
 while(true){const {done,value}=await reader.read();if(done)break;bytes+=value.length;if(bytes>16384){await reader.cancel();throw Error('Solicitação muito grande.');}chunks.push(value);}
 const all=new Uint8Array(bytes);let offset=0;for(const chunk of chunks){all.set(chunk,offset);offset+=chunk.length;}
 try{return JSON.parse(new TextDecoder().decode(all));}catch{throw Error('Solicitação inválida.');}
}
const active=(r:any)=>r.dataVigenciaInicial?.slice(0,10)<=today()&&r.dataVigenciaFinal?.slice(0,10)>=today()&&!r.ataExcluido&&!r.itemExcluido&&!r.dataHoraExclusao;

async function official(url:string){
 const response=await fetch(url,{signal:AbortSignal.timeout(20000),redirect:'manual'});
 if(!response.ok)throw Error('A fonte oficial está indisponível. Tente novamente mais tarde.');
 return response.json() as Promise<any>;
}

export default {
 async fetch(request:Request,env:Env){
  const url=new URL(request.url),path=url.pathname;
  if(!path.startsWith('/api/'))return env.ASSETS.fetch(request);
  try{
   if(path==='/api/health'&&request.method==='GET'){
    await env.DB.prepare('SELECT 1').first();return json({status:'ok',database:true});
   }
   if(path==='/api/adesoes'&&request.method==='POST'){
    const body=await input(request);return json(await search(env.DB,body));
   }
   if(path==='/api/saldo-adesao'&&request.method==='POST'){
    const body=await input(request);
    const {pncp,item,document}=body??{};
    if(typeof pncp!=='string'||!/^\d{14}-1-\d{1,10}\/\d{4}-\d{1,10}$/.test(pncp)||
       !Number.isSafeInteger(item)||item<1||typeof document!=='string'||!/^\d{11}(?:\d{3})?$/.test(document))
     return json({error:'Identificação do item inválida.'},400);
    const stored=await env.DB.prepare(`SELECT a.pncp,a.ata,a.uasg,i.item,s.document FROM items i
      JOIN atas a ON a.id=i.ata_id JOIN suppliers s ON s.id=i.supplier_id
      WHERE a.pncp=? AND i.item=? AND s.document=? AND a.start<=? AND a.end>=? AND a.uasg<>'160494'
      LIMIT 2`).bind(pncp,item,document,today(),today()).all<BalanceItem>();
    if(stored.results.length!==1)return json({status:'unconfirmed',checkedAt:new Date().toISOString()});
    const selected=stored.results[0];
    const evidence=await snapshot(env,'new-ata-item-evidence:'+pncp);
    const registered=registeredQuantity(selected,evidence);
    const signal=AbortSignal.timeout(12000);
    const fetchSource:Source=async(endpoint,params)=>{
     const response=await fetch('https://dadosabertos.compras.gov.br/modulo-arp/'+endpoint+'?'+
      new URLSearchParams(params),{signal,redirect:'manual'});
     if(!response.ok)throw Error('Fonte indisponível.');
     return response.json();
    };
    const [balance,referenceQuantity]=await Promise.all([
     adhesionBalance(selected,fetchSource).catch(()=>({status:'unavailable',checkedAt:new Date().toISOString()})),
     registered??awardedQuantity(selected,fetchSource).catch(()=>null)
    ]);
    return json({...balance,unit:registered?.unit??null,referenceQuantity});
   }
   if(path==='/api/atas'&&request.method==='GET'){
    const detail=url.searchParams.get('detail');
    if(detail){
     if(!/^\d{14}-1-\d+\/\d{4}-\d+$/.test(detail))return json({error:'Ata inválida.'},400);
     const d=await snapshot(env,'own-detail:'+detail);
     if(!d)return json({error:'Os itens desta ata ainda não foram carregados pela rotina.'},503);
     return json(d);
    }
    const d=await snapshot(env,'own');
    return json({...d,rows:(d?.rows||[]).filter(active),ready:!!d?.ready,stale:!d?.complete,scan:d?.scan||null,note:d?.note||'Aguardando a transferência e conferência das atas gerenciadas.'});
   }
   if(path==='/api/participacoes'&&request.method==='GET'){
    const d=await snapshot(env,'participants');
    const rows=d?.storage==='participation-snapshots-v1'?await participationRows(env.DB,today()):(d?.rows||[]).filter((r:any)=>active(r)&&String(r.participation?.codigoUnidade)==='160494'&&String(r.participation?.tipoUnidade).toUpperCase()==='PARTICIPANTE'&&!r.participation?.dataHoraExclusao);
    return json({...d,rows,checkedAt:rows.map((r:any)=>r.confirmedAt).filter(Boolean).sort().at(-1)||d?.checkedAt||null,scans:d?.scans||[],managers:MANAGERS,note:d?.note||'Aguardando a transferência e conferência das participações. Ausência de resultados não comprova ausência de registros.'});
   }
   if(path==='/api/atualizacao'&&request.method==='GET'){
    const [meta,own,participants]=await Promise.all([metadata(env.DB),snapshot(env,'own'),snapshot(env,'participants')]);
    if(participants?.storage==='participation-snapshots-v1')participants.count=(await participationRows(env.DB,today())).length;
    const modules=[['own',own],['participants',participants],['federal',meta]] as const;
    return json({checkedAt:new Date().toISOString(),targetHours:24,loadPlan:meta.loadPlan||'free',initialLoadPending:meta.initialLoadComplete===false,scheduleNote:meta.initialLoadComplete===false&&meta.loadPlan==='paid'?'Carga acelerada do catálogo em andamento no plano pago, com progresso salvo a cada lote. A atualização posterior das fontes ainda está pendente.':meta.initialLoadComplete===false?'Carga inicial automática diariamente, a partir das 21h20 de Brasília, conforme a cota gratuita. A atualização posterior das fontes ainda está pendente.':'Atualizações executadas fora do site. A frequência e a cobertura dependem da conclusão da migração e da cota disponível.',modules:modules.map(([kind,d])=>{
     const completed=d?.complete===true&&d?.lastCompletedAt;
     const fresh=completed&&Date.now()-Date.parse(completed)<86400000;
     return {kind,state:fresh?'current':'partial',label:fresh?'Atualizado':d?'Atualização parcial':'Em preparação',recordCount:Number(d?.count??d?.rows?.length??0),pending:Number(d?.pending||0),initialLoadPending:d?.initialLoadComplete===false,lastAttemptAt:d?.lastAttemptAt||null,lastCompletedAt:completed||null,lastConfirmedAt:d?.lastConfirmedAt||null,changesThrough:d?.syncThrough||null,message:d?.message||(!d?'Carga ainda não concluída.':!completed?'A carga disponível ainda não comprova atualização completa.':!fresh?'A última atualização completa tem mais de 24 horas.':null)};
    })});
   }
   if(path==='/api/verificar-ata'&&request.method==='POST'){
    const body=await input(request),match=String(body.id||'').match(/^(\d{14})-1-(\d+)\/(\d{4})-(\d+)$/);
    if(!match)return json({error:'Ata inválida.'},400);
    const [,cnpj,seq,year,ata]=match;
    const r=await official(`https://pncp.gov.br/api/pncp/v1/orgaos/${cnpj}/compras/${year}/${Number(seq)}/atas/${Number(ata)}`);
    if(typeof r.possibilidadeAdesao!=='boolean'||!r.dataVigenciaInicio||!r.dataVigenciaFim)throw Error('A fonte não informou vigência e permissão completas.');
    const cancelled=r.cancelado===true||!!r.dataCancelamento;
    return json({possibilidadeAdesao:r.possibilidadeAdesao,cancelado:cancelled,eligible:r.possibilidadeAdesao&&!cancelled&&r.dataVigenciaInicio.slice(0,10)<=today()&&r.dataVigenciaFim.slice(0,10)>=today(),checkedAt:new Date().toISOString(),note:'Conferência pontual de vigência e permissão na fonte. Não verifica saldo disponível nem substitui a análise da adesão.'});
   }
   // All data writes use the authenticated Cloudflare API from Python.
   // Visitor identity headers never authorize a write endpoint.
   return json({error:'Operação indisponível. A coleta é executada pelas rotinas programadas.'},405);
  }catch(error:any){
   const dbError=/D1_|SQLITE|no such table|exceeded|database/i.test(error?.message||'');
   if(dbError)console.error('Database request failed:',error.message);
   return json({error:dbError?'A base está em preparação ou atingiu o limite de consultas. Tente novamente mais tarde.':error.message||'Não foi possível concluir a consulta.'},dbError?503:400);
  }
 }
};
