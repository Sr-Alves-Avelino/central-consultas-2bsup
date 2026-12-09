'use client';
import {useEffect,useRef,useState} from 'react';
import OwnAtasPanel from '../components/own-atas-panel';
import ParticipationsPanel from '../components/participations-panel';
import AdhesionPanel from '../components/adhesion-panel';
import UpdateStatusPanel from '../components/update-status-panel';
import {Search,Building2,Users,ArrowLeft,RefreshCw} from 'lucide-react';
const RGO='https://script.google.com/macros/s/AKfycbxg2pqOo_AyuH3MoZ4naBxKDUqCbPOym5siLThWs8TdN7cESDQ2S8Qv8D5fH_GzGMR_/exec';
const paths=[{Icon:Building2,title:'Atas gerenciadas',mode:'proprias'},{Icon:Users,title:'Atas participantes',mode:'participantes'},{Icon:Search,title:'Possíveis adesões',mode:'adesao'}];
function Symbols(){return <div className="branch-symbols" aria-label="Material Bélico, Intendência e Saúde"><img className="symbol-mb" src="/material-belico.png" alt="Material Bélico"/><img className="symbol-int" src="/intendencia.png" alt="Intendência"/><img className="symbol-health" src="/saude.png" alt="Saúde"/></div>}
export default function Home(){
 const [area,setArea]=useState('inicio'),[mode,setMode]=useState('proprias');
 const heading=useRef<HTMLHeadingElement>(null),first=useRef(true);
 useEffect(()=>{if(first.current){first.current=false;return;}heading.current?.focus();window.scrollTo(0,0);},[area]);
 const photo=area!=='busca';
 return <div className={'portal scene-portal '+(photo?'photo-portal':'')}>
 <div className="ceremony-background" aria-hidden="true"/>
 {!photo&&<header className="masthead"><button className="identity" onClick={()=>setArea('inicio')} aria-label="Voltar ao início"><img src="/brasao-2bsup.png" alt="Brasão do 2º Batalhão de Suprimento"/><span>EXÉRCITO BRASILEIRO<strong>2º Batalhão de Suprimento</strong></span></button><span className="header-unit">SALC · UASG 160494</span></header>}
 {photo&&<nav className="photo-nav" aria-label="Navegação">{area!=='inicio'?<button onClick={()=>setArea(area==='atualizacao'?'atas':'inicio')}><ArrowLeft size={18}/>{area==='atualizacao'?'Voltar à Central de Atas':'Início'}</button>:<span className="photo-unit">SALC · UASG 160494</span>}{area==='atas'&&<button onClick={()=>setArea('atualizacao')}><RefreshCw size={17}/>Conferir atualização</button>}</nav>}
 <main className={photo?'photo-main':'search-main'}>
 {area==='inicio'?<section className="photo-landing"><img className="hero-shield" src="/brasao-2bsup.png" alt="Brasão do 2º B Sup"/><Symbols/><h1 ref={heading} tabIndex={-1}>2º Batalhão de Suprimento</h1><p className="photo-subtitle">Central de Consultas</p><div className="photo-options home-options"><button onClick={()=>setArea('atas')}>Central de Atas</button><a href={RGO} target="_blank" rel="noreferrer">RGO<span className="sr-only"> (abre em nova aba)</span></a></div></section>
 :area==='atas'?<section className="photo-landing atas-landing"><h1 ref={heading} tabIndex={-1} className="sr-only">Central de Atas</h1><div className="photo-options ata-options">{paths.map(({Icon,title,mode:m})=><button key={m} onClick={()=>{setMode(m);setArea('busca')}}><Icon size={25} strokeWidth={1.5}/>{title}</button>)}</div></section>
 :area==='atualizacao'?<section className="photo-updates"><h1 ref={heading} tabIndex={-1} className="sr-only">Atualização dos dados</h1><UpdateStatusPanel/></section>
 :<><button className="back" onClick={()=>setArea('atas')}>← Central de Atas</button><div className="eyebrow">REGISTRO DE PREÇOS</div><h1 ref={heading} tabIndex={-1} className="compact">{paths.find(p=>p.mode===mode)?.title}</h1><p className="intro">Encontre o item certo e consulte os dados na fonte oficial.</p>{mode==='participantes'&&<ParticipationsPanel/>}{mode==='adesao'&&<AdhesionPanel/>}{mode==='proprias'&&<OwnAtasPanel/>}</>}
 {!photo&&<footer className="portal-footer"><span>2º Batalhão de Suprimento</span><span>Suprimento · Logística · Prontidão</span></footer>}
 </main></div>
}
