'use client';
import {useEffect,useMemo,useState} from 'react';
import {date,matches,money,normal,pncpAta,quantity,itemKind} from '../lib/purchase-display';
function ItemList({group,participant}:{group:any;participant:boolean}){
 const [rows,setRows]=useState<any[]>([]),[busy,setBusy]=useState(!participant),[failures,setFailures]=useState<string[]>([]),[loaded,setLoaded]=useState(0),[attempt,setAttempt]=useState(0);
 const [text,setText]=useState(''),[code,setCode]=useState(''),[kind,setKind]=useState(''),[order,setOrder]=useState('alpha'),[limit,setLimit]=useState(24);
 useEffect(()=>{
  if(participant){setRows(group.atas);return;}
  const controller=new AbortController();let cancelled=false;let index=0;
  const atas=[...new Map(group.atas.map((a:any)=>[a.numeroControlePncpAta,a])).values()] as any[];
  setRows([]);setFailures([]);setLoaded(0);setBusy(true);
  async function worker(){while(index<atas.length&&!cancelled){const ata=atas[index++];try{
   const response=await fetch('/api/atas?detail='+encodeURIComponent(ata.numeroControlePncpAta),{signal:controller.signal});const data=await response.json();if(!response.ok)throw Error(data.error);
   if(!cancelled)setRows(old=>[...old,...data.rows.map((it:any)=>({...ata,...it,detailCheckedAt:data.checkedAt,detailStale:data.stale}))]);
  }catch(e:any){if(!cancelled&&e.name!=='AbortError')setFailures(old=>[...old,ata.numeroAtaRegistroPreco]);}finally{if(!cancelled)setLoaded(n=>n+1);}}}
  Promise.all([worker(),worker()]).then(()=>{if(!cancelled)setBusy(false);});
  return()=>{cancelled=true;controller.abort();};
 },[group,participant,attempt]);
 const filtered=useMemo(()=>rows.filter(r=>matches(r,text)&&(!code||String(Number(r.codigoItem))===String(Number(code)))&&(!kind||itemKind(r)===kind)).sort((a,b)=>{
  const price=(r:any)=>r.valorUnitario==null||r.valorUnitario===''?null:Number(r.valorUnitario);
  let result=0;
  if(order==='price'||order==='price_desc'){const x=price(a),y=price(b);result=x==null?y==null?0:1:y==null?-1:(x-y)*(order==='price'?1:-1);}
  else if(order==='number')result=Number(a.numeroItem)-Number(b.numeroItem);
  else result=normal(a.descricaoItem).localeCompare(normal(b.descricaoItem),'pt-BR');
  return result||String(a.numeroControlePncpAta).localeCompare(String(b.numeroControlePncpAta))||Number(a.numeroItem)-Number(b.numeroItem)||String(a.niFornecedor).localeCompare(String(b.niFornecedor));
 }),[rows,text,code,kind,order]);
 return <div className="purchase-item-list"><div className="item-controls"><label>Buscar material neste pregão<input value={text} onChange={e=>{setText(e.target.value);setLimit(24);}} placeholder="Descrição ou fornecedor"/></label><label>CATMAT / CATSER<input value={code} inputMode="numeric" onChange={e=>{setCode(e.target.value);setLimit(24);}} placeholder="Código do material"/></label><label>Tipo<select value={kind} onChange={e=>{setKind(e.target.value);setLimit(24);}}><option value="">Materiais e serviços</option><option value="Material">Material</option><option value="Servico">Serviço</option></select></label><label>Ordenar itens<select value={order} onChange={e=>{setOrder(e.target.value);setLimit(24);}}><option value="alpha">Descrição de A a Z</option><option value="price">Menor preço unitário</option><option value="price_desc">Maior preço unitário</option><option value="number">Número do item</option></select></label></div>
 <p className="source" role="status">{filtered.length} registros de itens e fornecedores{busy?` · Carregando atas: ${loaded} de ${group.ataCount}…`:''}</p>
 {failures.length>0&&<div className="notice"><div>Não foi possível carregar {failures.length} atas: {failures.join(', ')}. A lista está parcial. <button className="reload-list" disabled={busy} onClick={()=>setAttempt(n=>n+1)}>Tentar novamente</button></div></div>}
 {!busy&&!filtered.length&&<p className="empty">Nenhum item corresponde aos filtros deste pregão.</p>}
 <div className="pregao-items">{filtered.slice(0,limit).map(it=>{const link=pncpAta(it);return <details className="pregao-item" key={[it.numeroControlePncpAta,it.numeroItem,it.niFornecedor].join(':')}><summary><span className="item-id">Item {Number(it.numeroItem)} · {itemKind(it)==='Servico'?'CATSER':'CATMAT'} {it.codigoItem||'—'}</span><span className="item-description">{it.descricaoItem||'Descrição não informada'}</span><strong className="item-price">{money(it.valorUnitario)}</strong><span className="item-open">Ver detalhes</span></summary><div className="item-information"><p><strong>Ata {it.numeroAtaRegistroPreco}</strong> · Vigência: {date(it.dataVigenciaInicial)} a {date(it.dataVigenciaFinal)}</p><p>{it.nomeRazaoSocialFornecedor||'Fornecedor não informado'}{it.niFornecedor&&' · '+it.niFornecedor}</p>{participant?<><div className="participation-quantities"><span>Quantidade registrada para o 2º B Sup<strong>{quantity(it.participation?.quantidadeRegistrada)}</strong></span><span>Saldo para remanejamento/empenho informado<strong>{quantity(it.participation?.saldoRemanejamentoEmpenho)}</strong></span></div><p className="source">Participação confirmada em {date(it.confirmedAt,true)}.</p></>:<p>Quantidade homologada: {quantity(it.quantidadeHomologadaItem)}</p>}{it.detailStale&&<p className="source">Últimos dados salvos; aguardando nova conferência.</p>}{link&&<a className="official" href={link} target="_blank" rel="noreferrer">Consultar ata no PNCP ↗</a>}</div></details>;})}</div>
 {filtered.length>limit&&<button className="reload-list" onClick={()=>setLimit(n=>n+24)}>Mostrar mais 24 itens</button>}</div>;
}
export default function PurchaseItems({group,participant=false}:{group:any;participant?:boolean}){const [open,setOpen]=useState(false);return <details className="purchase-details" onToggle={e=>setOpen(e.currentTarget.open)}><summary>Ver itens do pregão</summary>{open&&<ItemList group={group} participant={participant}/>}</details>}
