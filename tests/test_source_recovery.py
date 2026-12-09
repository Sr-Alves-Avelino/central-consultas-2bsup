import copy
import datetime as dt
import unittest

from source_recovery import (_CACHE, complete_rows, metadata_for_item, recover_identity,
    recover_items, registry_sphere, retry_details, supplier_from_units, validate_item)
from refresh_own import SourceError

IDENT='12345678000199-1-000001/2026-000001'
ATA=dict(numeroControlePncpAta=IDENT,codigoUnidadeGerenciadora='160488',
 numeroAtaRegistroPreco='00001/2026',idCompra='16048805900012026',numeroCompra='90001',
 dataVigenciaInicial='2026-01-01',dataVigenciaFinal='2027-01-01',quantidadeItens=1)
ITEM=dict(ATA,numeroControlePncpAta=None,numeroItem='00001',niFornecedor='12345678000199',
 descricaoItem='Material exato',valorUnitario='1.00000000000001')


def page(rows, **extra):
    return dict(resultado=rows,totalRegistros=len(rows),totalPaginas=1 if rows else 0,**extra)


class SourceRecoveryTests(unittest.TestCase):
    def setUp(self):
        _CACHE.clear()

    def test_identity_from_exact_official_contract_without_changing_source_fields(self):
        original=copy.deepcopy(ITEM)
        result=recover_identity(ITEM,lambda *_:page([ATA]))
        self.assertEqual(result['numeroControlePncpAta'],IDENT)
        self.assertEqual(ITEM,original)
        self.assertEqual(result['valorUnitario'],ITEM['valorUnitario'])
        self.assertEqual(result['identityRecovery']['source'],'Compras.gov/1_consultarARP')

    def test_crossing_requires_every_identity_field_and_unique_match(self):
        changes=dict(codigoUnidadeGerenciadora='160494',idCompra='other',
            numeroAtaRegistroPreco='2/2026',dataVigenciaInicial='2026-01-02',dataVigenciaFinal='2027-01-02')
        for key,value in changes.items():
            with self.subTest(key=key), self.assertRaises(SourceError):
                metadata_for_item(ITEM,lambda *_:page([{**ATA,key:value}]))
        with self.assertRaises(SourceError):metadata_for_item(ITEM,lambda *_:page([ATA,ATA]))
        with self.assertRaises(SourceError):recover_identity({**ITEM,'numeroControlePncpAta':'contradiction'},lambda *_:page([ATA]))

    def test_pagination_must_be_complete_stable_and_not_repeated(self):
        def source(path,params):
            return dict(resultado=[{'n':params['pagina']}],totalRegistros=2,totalPaginas=2)
        self.assertEqual(len(complete_rows(source,'path',{})),2)
        for fn in (lambda *_:dict(page([{'n':1}]),totalRegistros=2,totalPaginas=2),
                   lambda p,q:dict(page([{'n':q['pagina']}]),totalRegistros=2 if q['pagina']==1 else 3,totalPaginas=2)):
            with self.assertRaises(SourceError):complete_rows(fn,'path',{})

    def test_missing_item_pncp_recovered_only_for_matching_complete_ata(self):
        rows=recover_items(ATA,lambda *_:page([ITEM,{**ITEM,'idCompra':'another-purchase'}]))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['numeroControlePncpAta'],IDENT)
        for data in ([],[{**ITEM,'numeroControlePncpAta':'contradiction'}],
                     [{**ITEM,'numeroItem':None}],[ITEM,{**ITEM,'valorUnitario':'9'}]):
            with self.assertRaises(SourceError):recover_items(ATA,lambda *_:page(data))

    def test_empty_list_does_not_prove_zero_without_quantity(self):
        with self.assertRaises(SourceError):recover_items({k:v for k,v in ATA.items() if k!='quantidadeItens'},lambda *_:page([]))
        self.assertEqual(recover_items({**ATA,'quantidadeItens':0},lambda *_:page([])),[])

    def test_registry_uses_required_status_and_exact_cnpj(self):
        calls=[]
        def source(path,params):
            calls.append(params)
            return page([dict(cnpjCpfOrgao='12345678000199',esfera='F')])
        self.assertEqual(registry_sphere('12345678000199',source),'F')
        self.assertEqual(calls[0]['statusOrgao'],'true')
        with self.assertRaises(SourceError):registry_sphere('different',source)
        self.assertIsNone(registry_sphere('12345678000199',lambda *_:page([])))

    def test_missing_supplier_requires_exact_target_item_description_and_one_document(self):
        missing={**ITEM,'niFornecedor':None}
        unit=dict(codigoUnidade='160494',tipoUnidade='PARTICIPANTE',numeroAta='1/2026',
          numeroItem=1,unidadeGerenciadora='160488',descricaoItem=ITEM['descricaoItem'],
          fornecedor='12345678000199 - Fornecedor')
        self.assertEqual(supplier_from_units(missing,[unit],'160494')['niFornecedor'],'12345678000199')
        for rows in ([],[{**unit,'descricaoItem':'Outra descrição'}],
                     [unit,{**unit,'fornecedor':'98765432000188 - Outro'}],
                     [{**unit,'numeroAta':'2/2026'}],[{**unit,'fornecedor':None}]):
            with self.assertRaises(SourceError):supplier_from_units(missing,rows,'160494')

    def test_retry_progression_and_retry_after_never_bypassed(self):
        stamp=dt.datetime(2026,12,9,tzinfo=dt.timezone.utc)
        self.assertEqual(retry_details(SourceError('Item incompleto'),1,stamp)['retryAt'],(stamp+dt.timedelta(minutes=30)).isoformat())
        self.assertEqual(retry_details(SourceError('Item incompleto'),2,stamp)['retryAt'],(stamp+dt.timedelta(hours=1)).isoformat())
        deadline=(stamp+dt.timedelta(days=1)).isoformat()
        self.assertEqual(retry_details(SourceError('HTTP 429',deadline),1,stamp)['retryAt'],deadline)
        self.assertEqual(retry_details(SourceError('HTTP 503'),1,stamp)['category'],'transport')

    def test_invalid_price_or_missing_description_cannot_be_confirmed(self):
        validate_item(ITEM)
        for value in (None,'NaN','Infinity','-1','1,25'):
            with self.subTest(value=value),self.assertRaises(SourceError):validate_item({**ITEM,'valorUnitario':value})
        for row in ({**ITEM,'descricaoItem':None},{**ITEM,'numeroItem':'0'}):
            with self.assertRaises(SourceError):validate_item(row)


if __name__=='__main__':unittest.main()
