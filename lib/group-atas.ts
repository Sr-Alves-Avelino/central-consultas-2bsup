/** Agrupa por identidade da compra, nunca pelo objeto ou apenas pelo número. */
export function groupAtas(rows:any[]){
 const groups=new Map<string,any>();
 for(const [index,ata] of rows.entries()){
  const pncp=String(ata.numeroControlePncpAta||'').match(/^(\d{14}-1-\d+\/\d{4})-\d+$/)?.[1];
  const key=ata.numeroControlePncpCompra||ata.idCompra||pncp||(ata.codigoUnidadeGerenciadora&&ata.numeroCompra&&ata.anoCompra?`${ata.codigoUnidadeGerenciadora}:${ata.codigoModalidadeCompra||''}:${ata.numeroCompra}:${ata.anoCompra}`:`ata:${ata.numeroControlePncpAta||index}`);
  if(!groups.has(key))groups.set(key,{...ata,groupKey:key,atas:[]});
  const group=groups.get(key);if(!group.atas.some((a:any)=>[a.numeroControlePncpAta||a.numeroAtaRegistroPreco,a.numeroItem||'',a.niFornecedor||''].join(':')===[ata.numeroControlePncpAta||ata.numeroAtaRegistroPreco,ata.numeroItem||'',ata.niFornecedor||''].join(':')))group.atas.push(ata);
 }
 return [...groups.values()].map(g=>({...g,ataCount:new Set(g.atas.map((a:any)=>a.numeroControlePncpAta||a.numeroAtaRegistroPreco)).size,itemCount:new Set(g.atas.filter((a:any)=>a.numeroItem!=null).map((a:any)=>String(Number(a.numeroItem)))).size,earliestEnd:g.atas.map((a:any)=>a.dataVigenciaFinal).filter(Boolean).sort()[0],latestEnd:g.atas.map((a:any)=>a.dataVigenciaFinal).filter(Boolean).sort().at(-1),search:g.atas.map((a:any)=>[a.objeto,a.descricaoItem,a.numeroAtaRegistroPreco,a.numeroCompra,a.anoCompra,a.nomeUnidadeGerenciadora,a.codigoUnidadeGerenciadora,a.codigoItem,a.nomeRazaoSocialFornecedor].filter(Boolean).join(' ')).join(' ')}));
}
