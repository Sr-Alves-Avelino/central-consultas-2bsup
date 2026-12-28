import unittest
from unittest.mock import Mock

from preview_reviewed_batch import compare, preview
from refresh_own import SourceError


class ReviewedBatchTests(unittest.TestCase):
    def setUp(self):
        self.ident = '18621825000199-1-000025/2026-000009'
        self.row = dict(numeroItem=4, niFornecedor='02944432000186', codigoItem=0,
                        aceitaAdesao=True, valorUnitario='5460.00', quantidadeRegistrada='3', unidadeMedida='Unidade')
        self.evidence = dict(pncp=self.ident, publication='2026-11-10', rawRows=[self.row])
        self.db = Mock(spec=['rows'])

    def test_only_new_identity_is_a_candidate_and_existing_code_is_preserved(self):
        self.db.rows.return_value = []
        result = compare(self.db, self.evidence)
        self.assertEqual(result['status'], 'candidate_for_inclusion')
        self.assertTrue(result['items'][0]['withoutCode'])
        self.db.rows.return_value = [dict(item=4, document=self.row['niFornecedor'],
                                          code=123, price=5460)]
        result = compare(self.db, self.evidence)
        self.assertEqual(result['status'], 'already_in_catalogue')
        self.assertFalse(result['items'][0]['withoutCode'])

    def test_different_supplier_or_positive_code_goes_to_review(self):
        self.db.rows.return_value = [dict(item=4, document='39707683000157', code=123, price=5460)]
        result = compare(self.db, self.evidence)
        self.assertEqual(result['status'], 'divergence_requires_review')
        self.assertIn('supplier_differs', result['items'][0]['issues'])
        self.db.rows.return_value[0]['document'] = self.row['niFornecedor']
        self.row['codigoItem'] = 321
        result = compare(self.db, self.evidence)
        self.assertIn('catalogue_code_differs', result['items'][0]['issues'])

    def test_preview_uses_same_adhesion_rule_as_collector(self):
        self.row['aceitaAdesao'] = None
        self.evidence['rawRows'].extend([
            {**self.row, 'numeroItem': 5, 'aceitaAdesao': True},
            {**self.row, 'numeroItem': 6, 'aceitaAdesao': False},
        ])
        self.db.rows.return_value = []
        result = compare(self.db, self.evidence)
        self.assertEqual(result['status'], 'candidate_for_inclusion')
        self.assertEqual([(row['item'], row['adhesionInferred']) for row in result['items']],
                         [(4, True), (5, False)])

    def test_source_backoff_stops_before_next_ata(self):
        recover = Mock(side_effect=SourceError('HTTP 429', code='http_429'))
        result = list(preview(self.db, [dict(pncp=self.ident), dict(pncp='other')], recover))
        self.assertEqual([row['status'] for row in result], ['source_error'])
        recover.assert_called_once()
        self.db.rows.assert_not_called()

    def test_duplicate_manifest_rejected_before_fetch(self):
        recover = Mock()
        with self.assertRaises(ValueError):
            list(preview(self.db, [dict(pncp=self.ident)] * 2, recover))
        recover.assert_not_called()

    def test_unconfirmed_adhesion_or_publication_blocks_before_d1(self):
        self.row['aceitaAdesao'] = None
        self.assertEqual(compare(self.db, self.evidence)['status'], 'adhesion_unconfirmed')
        self.evidence['publication'] = '2026-12-10'
        self.assertEqual(compare(self.db, self.evidence)['status'], 'outside_publication_window')
        self.db.rows.assert_not_called()
