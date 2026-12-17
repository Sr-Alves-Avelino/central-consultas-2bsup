import {useState} from 'react';

type Snapshot =
 | {status:'official';quantity:number;checkedAt:string;unit?:string;sourceUpdatedAt?:string}
 | {status:'estimated';quantity:number;checkedAt:string;unit?:string;limit:number;approved:number;managerBalance:number};
type Balance = Snapshot | {status:'unconfirmed'|'unavailable';checkedAt:string};

const format = new Intl.NumberFormat('pt-BR',{maximumFractionDigits:20});
const date = (value:string) => new Date(value).toLocaleString('pt-BR',{
 dateStyle:'short',timeStyle:'short',timeZone:'America/Sao_Paulo'
});

export default function AdhesionBalance({pncp,item,document}:{pncp:string;item:number;document:string}){
 const [busy,setBusy]=useState(false);
 const [result,setResult]=useState<Balance|null>(null);
 const [last,setLast]=useState<Snapshot|null>(null);

 async function consult(){
  if(busy)return;
  setBusy(true);
  try{
   const response=await fetch('/api/saldo-adesao',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pncp,item,document})});
   if(!response.ok)throw new Error('Consulta indisponível');
   const data:Balance=await response.json();
   setResult(data);
   if(data.status==='official'||data.status==='estimated')setLast(data);
  }catch{
   setResult({status:'unavailable',checkedAt:new Date().toISOString()});
  }finally{
   setBusy(false);
  }
 }

 const shown=result?.status==='unavailable'?last:result;
 return <div className="adhesion-details">
  <button className="back" type="button" disabled={busy} onClick={consult}>
   {busy?'Consultando saldo…':'Consultar saldo para adesão'}
  </button>
  <div role="status">
   {shown?.status==='official'&&<p><strong>Saldo oficial informado ao 2º B Sup</strong> · {format.format(shown.quantity)}{shown.unit&&' · '+shown.unit}</p>}
   {shown?.status==='estimated'&&<>
    <p><strong>Até {format.format(shown.quantity)}{shown.unit&&' · '+shown.unit}</strong> — limite estimado para o 2º B Sup.</p>
    <p>Limite do órgão {format.format(shown.limit)} · Adesões aprovadas {format.format(shown.approved)} · Saldo da gerenciadora {format.format(shown.managerBalance)}.</p>
   </>}
   {shown&&(shown.status==='official'||shown.status==='estimated')&&
    <p>Consultado em {date(shown.checkedAt)}. Confirme a quantidade com o órgão gerenciador.</p>}
   {result?.status==='unconfirmed'&&<p>Saldo não confirmado pela fonte oficial.</p>}
   {result?.status==='unavailable'&&<p>{last?'Último valor consultado. Atualização pendente.':'Saldo não confirmado. A fonte está indisponível.'}</p>}
  </div>
 </div>;
}
