import {stateMatches} from './geography.ts';
export const normal=(value:any)=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
export const itemKind=(row:any)=>normal(row.tipoItem).startsWith('serv')?'Servico':normal(row.tipoItem).startsWith('mat')?'Material':'';
export const matches=(row:any,text:string)=>normal(text).split(/\s+/).filter(Boolean).every(word=>normal([row.objeto,row.descricaoItem,row.numeroAtaRegistroPreco,row.numeroCompra,row.anoCompra,row.codigoItem,row.nomeRazaoSocialFornecedor,row.codigoUnidadeGerenciadora,row.nomeUnidadeGerenciadora].join(' ')).includes(word));
export const date=(v:any,time=false)=>v?new Date(String(v).length===10?v+'T12:00:00':v).toLocaleString('pt-BR',time?{dateStyle:'short',timeStyle:'short'}:{dateStyle:'short'}):'Não informada';
export const money=(v:any)=>v==null||v===''?'Não informado':new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(Number(v));
export const quantity=(v:any)=>v==null?'Não informada':new Intl.NumberFormat('pt-BR',{maximumFractionDigits:4}).format(Number(v));
export function pncpAta(row:any){const m=String(row.numeroControlePncpAta||'').match(/^(\d{14})-1-(\d+)\/(\d{4})-(\d+)$/);return m?'https://pncp.gov.br/app/atas/'+m[1]+'/'+m[3]+'/'+Number(m[2])+'/'+Number(m[4]):null;}
export function purchaseSort(groups:any[],order:string){return [...groups].sort((a,b)=>{
 const purchase=()=>Number(b.anoCompra||0)-Number(a.anoCompra||0)||Number(b.numeroCompra||0)-Number(a.numeroCompra||0);
 const value=order==='expiry'?String(a.earliestEnd||'9999').localeCompare(String(b.earliestEnd||'9999')):order==='expiry_desc'?String(b.latestEnd||'').localeCompare(String(a.latestEnd||'')):order==='oldest'?-purchase():order==='object'?normal(a.objeto).localeCompare(normal(b.objeto),'pt-BR'):purchase();
 return value||a.groupKey.localeCompare(b.groupKey);
});}

export const EMPTY_REFINEMENTS={uf:'',ataYear:'',year:'',ata:'',purchase:'',endFrom:'',endTo:'',code:'',supplier:'',kind:''};
export function refinedMatch(row:any,f:typeof EMPTY_REFINEMENTS){
 const ata=String(row.numeroAtaRegistroPreco||'').split('/'),wanted=f.ata.split('/');
 return stateMatches(row,f.uf)&&(!f.ataYear||ata[1]===f.ataYear)&&(!f.year||String(row.anoCompra)===f.year)&&(!f.purchase||Number(row.numeroCompra)===Number(f.purchase))&&(!f.ata||(Number(ata[0])===Number(wanted[0])&&(!wanted[1]||ata[1]===wanted[1])))&&(!f.endFrom||String(row.dataVigenciaFinal||'').slice(0,10)>=f.endFrom)&&(!f.endTo||String(row.dataVigenciaFinal||'').slice(0,10)<=f.endTo)&&(!f.code||(Number(f.code)>0&&Number(row.codigoItem)===Number(f.code)))&&(!f.kind||itemKind(row)===f.kind)&&(!f.supplier||normal([row.nomeRazaoSocialFornecedor,row.niFornecedor].join(' ')).includes(normal(f.supplier))||String(row.niFornecedor||'').replace(/\W/g,'').toUpperCase()===f.supplier.replace(/\W/g,'').toUpperCase());
}


export function catalogueCodeLabel(row: { tipoItem?: string; codigoItem?: number | string | null }) {
 const label = itemKind(row) === 'Servico' ? 'CATSER' : 'CATMAT';
 const code = Number(row.codigoItem);
 return Number.isSafeInteger(code) && code > 0 ? `${label} ${code}` : `${label} não informado`;
}
