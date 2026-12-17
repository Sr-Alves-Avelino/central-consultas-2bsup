import {supplierMatches, TARGET} from '../lib/participations.ts';

const MAX_PAGES = 5;
const checked = () => new Date().toISOString();
const unconfirmed = (reason = 'insufficient_balance_evidence') => ({status: 'unconfirmed' as const, reason, checkedAt: checked()});
const ataKey = (value: unknown) => String(value ?? '').replace(/^0+(?=\d)/, '');
const role = (value: unknown) => String(value ?? '').normalize('NFD')
 .replace(/[\u0300-\u036f]/g, '').replace(/-/g, ' ').trim().toUpperCase();
const managerRole = (value: unknown) => ['GERENCIADOR', 'GERENCIADORA'].includes(role(value));
const inactive = (value: unknown) => value === true || ['true', 'sim', '1'].includes(String(value).toLowerCase());

export type Source = (endpoint: string, params: Record<string, string>) => Promise<any>;
export type BalanceItem = {pncp: string; ata: string; uasg: string; item: number; document: string};

function quantity(value: unknown): number | null {
 if (typeof value !== 'string' && typeof value !== 'number') return null;
 if (!/^\d+(?:\.\d+)?$/.test(String(value))) return null;
 const amount = Number(value);
 return Number.isFinite(amount) && amount <= Number.MAX_SAFE_INTEGER ? amount : null;
}

export function registeredQuantity(item: BalanceItem, evidence: any){
 if(evidence?.pncp!==item.pncp||!Array.isArray(evidence.items))return null;
 const rows=evidence.items.filter((row:any)=>row.item===item.item&&row.document===item.document);
 if(rows.length!==1)return null;
 const value=quantity(rows[0].registeredQuantity);
 if(value===null||typeof rows[0].unit!=='string'||!rows[0].unit.trim())return null;
 return {kind:'registered' as const,quantity:value,unit:rows[0].unit,checkedAt:evidence.checkedAt??null};
}

export async function awardedQuantity(item: BalanceItem, fetchSource: Source){
 const response=await fetchSource('2.1_consultarARPItem_Id',{numeroControlePncpAta:item.pncp});
 const rows=response?.resultado;
 if(!Array.isArray(rows)||response.totalPaginas!==1||rows.length!==response.totalRegistros)return null;
 const matches=rows.filter(row=>row?.numeroControlePncpAta===item.pncp&&
   String(row.codigoUnidadeGerenciadora)===item.uasg&&/^\d+$/.test(String(row.numeroItem))&&
   Number(row.numeroItem)===item.item&&String(row.niFornecedor).replace(/\D/g,'')===item.document&&
   !inactive(row.itemExcluido)&&!row.dataHoraExclusao);
 if(matches.length!==1)return null;
 const value=quantity(matches[0].quantidadeHomologadaVencedor);
 return value===null?null:{kind:'awarded' as const,quantity:value,unit:null,checkedAt:checked()};
}

async function completePages(fetchSource: Source, endpoint: string, params: Record<string, string>) {
 let expected: number[] | undefined;
 const rows: any[] = [];
 const pages = new Set<string>();
 for (let page = 1; page <= MAX_PAGES; page++) {
  const response = await fetchSource(endpoint, {...params, pagina: String(page), tamanhoPagina: '100'});
  const {resultado, totalRegistros, totalPaginas, numeroPagina} = response ?? {};
  if (!Array.isArray(resultado) || resultado.some(row => !row || typeof row !== 'object') ||
      !Number.isSafeInteger(totalRegistros) || totalRegistros < 0 ||
      !Number.isSafeInteger(totalPaginas) || totalPaginas < 0 || totalPaginas > MAX_PAGES ||
      (numeroPagina !== undefined && numeroPagina !== page) ||
      (totalRegistros > 0 && (!resultado.length || page > totalPaginas))) return null;
  if (expected && (expected[0] !== totalRegistros || expected[1] !== totalPaginas)) return null;
  expected = [totalRegistros, totalPaginas];
  const signature = JSON.stringify(resultado);
  if (resultado.length && pages.has(signature)) return null;
  pages.add(signature);
  rows.push(...resultado);
  if (page >= Math.max(1, totalPaginas)) return rows.length === totalRegistros ? rows : null;
 }
 return null;
}

