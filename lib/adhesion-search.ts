import {matchesCode} from './purchase-display.ts';
import {STATES} from './geography.ts';
// Search data is temporary; it never changes the participant database.
export const SEARCH_VERSION=3;
export type Filters={uf?:string;uasg:string;code:string;text:string;kind:string;supplier?:string;unitName?:string;ataYear?:string;ata?:string;purchase?:string;year?:string;item?:string;startFrom?:string;startTo?:string;endFrom?:string;endTo?:string;minPrice?:string;maxPrice?:string};
export const normal=(value:any)=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,' ').trim();
export function filtersOf(input:any):Filters{
 const f={uasg:String(input?.uasg||'').trim(),code:String(input?.code||'').trim(),text:String(input?.text||'').trim(),kind:String(input?.kind||'')};
 const extra:Record<string,string>={};
 for(const key of ['uf','supplier','unitName','ataYear','ata','purchase','year','item','startFrom','startTo','endFrom','endTo','minPrice','maxPrice'])extra[key]=String(input?.[key]??'').trim();
 if(!f.uasg&&!f.code&&!f.text&&!f.kind&&!Object.values(extra).some(Boolean))throw Error('Preencha pelo menos um filtro de pesquisa.');
 extra.uf=extra.uf.toUpperCase();if(extra.uf==='UNKNOWN')extra.uf='unknown';
 if(extra.uf&&!STATES.includes(extra.uf)&&extra.uf!=='unknown')throw Error('Estado inválido.');
 if(extra.unitName.length>160)throw Error('Use até 160 caracteres no nome da unidade.');
 if(extra.ataYear&&!/^20\d{2}$/.test(extra.ataYear))throw Error('Informe o ano da ata com quatro dígitos.');
 if(extra.supplier.length>160)throw Error('Use até 160 caracteres no fornecedor.');
 if(extra.ata&&!/^\d{1,10}(?:\/\d{4})?$/.test(extra.ata))throw Error('Informe a ata como número ou número/ano.');
 for(const key of ['purchase','item'])if(extra[key]&&!/^\d{1,10}$/.test(extra[key]))throw Error('Número da compra e item devem ser numéricos.');
 if(extra.year&&!/^20\d{2}$/.test(extra.year))throw Error('Informe o ano da compra com quatro dígitos.');
 for(const key of ['startFrom','startTo','endFrom','endTo'])if(extra[key]&&(!/^\d{4}-\d{2}-\d{2}$/.test(extra[key])||!Number.isFinite(Date.parse(extra[key]+'T12:00:00Z'))||new Date(extra[key]+'T12:00:00Z').toISOString().slice(0,10)!==extra[key]))throw Error('Data de vigência inválida.');
 for(const [from,to]of [['startFrom','startTo'],['endFrom','endTo']])if(extra[from]&&extra[to]&&extra[from]>extra[to])throw Error('A data inicial do intervalo deve ser anterior ou igual à final.');
 for(const key of ['minPrice','maxPrice'])if(extra[key]){const value=Number(extra[key]);if(!Number.isFinite(value)||value<0||value>1e15)throw Error('Informe preços válidos, maiores ou iguais a zero.');extra[key]=String(value);}
 if(extra.minPrice&&extra.maxPrice&&Number(extra.minPrice)>Number(extra.maxPrice))throw Error('O preço mínimo deve ser menor ou igual ao máximo.');

 if(f.uasg&&!/^\d{6}$/.test(f.uasg))throw Error('A UASG deve ter seis dígitos.');
 if(f.code&&!/^\d{1,10}$/.test(f.code))throw Error('Informe um CATMAT/CATSER numérico.');
 if(f.text&&(f.text.length<3||f.text.length>160))throw Error('Use de 3 a 160 caracteres no objeto/descrição.');
 if(!['','Material','Servico'].includes(f.kind))throw Error('Tipo de item inválido.');
 return {...f,...Object.fromEntries(Object.entries(extra).filter(([,value])=>value!==''))};
}
export const active=(r:any,today:string)=>!r.ataExcluido&&!r.itemExcluido&&!r.dataHoraExclusao&&String(r.dataVigenciaInicial||'').slice(0,10)<=today&&String(r.dataVigenciaFinal||'').slice(0,10)>=today;
export const textMatches=(f:Filters,r:any)=>normal(f.text).split(' ').every(t=>normal([r.objeto,r.descricaoItem].join(' ')).includes(t));
export const itemMatches=(f:Filters,r:any)=>String(r.codigoUnidadeGerenciadora)!=='160494'&&(!f.uasg||String(r.codigoUnidadeGerenciadora)===f.uasg)&&matchesCode(r.codigoItem,f.code)&&(!f.kind||normal(r.tipoItem)===normal(f.kind));
export const itemKey=(r:any)=>[r.numeroControlePncpAta,r.numeroItem,r.niFornecedor||''].join(':');
// Do not retain quantities in the search session or in its results.
const FIELDS=['esferaId','esferaFonte','numeroAtaRegistroPreco','codigoUnidadeGerenciadora','nomeUnidadeGerenciadora','numeroCompra','anoCompra','codigoModalidadeCompra','numeroItem','codigoItem','tipoItem','niFornecedor','nomeRazaoSocialFornecedor','valorUnitario','descricaoItem','objeto','dataVigenciaInicial','dataVigenciaFinal','dataHoraAtualizacao','dataHoraExclusao','ataExcluido','itemExcluido','numeroControlePncpAta','numeroControlePncpCompra','idCompra'];
export const lightItem=(row:any)=>Object.fromEntries(FIELDS.filter(k=>row[k]!==undefined).map(k=>[k,row[k]]));
export function purchaseKey(row:any){const m=String(row.numeroControlePncpAta||row.numeroControlePncpCompra||'').match(/^(\d{14})-1-(\d+)\/(\d{4})/);return m?m[1]+'/'+m[3]+'/'+Number(m[2]):null;}
export const permittedAta=(r:any,today:string)=>r.possibilidadeAdesao===true&&!r.cancelado&&!r.dataCancelamento&&String(r.dataVigenciaInicio||'').slice(0,10)<=today&&String(r.dataVigenciaFim||'').slice(0,10)>=today;
export function newJob(f:Filters,now=new Date()){
 const today=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).format(now),day=(n:number)=>new Date(Date.parse(today+'T12:00:00Z')+n*86400000).toISOString().slice(0,10);
 const tasks:any[]=f.code?[{type:'items',window:0,page:1},{type:'items',window:1,page:1}]:[{type:'atas',window:0,page:1},{type:'atas',window:1,page:1}];
 return {version:SEARCH_VERSION,id:crypto.randomUUID(),filters:f,today,windows:[[day(-364),today],[day(-729),day(-365)]],endWindows:[[today,day(364)],[day(365),day(729)]],tasks,rows:[] as any[],seen:{} as Record<string,boolean>,purchases:{} as Record<string,any>,calls:0,pages:0,checked:0,atas:0,startedAt:now.toISOString(),checkedAt:now.toISOString(),status:'running',retryAt:null as string|null,error:'',failures:0};
}
