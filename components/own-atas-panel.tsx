import StateFilter from './state-filter';
'use client';
import {useEffect,useState} from 'react';
import {RefreshCw,Search} from 'lucide-react';
import {groupAtas} from '../lib/group-atas';
import PurchaseItems from './purchase-items';
import PurchaseRefinements from './purchase-refinements';
import {matches,date,purchaseSort,EMPTY_REFINEMENTS,refinedMatch} from '../lib/purchase-display';
export default function OwnAtasPanel(){
 const [refinements,setRefinements]=useState(EMPTY_REFINEMENTS);
 const [data,setData]=useState<any>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false),[text,setText]=useState(''),[order,setOrder]=useState('recent'),[page,setPage]=useState(1);
 async function read(){setLoading(true);setError('');try{const r=await fetch('/api/atas');const d:any=await r.json();if(!r.ok)throw Error(d.error);setData(d);}catch(e:any){setError(e.message);}finally{setLoading(false);}}
 useEffect(()=>{read();},[]);
 const all=data?.rows||[],groups=purchaseSort(groupAtas(all.filter((r:any)=>matches(r,text)&&refinedMatch(r,refinements))),order),shown=groups.slice(0,page*12),ataCount=groups.reduce((n,g)=>n+g.ataCount,0);
 return <section className="unit-panel" aria-label="Nossas atas"><div className="notice"><div><strong>Atas gerenciadas pelo 2º B Sup · UASG 160494</strong><p>Uma compra por cartão. Abra o pregão para pesquisar e ordenar todos os itens. A ata aparece nos detalhes do item.</p></div></div>
 <div className="unit-filter"><StateFilter value={refinements.uf} onChange={uf=>{setRefinements({...refinements,uf});setPage(1);}}/><label><span>Buscar nas nossas atas</span><div className="input-icon"><Search size={18}/><input value={text} onChange={e=>{setText(e.target.value);setPage(1);}} placeholder="Objeto, ata, número ou ano do pregão"/></div></label><label>Ordenar por<select value={order} onChange={e=>{setOrder(e.target.value);setPage(1);}}><option value="recent">Pregões mais recentes</option><option value="expiry">Próximos vencimentos</option><option value="expiry_desc">Vencimentos mais distantes</option><option value="oldest">Pregões mais antigos</option><option value="object">Objeto de A a Z</option></select></label><button className="reload-list" onClick={read} disabled={loading}><RefreshCw size={16} className={loading?'spin':''}/> Recarregar lista</button></div>
 <PurchaseRefinements value={refinements} onChange={value=>{setRefinements(value);setPage(1);}} onClear={()=>{setRefinements(EMPTY_REFINEMENTS);setText('');setOrder('recent');setPage(1);}}/>
 <div className="unit-summary"><span><strong>{groups.length}</strong> pregões / compras</span><span><strong>{ataCount}</strong> atas no filtro</span><span>UASG <strong>160494</strong></span></div>
 {loading&&!data&&<p className="empty" role="status">Carregando a lista salva…</p>}{error&&<p className="error" role="alert">{error} Os últimos resultados exibidos foram preservados.</p>}
 {data&&<p className="source">Conferência da lista: {date(data.checkedAt,true)}. Os filtros pesquisam os dados salvos, sem consultar novamente a API.</p>}
 {data?.stale&&<p className="notice">A lista aguarda nova conferência. As atas vencidas deixam de aparecer automaticamente; confira a data da fonte antes de utilizar os dados.</p>}
 {data?.scan?.error&&<p className="source">A atualização será retomada do progresso salvo: {data.scan.error}</p>}
 {data&&!groups.length&&<div className="empty">{!data.ready?'A rotina do portal ainda está preparando a lista.':all.length?'Nenhum pregão corresponde ao filtro informado.':'Nenhuma ata vigente foi encontrada no último levantamento completo do recorte informado.'}</div>}
 <div className="results purchase-results">{shown.map(g=><article key={g.groupKey}><div className="card-top"><span className="badge">GERENCIADOR · 160494</span><span>{g.ataCount} {g.ataCount===1?'ata':'atas'}</span></div><h3>Pregão / compra {g.numeroCompra||'Não informado'}/{g.anoCompra||'—'}</h3><p className="purchase-object">{g.objeto||'Objeto não informado pela fonte.'}</p><div className="facts"><span>Próximo vencimento<strong>{date(g.earliestEnd)}</strong></span><span>Atas neste filtro<strong>{g.ataCount}</strong></span></div><PurchaseItems group={g}/></article>)}</div>
 {shown.length<groups.length&&<button className="solid load-groups" onClick={()=>setPage(p=>p+1)}>Carregar mais pregões</button>}{data&&<p className="source">{data.note}</p>}
 </section>;
}
