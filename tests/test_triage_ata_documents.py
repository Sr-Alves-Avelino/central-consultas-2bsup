import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

from triage_ata_documents import classify, item_rows

IDENT = '11806275000133-1-000068/2026-000002'
PURCHASE = IDENT.rsplit('-', 1)[0]
SUPPLIER = '37429301000145'
TABLE = 'Item  Especificação  Quantidade  Valor Unitário  Valor total\n3    Microondas    40    R$ 550,00    R$ 22.000,00\n'
ADHESION = 'Poderão aderir à ata de registro de preços na condição de não participantes.'


class TriageDocumentTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.scratch = Path(temp.name)
        self.report = dict(pncp=IDENT, status='official_document_accessible',
                           documents=[dict(sequence=1, sha256='hash', textAccessible=True)])
        metadata = dict(numeroControlePNCP=IDENT, orgaoEntidade={'esferaId':'F'},
                        possibilidadeAdesao=True, dataPublicacaoPncp='2026-12-04',
                        dataVigenciaInicio='2026-12-07', dataVigenciaFim='2027-12-07')
        (self.scratch/'ata.json').write_text(json.dumps(metadata))
        self.result = dict(numeroItem=3, numeroControlePNCPCompra=PURCHASE,
                           niFornecedor=SUPPLIER, nomeRazaoSocialFornecedor='CASA MIX LTDA',
                           situacaoCompraItemResultadoId=1, quantidadeHomologada='40',
                           valorUnitarioHomologado='550', valorTotalHomologado='22000')
        self.calls = []

    def fetch(self, path):
        self.calls.append(path)
        if path.endswith('/resultados'):
            return [self.result]
        return dict(numeroItem=3, temResultado=True, catalogo={'id':1}, catalogoCodigoItem='402161')

    def classify(self, text):
        (self.scratch/'document-1.txt').write_text(text)
        return classify(self.report, self.scratch, threading.Event(), {}, self.fetch, '2026-12-10')

    def test_matching_item_proposes_review_with_page_and_hash(self):
        r = self.classify('Casa Mix Ltda. 37.429.301/0001-45\n'+ADHESION+'\f'+TABLE)
        self.assertEqual(r['status'], 'cross_checked_candidate')
        self.assertEqual((r['itemPage'], r['adhesionPages'], r['pncpCatalogueCode']), (2, [1], 402161))

    def test_quantity_grouped_in_thousands_and_no_total(self):
        table = 'Item  Descrição  Unid.  Quant. Total  Preço unit.\n1      Computador      Equipamento      1.291      7.905,00\n'
        row, = item_rows(table)
        self.assertEqual(row[1:3], (1, 1291))
        self.assertIsNone(row[4])

    def test_continuation_page_without_header_prevents_single_item_classification(self):
        continuation = '4    Outro item    2    R$ 15,00    R$ 30,00'
        r = self.classify(ADHESION+'\f'+TABLE+'\f'+continuation)
        self.assertEqual(r['status'], 'item_table_review_required')
        self.assertEqual(r['recognizedRows'], 2)
        self.assertFalse(self.calls)

    def test_continuation_with_totals_cross_checks_all_rows(self):
        continuation = '4    Outro item    2    R$ 15,00    R$ 30,00\nTotal:    R$ 22.030,00'
        original = self.fetch
        def fetch(path):
            if '/itens/4' not in path:
                return original(path)
            if path.endswith('/resultados'):
                return [dict(self.result,numeroItem=4,quantidadeHomologada='2',
                             valorUnitarioHomologado='15',valorTotalHomologado='30')]
            return dict(numeroItem=4,temResultado=True)
        self.fetch = fetch
        result = self.classify('Casa Mix Ltda. 37.429.301/0001-45\n'+ADHESION+'\f'+TABLE+'\f'+continuation)
        self.assertEqual(result['status'],'cross_checked_candidate')
        self.assertEqual([(r['item'],r['itemPage']) for r in result['matchedItems']],[(3,2),(4,3)])

    def test_denial_overrides_general_permission(self):
        r = self.classify(ADHESION+'\nNão será admitida a adesão.\f'+TABLE)
        self.assertEqual(r['status'], 'permission_conflict_or_restriction')
        self.assertEqual(self.calls, [])

    def test_wrong_supplier_or_value_stays_in_review(self):
        self.result['valorUnitarioHomologado'] = '500'
        r = self.classify('Casa Mix Ltda. 37.429.301/0001-45\n'+ADHESION+'\f'+TABLE)
        self.assertEqual(r['status'], 'homologation_review_required')
