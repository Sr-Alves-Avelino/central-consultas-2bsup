import copy
import hashlib
import unittest
from recover_reviewed_ata import validate_reviewed, recover_live
from unittest.mock import patch
from urllib.error import HTTPError
from refresh_own import SourceError

ID='12345678000199-1-000001/2026-000001'
ATA=b'%PDF reviewed ata'
TR=b'%PDF reviewed TR'
PREFIX='https://pncp.gov.br/pncp-api/v1/orgaos/12345678000199/compras/2026/1'

class RecoverReviewedTests(unittest.TestCase):
    def setUp(self):
        self.manifest=dict(pncp=ID,uasg='160488',ata='1/2026',purchase='90001',purchaseYear='2026',
            supplierDocument='12345678000199',supplierName='Fornecedor',reviewedCompleteItemList=True,
            ataDocument=dict(url=PREFIX+'/atas/1/arquivos/1',sha256=hashlib.sha256(ATA).hexdigest()),
            catalogueDocument=dict(url=PREFIX+'/arquivos/4',sha256=hashlib.sha256(TR).hexdigest()),
            expectedTotal='10.10',items=[dict(number=20,code=123456,quantity='2',price='5.05',total='10.10',description='Especificação integral da ata.',unit='UND')])
        self.permission=dict(numeroControlePNCP=ID,numeroAtaRegistroPreco='00001',anoAta=2026,
            possibilidadeAdesao=True,cancelado=False,orgaoEntidade={'esferaId':'F'},
            unidadeOrgao={'codigoUnidade':'160488'},dataVigenciaInicio='2026-01-01',dataVigenciaFim='2027-01-01')
        self.result=dict(numeroItem=20,niFornecedor='12345678000199',nomeRazaoSocialFornecedor='Fornecedor',
            situacaoCompraItemResultadoId=1,numeroControlePNCPCompra=ID.rsplit('-',1)[0],
            valorUnitarioHomologado='5.0500',quantidadeHomologada='2.00000',valorTotalHomologado='10.1000')
        self.records={20:(dict(numeroItem=20,temResultado=True,materialOuServico='M',valorUnitarioEstimado='99.99'),[self.result])}

    def run_case(self,ata=ATA,tr=TR,text='20 Especificação 123456 UND 2'):
        return validate_reviewed(self.manifest,self.permission,self.records,ata,tr,text,'2026-12-09')

    def test_verified_results_preserve_registered_price_not_estimate_and_full_specification(self):
        data=self.run_case()
        self.assertEqual(data['normalizedRows'][0]['price'],'5.05')
        self.assertEqual(data['rawRows'][0]['quantidadeRegistrada'],'2.00000')
        self.assertTrue(data['notPublished'])
        self.assertEqual(data['rawRows'][0]['descricaoItem'],'Especificação integral da ata.')
        self.assertEqual(data['remoteWrites'],0)

    def test_document_change_or_other_ata_is_rejected(self):
        with self.assertRaises(ValueError):self.run_case(ata=b'changed')
        self.manifest['ataDocument']['url']=PREFIX+'/atas/2/arquivos/1'
        with self.assertRaises(ValueError):self.run_case()

    def test_price_quantity_and_total_conflicts_fail(self):
        original=copy.deepcopy(self.result)
        for field,value in [('valorUnitarioHomologado','6'),('quantidadeHomologada','3'),('valorTotalHomologado','12')]:
            self.result.clear();self.result.update(original);self.result[field]=value
            with self.assertRaises(ValueError):self.run_case()

    def test_wrong_supplier_cancelled_result_or_duplicate_is_rejected(self):
        original=copy.deepcopy(self.result)
        for change in ({'niFornecedor':'98765432000188'},{'dataCancelamento':'2026-12-01'}, {'situacaoCompraItemResultadoId':2}):
            self.result.clear();self.result.update(original);self.result.update(change)
            with self.assertRaises(ValueError):self.run_case()
        self.result.clear();self.result.update(original)
        self.records[20][1].append(copy.deepcopy(original))
        with self.assertRaises(ValueError):self.run_case()

    def test_catmat_must_match_the_same_tr_item(self):
        with self.assertRaises(ValueError):self.run_case(text='21 Outra especificação 123456')

    def test_missing_code_and_catalogue_are_accepted(self):
        self.manifest['items'][0].pop('code')
        self.manifest.pop('catalogueDocument')
        result = self.run_case(tr=b'', text='')
        self.assertEqual(result['normalizedRows'][0]['code'], 0)
        self.assertIsNone(result['catalogueDocument'])

    def test_informed_code_requires_catalogue_document(self):
        self.manifest.pop('catalogueDocument')
        with self.assertRaisesRegex(ValueError, 'Documento de catálogo ausente'):
            self.run_case(tr=b'', text='')

    def test_same_pncp_item_can_supply_official_catalogue_code(self):
        self.manifest['items'][0].pop('code')
        self.manifest.pop('catalogueDocument')
        self.records[20][0].update(catalogo={'id':1},catalogoCodigoItem='654321')
        result=self.run_case(tr=b'',text='')
        self.assertEqual(result['normalizedRows'][0]['code'],654321)
        self.assertEqual(result['rawRows'][0]['catalogueCodeSource'],'PNCP/catalogoCodigoItem')
        self.assertIsNone(result['rawRows'][0]['aceitaAdesao'])

    def test_local_catalogue_code_disagreement_is_visible(self):
        self.records[20][0].update(catalogo={'id':1},catalogoCodigoItem='654321')
        with self.assertRaisesRegex(ValueError,'Código divergente'):
            self.run_case()

    def test_live_missing_code_does_not_download_catalogue(self):
        self.manifest['items'][0]['code'] = 0
        self.manifest.pop('catalogueDocument')
        responses = iter([self.permission, *self.records[20]])
        with patch('recover_reviewed_ata.urllib.request.urlopen') as download, patch('recover_reviewed_ata.today',return_value='2026-12-09'):
            download.return_value.__enter__.return_value.read.return_value = ATA
            result = recover_live(self.manifest, lambda *_: next(responses))
        download.assert_called_once_with(self.manifest['ataDocument']['url'], timeout=45)
        self.assertEqual(result['normalizedRows'][0]['code'], 0)

    def test_partial_or_unreviewed_manifest_is_rejected(self):
        self.manifest['reviewedCompleteItemList']=False
        with self.assertRaises(ValueError):self.run_case()
        self.manifest['reviewedCompleteItemList']=True
        self.manifest['items'].append(copy.deepcopy(self.manifest['items'][0]))
        with self.assertRaises(ValueError):self.run_case()

    def test_reviewed_adhesion_requires_cited_page_and_excerpt(self):
        item=self.manifest['items'][0]
        item['acceptsAdhesion']=True
        with self.assertRaisesRegex(ValueError,'Página e trecho'):
            self.run_case()
        item['adhesionEvidence']={'page':2,'excerpt':'Admitida adesão ao item 20.'}
        row,=self.run_case()['rawRows']
        self.assertTrue(row['aceitaAdesao'])
        self.assertEqual(row['adhesionEvidence'],item['adhesionEvidence'])

    def test_reviewed_official_supplier_suffix_truncation_preserves_signed_name(self):
        self.manifest.update(supplierName='Fornecedor LTDA',supplierResultName='Fornecedor LT')
        self.result['nomeRazaoSocialFornecedor']='Fornecedor LT'
        self.assertEqual(self.run_case()['rawRows'][0]['nomeRazaoSocialFornecedor'],'Fornecedor LTDA')
        self.manifest['supplierResultName']='Outro fornecedor LT'
        with self.assertRaisesRegex(ValueError,'Grafia abreviada'):
            self.run_case()

    def test_supplier_name_allows_official_accent_variation_only(self):
        self.manifest['supplierName']='M&A INOVAÇÕES LTDA'
        self.result['nomeRazaoSocialFornecedor']='M&A INOVACOES LTDA'
        self.assertEqual(self.run_case()['normalizedRows'][0]['name'],'M&A INOVAÇÕES LTDA')
        self.result['nomeRazaoSocialFornecedor']='M&A INOVACOES S/A'
        with self.assertRaisesRegex(ValueError,'Razão social divergente'):
            self.run_case()

    def test_current_eligibility_is_required(self):
        original=copy.deepcopy(self.permission)
        for change in ({'cancelado':True},{'possibilidadeAdesao':False},{'dataVigenciaFim':'2025-01-01'}, {'orgaoEntidade':{'esferaId':'N'}}):
            self.permission={**original,**change}
            with self.assertRaises(ValueError):self.run_case()


    def test_live_document_retry_after_is_preserved(self):
        with patch('recover_reviewed_ata.urllib.request.urlopen',side_effect=HTTPError(self.manifest['ataDocument']['url'],429,'rate limited',{'Retry-After':'120'},None)):
            with self.assertRaises(SourceError) as caught:recover_live(self.manifest,lambda *_:self.permission)
        self.assertEqual(caught.exception.code,'http_429')
        self.assertEqual(caught.exception.stage,'document_download')
        self.assertIsNotNone(caught.exception.retry_at)

if __name__=='__main__':unittest.main()
