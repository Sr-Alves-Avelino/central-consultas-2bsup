import {UASG_UF} from './uasg-uf.ts';
export const STATES='AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO'.split(' ');
export function stateOf(row:any){return UASG_UF[String(row.codigoUnidadeGerenciadora||'').padStart(6,'0')]||'';}
export function stateMatches(row:any,uf:string){return !uf||(uf==='unknown'?!stateOf(row):stateOf(row)===uf);}
export function stateCodes(uf:string){return Object.keys(UASG_UF).filter(code=>uf==='unknown'||UASG_UF[code]===uf);}