export async function adhesionBalance(item: BalanceItem, fetchSource: Source) {
 const identity = await fetchSource('1.1_consultarARP_Id', {numeroControlePncpAta: item.pncp});
 const ata = identity?.resultado?.[0];
 if (!Array.isArray(identity?.resultado) || identity.resultado.length !== 1 ||
     identity.totalRegistros !== 1 || identity.totalPaginas !== 1 ||
     ata?.numeroControlePncpAta !== item.pncp || String(ata?.codigoUnidadeGerenciadora) !== item.uasg ||
     ataKey(ata?.numeroAtaRegistroPreco) !== ataKey(item.ata) ||
     inactive(ata?.ataExcluido) || ata?.dataHoraExclusao) return unconfirmed('ata_identity_unconfirmed');

 const args = {numeroAta: String(ata.numeroAtaRegistroPreco), unidadeGerenciadora: item.uasg,
               numeroItem: String(item.item)};
 const rows = await completePages(fetchSource, '3_consultarUnidadesItem', args);
 if (!rows?.length || rows.some(row => ataKey(row.numeroAta) !== ataKey(item.ata) ||
     String(row.unidadeGerenciadora) !== item.uasg || !/^\d+$/.test(String(row.numeroItem)) ||
     Number(row.numeroItem) !== item.item)) return unconfirmed('units_unconfirmed');

 const active = rows.filter(row => !row.dataHoraExclusao);
 const targetRows = active.filter(row => String(row.codigoUnidade) === TARGET);
 if (targetRows.length !== 1 || !supplierMatches(targetRows[0], {niFornecedor: item.document}) ||
     targetRows[0].aceitaAdesao !== true || role(targetRows[0].tipoUnidade) !== 'NAO PARTICIPANTE')
  return unconfirmed('target_unit_unconfirmed');
 const target = targetRows[0];

 const official = quantity(target.saldoAdesoes);
 if (official !== null) {
  return {status: 'official' as const, quantity: official, checkedAt: checked(),
          sourceUpdatedAt: typeof target.dataHoraAtualizacao === 'string' ? target.dataHoraAtualizacao : null};
 }

 const limit = quantity(target.qtdLimiteAdesao);
 // A single gerenciadora with no participating units allows its balance to
 // bound the estimate. Multi-unit balances need a separate validated rule.
 const managers = active.filter(row => String(row.codigoUnidade) === item.uasg &&
     managerRole(row.tipoUnidade));
 if (limit === null || !Number.isSafeInteger(limit) || managers.length !== 1 || item.uasg === TARGET ||
     active.some(row => !supplierMatches(row, {niFornecedor: item.document}) ||
                        (!managerRole(row.tipoUnidade) && role(row.tipoUnidade) !== 'NAO PARTICIPANTE'))) return unconfirmed();
 const manager = managers[0];
 const remaining = quantity(manager.saldoAdesoes);
 if (remaining === null || manager.aceitaAdesao !== true) return unconfirmed();

 const approvals = await completePages(fetchSource, '5_consultarAdesoesItem', {...args, unidade: TARGET});
 if (!approvals || approvals.some(row => ataKey(row.numeroAta) !== ataKey(item.ata) ||
     String(row.unidadeGerenciadora) !== item.uasg || String(row.unidadeNaoParticipante) !== TARGET ||
     !/^\d{4}-\d{2}-\d{2}/.test(String(row.dataAprovacaoAnalise)))) return unconfirmed();
 const amounts = approvals.map(row => quantity(row.quantidadeAprovadaAdesao));
 if (amounts.some(value => value === null || !Number.isSafeInteger(value)) ||
     new Set(approvals.map(row => JSON.stringify([row.dataAprovacaoAnalise, row.quantidadeAprovadaAdesao]))).size !== approvals.length)
  return unconfirmed();
 const used = amounts.reduce<number>((sum, value) => sum + (value ?? 0), 0);
 if (!Number.isSafeInteger(used) || used > limit) return unconfirmed();

 const estimate = Math.min(limit - used, remaining);
 if (estimate <= 0) return unconfirmed();
 return {status: 'estimated' as const, quantity: estimate,
         checkedAt: checked(), limit, approved: used, managerBalance: remaining};
}
