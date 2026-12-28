import StateFilter from './state-filter';
'use client';
import {useEffect,useRef,useState} from 'react';
import {Search,ExternalLink} from 'lucide-react';
import {catalogueCodeLabel} from '../lib/purchase-display';
import VerifyAta from './verify-ata';
import AdhesionBalance from './adhesion-balance';
import SupplierContact from './supplier-contact';
const date=(v:string)=>v?new Date(v.length===10?v+'T12:00:00':v).toLocaleString('pt-BR',v.length===10?{dateStyle:'short'}:{dateStyle:'short',timeStyle:'short'}):'Não informada';
const money=(v:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',minimumFractionDigits:2,maximumFractionDigits:4}).format(v||0);
const official=(r:any)=>{const m=String(r.numeroControlePncpAta||'').match(/^(\d{14})-1-(\d+)\/(\d{4})-(\d+)$/);return m?'https://pncp.gov.br/app/atas/'+m[1]+'/'+m[3]+'/'+Number(m[2])+'/'+Number(m[4]):null;};
export default function AdhesionPanel(){
 const [uasg,setUasg]=useState(''),[code,setCode]=useState(''),[text,setText]=useState(''),[kind,setKind]=useState('');
 const emptyAdvanced={uf:'',supplier:'',unitName:'',ataYear:'',ata:'',purchase:'',year:'',item:'',startFrom:'',startTo:'',endFrom:'',endTo:'',minPrice:'',maxPrice:''};
 const [advanced,setAdvanced]=useState(emptyAdvanced),[order,setOrder]=useState('expiry'),[pageSize,setPageSize]=useState(50);
 const [data,setData]=useState<any>(null),[error,setError]=useState(''),[running,setRunning]=useState(false);
 const busy=useRef(false),stop=useRef(false),generation=useRef(0);
 useEffect(()=>()=>{stop.current=true;generation.current++;},[]);
 async function post(body:any):Promise<any>{const r=await fetch('/api/adesoes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d:any=await r.json().catch(()=>({error:'A conexão foi interrompida. Tente continuar a consulta.'}));if(!r.ok)throw Error(d.error||'Não foi possível consultar.');return d;}
 async function search(continuing=false,override?:{order?:string;pageSize?:number}){
  if(busy.current)return;
  if(!continuing&&!override&&!uasg.trim()&&!code.trim()&&!text.trim()&&!kind&&!Object.values(advanced).some(Boolean)){setError('Preencha pelo menos um filtro de pesquisa.');return;}
  busy.current=true;stop.current=false;const current=++generation.current;setRunning(true);setError('');
  try{
   const start=Date.now(),filters=override?data.filters:{uasg,code,text,kind,...advanced},selectedOrder=override?.order||order,selectedSize=override?.pageSize||pageSize;
   let d=continuing&&data?.mode==='indexed'?await post({filters:data.filters,cursor:data.nextCursor,dataset:data.dataset,order:data.order,pageSize:data.pageSize}):continuing?data:await post({filters,order:selectedOrder,pageSize:selectedSize});
   if(continuing&&data?.mode==='indexed')d.rows=[...data.rows,...d.rows];
   if(current!==generation.current)return;setData(d);
   for(let n=0;n<8&&!stop.current&&Date.now()-start<70000&&d.status!=='complete';n++){
    if(Date.parse(d.retryAt||'')>Date.now())break;
    d=await post({searchId:d.searchId});if(current!==generation.current)return;setData(d);if(d.error)break;
   }
  }catch(e:any){if(current===generation.current)setError(e.message);}
  finally{busy.current=false;if(current===generation.current)setRunning(false);}
 }
 return <section className="adhesion-panel" aria-label="Buscar itens para adesão">
  <div className="notice"><Search size={22}/><div><strong>Buscar itens para adesão</strong><p>Itens de órgãos federais em atas vigentes com adesão permitida. Preencha um ou mais filtros.</p></div></div>
  <form className="adhesion-form" onSubmit={e=>{e.preventDefault();search();}}>
   <StateFilter value={advanced.uf} disabled={running} onChange={uf=>setAdvanced({...advanced,uf})}/><label>UASG gerenciadora<input aria-label="UASG gerenciadora" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} placeholder="Ex.: 160488" value={uasg} onChange={e=>setUasg(e.target.value)} disabled={running}/></label>
   <label>CATMAT / CATSER<input aria-label="CATMAT ou CATSER" inputMode="numeric" pattern="[0-9]{1,10}" maxLength={10} placeholder="Ex.: 463536" value={code} onChange={e=>setCode(e.target.value)} disabled={running}/></label>
   <label>Tipo de item<select value={kind} onChange={e=>setKind(e.target.value)} disabled={running}><option value="">Materiais e serviços</option><option value="Material">Material — CATMAT</option><option value="Servico">Serviço — CATSER</option></select></label>
   <label className="adhesion-text">Objeto ou descrição<input aria-label="Objeto ou descrição" minLength={3} maxLength={160} placeholder="Ex.: impressora, chocolate ou manutenção" value={text} onChange={e=>setText(e.target.value)} disabled={running}/></label>
   <button className="solid" disabled={running}>{running?'Consultando…':'Pesquisar'}</button>
   <details className="advanced-filters"><summary>Mais filtros</summary><div className="advanced-grid">
    <label>Fornecedor — nome, CNPJ ou CPF<input value={advanced.supplier} maxLength={160} placeholder="Nome ou identificação do fornecedor" disabled={running} onChange={e=>setAdvanced({...advanced,supplier:e.target.value})}/></label>
    <label>Nome da unidade gerenciadora<input value={advanced.unitName} maxLength={160} placeholder="Ex.: batalhão, hospital ou universidade" disabled={running} onChange={e=>setAdvanced({...advanced,unitName:e.target.value})}/></label>
    <label>Ano da ata<input value={advanced.ataYear} inputMode="numeric" pattern="20[0-9]{2}" maxLength={4} placeholder="Ex.: 2026" disabled={running} onChange={e=>setAdvanced({...advanced,ataYear:e.target.value})}/></label>
    <label>Número da ata<input value={advanced.ata} maxLength={15} placeholder="Ex.: 58/2025" pattern="[0-9]{1,10}(/[0-9]{4})?" disabled={running} onChange={e=>setAdvanced({...advanced,ata:e.target.value})}/></label>
    <label>Número do pregão / compra<input value={advanced.purchase} inputMode="numeric" pattern="[0-9]{1,10}" maxLength={10} placeholder="Ex.: 90001" disabled={running} onChange={e=>setAdvanced({...advanced,purchase:e.target.value})}/></label>
    <label>Ano da compra<input value={advanced.year} inputMode="numeric" pattern="20[0-9]{2}" maxLength={4} placeholder="Ex.: 2026" disabled={running} onChange={e=>setAdvanced({...advanced,year:e.target.value})}/></label>
    <label>Número do item<input value={advanced.item} inputMode="numeric" pattern="[0-9]{1,10}" maxLength={10} placeholder="Ex.: 1" disabled={running} onChange={e=>setAdvanced({...advanced,item:e.target.value})}/></label>
    <label>Preço unitário mínimo (R$)<input type="number" min="0" step="0.0001" value={advanced.minPrice} placeholder="Sem mínimo" disabled={running} onChange={e=>setAdvanced({...advanced,minPrice:e.target.value})}/></label>
    <label>Preço unitário máximo (R$)<input type="number" min="0" step="0.0001" value={advanced.maxPrice} placeholder="Sem máximo" disabled={running} onChange={e=>setAdvanced({...advanced,maxPrice:e.target.value})}/></label>
    <label>Início da vigência — de<input type="date" value={advanced.startFrom} disabled={running} onChange={e=>setAdvanced({...advanced,startFrom:e.target.value})}/></label>
    <label>Início da vigência — até<input type="date" value={advanced.startTo} disabled={running} onChange={e=>setAdvanced({...advanced,startTo:e.target.value})}/></label>
    <label>Fim da vigência — de<input type="date" value={advanced.endFrom} disabled={running} onChange={e=>setAdvanced({...advanced,endFrom:e.target.value})}/></label>
    <label>Fim da vigência — até<input type="date" value={advanced.endTo} disabled={running} onChange={e=>setAdvanced({...advanced,endTo:e.target.value})}/></label>
   </div><p className="source">As datas delimitam o início ou o término informado da vigência. Os resultados permanecem restritos a atas vigentes de órgãos federais.</p></details>
   <button type="button" className="reload-list clear-filters" disabled={running} onClick={()=>{setUasg('');setCode('');setText('');setKind('');setAdvanced(emptyAdvanced);setOrder('expiry');setPageSize(50);setData(null);setError('');}}>Limpar filtros</button>
  </form>
  <p className="source">Os filtros preenchidos são combinados na base salva. A pesquisa permanece restrita a órgãos federais e atas vigentes com adesão permitida na base.</p>
  {error&&<div className="error" role="alert">{error}</div>}
  {data&&<>
   {data.mode==='indexed'&&<div className="result-toolbar"><label>Ordenar todos os resultados<select value={data.order} disabled={running} onChange={e=>{setOrder(e.target.value);search(false,{order:e.target.value});}}><option value="expiry">Próximos vencimentos</option><option value="expiry_desc">Vencimentos mais distantes</option><option value="price_asc">Menor preço unitário</option><option value="price_desc">Maior preço unitário</option><option value="start_desc">Início de vigência mais recente</option><option value="start_asc">Início de vigência mais antigo</option><option value="description">Descrição de A a Z</option></select></label><label>Resultados por página<select value={data.pageSize} disabled={running} onChange={e=>{setPageSize(Number(e.target.value));search(false,{pageSize:Number(e.target.value)});}}><option value="25">25</option><option value="50">50</option><option value="100">100</option></select></label></div>}
   <div className="scan-progress" role="status"><strong>{data.mode==='indexed'?'Consulta na base preparada':data.status==='complete'?'Consulta concluída no recorte informado':running?'Consulta em andamento':'Consulta parcial — pode continuar'}</strong><p>{data.mode==='indexed'?`${data.rows.length} de ${data.totalCount} registros de itens e fornecedores exibidos · ${data.orderLabel}`:`${data.rows.length} itens encontrados · ${data.checked} registros de itens verificados · ${data.pages} páginas consultadas`}</p><small>{data.mode==='indexed'?'Base preparada em:':'Consulta realizada em:'} {date(data.checkedAt)}{data.sourceAt&&<> · Arquivos oficiais: {date(data.sourceAt)}</>}{data.syncThrough&&<> · Alterações conferidas até: {date(data.syncThrough)}</>}</small></div>
   {data.initialLoadPending&&<p className="notice" role="status">Carga inicial em andamento: {Number(data.loadedCount).toLocaleString('pt-BR')} de {Number(data.expectedCount).toLocaleString('pt-BR')} itens disponíveis. A pesquisa abrange apenas os itens já importados; novos itens serão incluídos automaticamente.</p>}
   {data.updatePending&&<p className="notice">A conferência das alterações da base está incompleta. Resultados podem ter mudado na fonte; ausência de resultados não comprova ausência de opções.</p>}
   {data.error&&<div className="error" role="alert">{data.error} Nova tentativa a partir de {date(data.retryAt)}.</div>}
   <div className="scan-tools">{running?<button className="back" onClick={()=>{stop.current=true;}}>Pausar após esta etapa</button>:(data.status!=='complete'||data.nextCursor)&&<button className="solid" onClick={()=>search(true)}>{data.mode==='indexed'?'Carregar mais itens':'Continuar consulta'}</button>}</div>
   <p className="source">{data.note} {data.mode==='indexed'?'O filtro e a ordenação abrangem toda a base pesquisada, antes de carregar cada página.':'Cada execução avança até oito etapas curtas, preservando o progresso por até uma hora de inatividade.'} Compare preços apenas entre especificações, unidades de fornecimento e condições equivalentes. Consulte o saldo no detalhe de cada item.</p>
   {!data.rows.length&&<div className="empty">{data.initialLoadPending?'Nenhum item corresponde aos filtros entre os itens já importados. A carga inicial ainda está em andamento.':data.status==='complete'?'Nenhum item atende aos filtros e aos critérios de adesão no recorte consultado.':'Nenhum item aprovado nos critérios até esta etapa. Continue a consulta; resultados parciais não comprovam ausência de opções.'}</div>}
   <div className="results">{data.rows.map((r:any)=><article key={[r.numeroControlePncpAta,r.numeroItem,r.niFornecedor].join(':')}>
    <div className="card-top"><span className="badge">{r.adesaoInferida?'ADESÃO A CONFIRMAR':'ACEITA ADESÃO'}</span><span>Ata {r.numeroAtaRegistroPreco}{r.numeroAtaDocumento&&<> ou {r.numeroAtaDocumento}</>} · Item {Number(r.numeroItem)}</span></div>
    <h3>{r.descricaoItem}</h3><p>{r.nomeUnidadeGerenciadora||'Unidade gerenciadora'} · UASG {r.codigoUnidadeGerenciadora}</p>
    <div className="facts"><span>Preço unitário<strong>{money(r.valorUnitario)}</strong></span><span>Fim da vigência<strong>{date(r.dataVigenciaFinal)}</strong></span></div>
    <details className="adhesion-details"><summary>Fornecedor e dados da ata</summary>{r.numeroAtaDocumento&&<p>PNCP {r.numeroAtaRegistroPreco} · PDF oficial {r.numeroAtaDocumento}</p>}<p>{r.nomeRazaoSocialFornecedor} · {r.niFornecedor}</p>{r.adesaoInferida&&<p>Outro item desta ata aceita adesão. Confirme a permissão deste item com o órgão gerenciador antes de solicitar.</p>}<SupplierContact pncp={r.numeroControlePncpAta} document={r.niFornecedor}/><p>Pregão / compra {r.numeroCompra}/{r.anoCompra} · {catalogueCodeLabel(r)}</p>{r.objeto&&<p>Objeto: {r.objeto}</p>}<p>Atualização da ata no PNCP: {date(r.adesaoAtualizadaEm)}</p><p>Possibilidade de adesão consultada em: {date(r.adesaoConsultadaEm)}</p><p>Confira a especificação e as condições da ata no documento oficial.</p></details>
    <AdhesionBalance pncp={r.numeroControlePncpAta} item={Number(r.numeroItem)} document={r.niFornecedor}/>
    <VerifyAta id={r.numeroControlePncpAta}/>{official(r)&&<a className="detail" href={official(r)!} target="_blank" rel="noreferrer">Consultar ata no PNCP <ExternalLink size={16}/></a>}
   </article>)}</div>
  </>}
 </section>;
}
