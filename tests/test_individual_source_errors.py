import json
import unittest
from unittest.mock import patch
from refresh_own import SourceError
from refresh_federal import prepare_ata
from source_recovery import registry_sphere, retry_details
from inspect_pending_atas import ReadOnly, shape, simulate_new_ata
import test_refresh_federal as fixtures
from test_refresh_federal import ID, ATA, page


class IndividualSourceErrorsTests(unittest.TestCase):
    setUp=fixtures.FederalRefreshTests.setUp
    tearDown=fixtures.FederalRefreshTests.tearDown
    fetch=fixtures.FederalRefreshTests.fetch
    compras=fixtures.FederalRefreshTests.compras
    initialize=fixtures.FederalRefreshTests.initialize
    def test_n_is_an_official_nonfederal_code_and_does_not_retry_registry(self):
        self.initialize()
        self.permission['orgaoEntidade']={'esferaId':'N'}
        with patch('refresh_federal.registry_sphere') as registry:
            writes,delta,_=prepare_ata(self.client,ID,self.fetch,self.compras)
        registry.assert_not_called()
        self.assertEqual(delta,0)
        self.client.batch(writes)
        self.assertEqual(self.client.rows('SELECT eligible FROM federal_ata_checks')[0]['eligible'],0)
        self.assertEqual(registry_sphere('12345678000199',lambda *_:page([dict(cnpjCpfOrgao='12345678000199',esfera='N')])),'N')

    def test_definite_exclusion_does_not_require_sphere_or_compras(self):
        self.initialize()
        for update in ({'possibilidadeAdesao':False},{'cancelado':True},
                       {'dataVigenciaInicio':'2024-01-01','dataVigenciaFim':'2025-01-01'}):
            permission={**self.permission,**update,'orgaoEntidade':{}}
            calls=[]
            def fetch(path,params=None):
                calls.append(path)
                return permission
            with patch('refresh_federal.registry_sphere') as registry:
                _,delta,_=prepare_ata(self.client,ID,fetch,lambda *_:self.fail('Ineligible ata must not request items'))
            registry.assert_not_called()
            self.assertEqual(len(calls),1)
            self.assertEqual(delta,0)

    def test_unknown_sphere_reports_field_presence_and_is_still_pending(self):
        self.initialize();self.permission['orgaoEntidade']={}
        with self.assertRaises(SourceError) as caught:
            prepare_ata(self.client,ID,self.fetch,self.compras)
        error=caught.exception
        self.assertEqual(error.code,'sphere_unresolved')
        self.assertFalse(error.details['ataHasSphere'])
        self.assertIn('purchaseHasSphere',error.details)
        self.assertEqual(retry_details(error)['errorCode'],'sphere_unresolved')

    def test_no_matching_metadata_is_different_from_invalid_manager(self):
        self.initialize()
        for manager,code in [('160488','compras_ata_not_found'),('1','compras_ata_empty_invalid_uasg')]:
            self.permission['unidadeOrgao']={'codigoUnidade':manager}
            with self.assertRaises(SourceError) as caught:
                prepare_ata(self.client,ID,self.fetch,lambda *_:page([]))
            self.assertEqual(caught.exception.code,code)
            self.assertEqual(caught.exception.stage,'compras_ata')
            self.assertIn('endpoint',caught.exception.details)

    def test_multiple_metadata_and_partial_page_have_specific_codes(self):
        self.initialize()
        for response,code in [(page([ATA,ATA]),'compras_ata_ambiguous'),
                              ({**page([ATA]),'totalRegistros':2,'totalPaginas':2},'compras_ata_partial_page')]:
            with self.assertRaises(SourceError) as caught:
                prepare_ata(self.client,ID,self.fetch,lambda *_:response)
            self.assertEqual(caught.exception.code,code)

    def test_transport_preserves_retry_after_and_endpoint(self):
        self.initialize()
        deadline='2027-01-01T00:00:00+00:00'
        def source(*_):raise SourceError('PNCP respondeu HTTP 429.',deadline)
        with self.assertRaises(SourceError) as caught:prepare_ata(self.client,ID,source,self.compras)
        details=retry_details(caught.exception)
        self.assertEqual(details['retryAt'],deadline)
        self.assertEqual(details['stage'],'pncp_request')
        self.assertIn('endpoint',details['details'])

    def test_reviewed_denial_keeps_existing_items_and_prevents_arp_lookup(self):
        self.initialize()
        self.client.batch(prepare_ata(self.client,ID,self.fetch,self.compras)[0])
        review={'section':'4.1','page':2}
        with patch.dict('refresh_federal.ADHESION_CONFLICTS',{ID:review}):
            with self.assertRaises(SourceError) as caught:
                prepare_ata(self.client,ID,self.fetch,lambda *_:self.fail('Conflict must stop ARP lookup'))
        self.assertEqual(caught.exception.code,'adhesion_document_conflict')
        self.assertEqual(caught.exception.details['review'],review)
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],2)

    def test_prepared_sql_simulation_uses_only_disposable_sqlite(self):
        self.initialize()
        writes,delta,_=prepare_ata(self.client,ID,self.fetch,self.compras)
        result=simulate_new_ata(ID,writes,delta)
        self.assertEqual(result['items'],2)
        self.assertEqual(result['duplicateItems'],0)
        self.assertTrue(result['itemRowsStableOnReplay'])
        self.assertEqual(self.client.rows('SELECT count(*) n FROM items')[0]['n'],0)

    def test_inspection_cannot_apply_writes_or_expose_supplier_payload(self):
        with self.assertRaises(ValueError):ReadOnly(self.client).rows('DELETE FROM atas')
        response=shape(page([dict(numeroControlePncpAta=ID,niFornecedor='PRIVATE',descricaoItem='SECRET',valorUnitario='99.99')]),ID)
        rendered=json.dumps(response)
        for value in ('PRIVATE','SECRET','99.99'):self.assertNotIn(value,rendered)
        self.assertEqual(response['matchingIdentity'],1)


if __name__=='__main__':unittest.main()
