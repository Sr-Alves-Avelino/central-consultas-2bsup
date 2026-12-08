'use client';
import {useState} from 'react';
export default function VerifyAta({id}:{id:string}){
 const [data,setData]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function verify(){setBusy(true);setData(null);setError('');try{const r=await fetch('/api/verificar-ata',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});const d:any=await r.json();if(!r.ok)throw Error(d.error);setData(d);}catch(e:any){setError(e.message||'Não foi possível conferir o PNCP.');}finally{setBusy(false);}}
 return <div className="verify-ata"><button className="reload-list" disabled={busy} onClick={verify}>{busy?'Conferindo PNCP…':'Verificar situação no PNCP'}</button>{error&&<p role="alert">{error}</p>}{data&&<div role="status"><strong>{data.eligible?'Vigência e permissão de adesão confirmadas':data.cancelado?'O PNCP informa cancelamento':!data.possibilidadeAdesao?'O PNCP não permite adesão':'Ata fora da vigência informada'}</strong><p>Conferido em {new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',dateStyle:'short',timeStyle:'short'}).format(new Date(data.checkedAt))}.</p><p>{data.note}</p></div>}</div>;
}
