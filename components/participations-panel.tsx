import StateFilter from './state-filter';
'use client';
import {useEffect,useState} from 'react';
import {RefreshCw} from 'lucide-react';
import {groupAtas} from '../lib/group-atas';
import PurchaseItems from './purchase-items';
import PurchaseRefinements from './purchase-refinements';
import {MANAGERS} from '../lib/participations';
import {matches,date,purchaseSort,EMPTY_REFINEMENTS,refinedMatch} from '../lib/purchase-display';
export default function ParticipationsPanel(){
 const [refinements,setRefinements]=useState(EMPTY_REFINEMENTS);
 const [data,setData]=useState<any>(null),[error,setError]=useState(''),[running,setRunning]=useState(false),[filter,setFilter]=useState(''),[manager,setManager]=useState(''),[order,setOrder]=useState('recent'),[page,setPage]=useState(1);
 async function read(){const r=await fetch('/api/participacoes');const d:any=await r.json();if(!r.ok)throw Error(d.error||'Não foi possível ler as participações.');setData(d);return d;}
 useEffect(()=>{read().catch(e=>setError(e.message));},[]);

 const source=data?.rows||[],managers=[...new Map(source.map((r:any)=>[String(r.codigoUnidadeGerenciadora),r.nomeUnidadeGerenciadora||'UASG '+r.codigoUnidadeGerenciadora])).entries()].sort((a:any,b:any)=>a[0].localeCompare(b[0]));
 const groups=purchaseSort(groupAtas(source.filter((r:any)=>(!manager||String(r.codigoUnidadeGerenciadora)===manager)&&matches(r,filter)&&refinedMatch(r,refinements))),order),shown=groups.slice(0,page*12);
 const known=data?.scans?.find((s:any)=>s.managers.length>1),active=known;
 return <section className="unit-panel" aria-label="Atas participantes"><div className="notice"><div><strong>Participações do 2º B Sup · UASG 160494</strong><p>Somente itens cuja participação foi confirmada para o batalhão. Abra o pregão para pesquisar e ordenar os itens confirmados. A ata aparece nos detalhes do item.</p></div></div>
 <div className="unit-filter"><StateFilter value={refinements.uf} onChange={uf=>{setRefinements({...refinements,uf});setPage(1);}}/><label>Buscar nos itens confirmados<input value={filter} onChange={e=>{setFilter(e.target.value);setPage(1);}} placeholder="Descrição, fornecedor, CATMAT/CATSER, ata ou pregão"/></label><label>Gerenciadora<select value={manager} onChange={e=>{setManager(e.target.value);setPage(1);}}><option value="">Todas com itens encontrados</option>{managers.map(([id,name]:any)=><option key={id} value={id}>{id} · {name}</option>)}</select></label><label>Ordenar por<select value={order} onChange={e=>{setOrder(e.target.value);setPage(1);}}><option value="recent">Pregões mais recentes</option><option value="expiry">Próximos vencimentos</option><option value="expiry_desc">Vencimentos mais distantes</option><option value="oldest">Pregões mais antigos</option><option value="object">Objeto de A a Z</option></select></label></div>
 <PurchaseRefinements value={refinements} items onChange={value=>{setRefinements(value);setPage(1);}} onClear={()=>{setRefinements(EMPTY_REFINEMENTS);setFilter('');setManager('');setOrder('recent');setPage(1);}}/>
 <div className="unit-summary"><span><strong>{groups.length}</strong> pregões / compras</span><span><strong>{groups.reduce((n,g)=>n+g.ataCount,0)}</strong> atas</span><span><strong>{groups.reduce((n,g)=>n+g.itemCount,0)}</strong> itens no filtro</span></div>
 <div className="scan-tools"><button className="reload-list" disabled={running} onClick={()=>read().catch(e=>setError(e.message))}><RefreshCw size={16}/> Recarregar lista salva</button></div>
 {data&&<p className="source">Última confirmação salva: {date(data.checkedAt,true)}. A data individual de cada item aparece nos detalhes.</p>}
 {active?.pendingItems>0&&<p className="source" role="status">Levantamento parcial: {active.pendingItems} {active.pendingItems===1?'item aguarda':'itens aguardam'} nova tentativa na fonte. As participações já confirmadas continuam disponíveis.</p>}
 {error&&<div className="error" role="alert">{error} Os resultados salvos foram preservados.</div>}
 {!data&&!error&&<p className="empty" role="status">Carregando as participações salvas…</p>}
 {data&&!groups.length&&<div className="empty">{source.length?'Nenhum item confirmado corresponde aos filtros.':'Ainda não há itens com participação confirmada salvos. O levantamento parcial não comprova ausência de participações.'}</div>}
 <div className="results purchase-results">{shown.map(g=>{return <article key={g.groupKey}><div className="card-top"><span className="badge">PARTICIPANTE · 160494</span><span>{g.ataCount} {g.ataCount===1?'ata':'atas'} · {g.itemCount} {g.itemCount===1?'item':'itens'}</span></div><h3>Pregão / compra {g.numeroCompra||'Não informado'}/{g.anoCompra||'—'}</h3>{g.objeto&&<p className="purchase-object">{g.objeto}</p>}<p>{g.nomeUnidadeGerenciadora||'Gerenciadora'} · UASG {g.codigoUnidadeGerenciadora}</p><div className="facts"><span>Próximo vencimento<strong>{date(g.earliestEnd)}</strong></span><span>Itens no filtro<strong>{g.itemCount}</strong></span></div><PurchaseItems group={g} participant/></article>;})}</div>
 {shown.length<groups.length&&<button className="solid load-groups" onClick={()=>setPage(p=>p+1)}>Carregar mais pregões</button>}
 <details className="scan-management"><summary>Andamento do levantamento</summary><p>A coleta é automática, programada diariamente às 3h de Brasília. O horário de início pode variar. Recarregar a lista apenas consulta os resultados salvos.</p>
 {active&&<div className="scan-progress" role="status"><strong>{active.status==='complete'?'Levantamento concluído no recorte':'Levantamento parcial'}</strong><p>{active.status==='complete'||active.phase==='deferred'?`${active.managers.length} gerenciadoras percorridas`:`Gerenciadora ${Math.min(active.manager+1,active.managers.length)} de ${active.managers.length} · UASG ${active.managers[active.manager]||''}`} · {active.checked} itens conferidos · {active.pendingItems||0} pendentes</p><small>Último avanço: {date(active.lastAdvancedAt,true)} · Conclusão: {date(active.completedAt,true)}</small></div>}
 {active?.retry&&<p className="source">{active.retry.message} Nova tentativa: {date(active.retry.retryAt,true)}.</p>}
 <details className="manager-list"><summary>Gerenciadoras acompanhadas ({MANAGERS.length})</summary>{MANAGERS.map(([id,name])=><p key={id}>{id} — {name}</p>)}</details>
 <p className="source">Cada execução é limitada e preserva o progresso. Respostas incompletas não removem confirmações anteriores. Uma participação é retirada quando a consulta completa do item deixa de confirmar o 2º B Sup para aquele fornecedor.</p></details>
 {data&&<p className="source">{data.note}</p>}
 </section>;
}
