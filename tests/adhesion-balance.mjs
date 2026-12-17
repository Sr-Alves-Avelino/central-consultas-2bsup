import assert from 'node:assert/strict';
import {adhesionBalance, awardedQuantity, registeredQuantity} from '../src/adhesion-balance.ts';

const item = {pncp:'00394452000103-1-020430/2026-000005',ata:'87/2026',uasg:'160416',
              item:17,document:'39707683000157'};
const identity = {numeroControlePncpAta:item.pncp,numeroAtaRegistroPreco:'00087/2026',
                  codigoUnidadeGerenciadora:item.uasg};
const common = {numeroAta:'00087/2026',unidadeGerenciadora:item.uasg,numeroItem:'00017',
                fornecedor:'39.707.683/0001-57 - Fornecedor',aceitaAdesao:true};
const target = {...common,codigoUnidade:'160494',tipoUnidade:'NÃO-PARTICIPANTE',qtdLimiteAdesao:80};
const manager = {...common,codigoUnidade:item.uasg,tipoUnidade:'GERENCIADORA',saldoAdesoes:70};
const approved = {numeroAta:'87/2026',unidadeGerenciadora:item.uasg,unidadeNaoParticipante:'160494',
                  dataAprovacaoAnalise:'2026-12-16',quantidadeAprovadaAdesao:30};
const page = (resultado, override={}) => ({resultado,totalRegistros:resultado.length,
                                           totalPaginas:resultado.length?1:0,...override});
const lookup = (units, approvals=page([approved]), id=identity) => adhesionBalance(item,async(endpoint,params)=>{
 if(endpoint==='1.1_consultarARP_Id')return page([id]);
 if(endpoint==='3_consultarUnidadesItem')return units;
 assert.equal(params.unidade,'160494');
 assert.equal(params.numeroItem,'17');
 return approvals;
});

let result = await lookup(page([target,manager]));
assert.equal(result.status,'estimated');
assert.equal(result.quantity,50);
assert.equal(result.approved,30);
result = await lookup(page([target,{...manager,saldoAdesoes:20}]));
assert.equal(result.quantity,20);
result = await lookup(page([{...target,saldoAdesoes:0}]));
assert.equal(result.status,'official');
assert.equal(result.quantity,0);

for (const [units,approvals,id] of [
 [page([])],
 [page([{...target,fornecedor:'11.111.111/0001-11 - Outro'}])],
 [page([target,target,manager])],
 [page([target,manager,{...common,tipoUnidade:'PARTICIPANTE',codigoUnidade:'160425'}])],
 [page([target,manager]),page([approved],{totalRegistros:2})],
 [page([target,{...manager,saldoAdesoes:0}])],
 [page([target,manager]),page([approved]),{...identity,numeroControlePncpAta:'outra'}],
]){
 result=await lookup(units,approvals,id);
 assert.equal(result.status,'unconfirmed');
 assert.equal('quantity' in result,false);
}
console.log('Saldo por item: identidade, teto, saldo oficial zero e ausência de evidência aprovados.');

const evidence={pncp:item.pncp,checkedAt:'2026-12-16T10:00:00Z',
 items:[{item:item.item,document:item.document,registeredQuantity:'15000',unit:'Unidade'}]};
assert.deepEqual(registeredQuantity(item,evidence),{kind:'registered',quantity:15000,unit:'Unidade',
 checkedAt:evidence.checkedAt});
assert.equal(registeredQuantity(item,{...evidence,pncp:'outra'}),null);
assert.equal(registeredQuantity(item,{...evidence,items:[...evidence.items,...evidence.items]}),null);
const award={numeroControlePncpAta:item.pncp,codigoUnidadeGerenciadora:item.uasg,numeroItem:'00017',
 niFornecedor:item.document,quantidadeHomologadaVencedor:'12000'};
assert.equal((await awardedQuantity(item,async()=>page([award]))).quantity,12000);
assert.equal(await awardedQuantity(item,async()=>page([{...award,niFornecedor:'99999999999999'}])),null);
assert.equal(await awardedQuantity(item,async()=>page([award],{totalRegistros:2})),null);
