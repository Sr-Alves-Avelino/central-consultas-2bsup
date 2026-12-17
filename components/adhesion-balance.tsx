import {useState} from 'react';

type Snapshot =
 | {status:'official';quantity:number;checkedAt:string;unit?:string;sourceUpdatedAt?:string}
 | {status:'estimated';quantity:number;checkedAt:string;unit?:string;limit:number;approved:number;managerBalance:number};
type ReferenceQuantity = {kind:'registered'|'awarded';quantity:number;unit?:string;checkedAt?:string};
type Balance = (Snapshot | {status:'unconfirmed'|'unavailable';checkedAt:string;reason?:string}) &
 {referenceQuantity?:ReferenceQuantity};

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
   {result?.referenceQuantity&&<p>
    <strong>{result.referenceQuantity.kind==='registered'?'Quantidade registrada na ata':'Quantidade homologada para o fornecedor'}</strong>
    {' · '+format.format(result.referenceQuantity.quantity)}
    {result.referenceQuantity.unit&&' · '+result.referenceQuantity.unit}
    {result.referenceQuantity.checkedAt&&' · Conferida em '+date(result.referenceQuantity.checkedAt)}
    . Esse valor é de referência e não indica o saldo para adesão.
   </p>}
   {result?.status==='unconfirmed'&&<p>{result.reason==='target_unit_unconfirmed'?
    'Saldo não confirmado para o 2º B Sup.':'Saldo não confirmado pela fonte oficial.'}</p>}
   {result?.status==='unavailable'&&<p>{last?'Último valor consultado. Atualização pendente.':'Saldo não confirmado. A fonte está indisponível.'}</p>}
  </div>
 </div>;
}
