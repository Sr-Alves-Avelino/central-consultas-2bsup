import type {Database} from './search.ts';
import {activeItem,isParticipant,supplierMatches} from '../lib/participations.ts';

export async function participationRows(db:Database,today:string){
 const result=await db.prepare("SELECT payload FROM snapshots WHERE id>=? AND id<?").bind('participation:','participation:\uffff').all<{payload:string}>();
 return result.results.map(r=>JSON.parse(r.payload)).filter(r=>activeItem(r,today)&&isParticipant(r.participation)&&supplierMatches(r.participation,r));
}
