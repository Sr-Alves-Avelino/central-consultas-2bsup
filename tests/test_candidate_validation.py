import sys
import unittest
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from triage_ata_documents import candidate_validation, explicit_scope_evidence
from decimal import Decimal


class CandidateValidationTests(unittest.TestCase):
    def setUp(self):
        self.case = dict(status='cross_checked_candidate', documentSHA256='a'*64,
                         documentTotal='20,00',
                         publicationGate=dict(completeSignedItemListConfirmed=True),
                         matchedItems=[dict(item=1, registeredQuantity='2',
                                            unitPrice='10', lineTotal='20',
                                            explicitItemAdhesion=True)])

    def test_valid_evidence_requires_live_validation(self):
        result = candidate_validation(self.case)
        self.assertEqual(result['status'], 'requires_live_publication_validation')
        self.assertEqual(result['remoteWrites'], 0)

    def test_unconfirmed_scope_blocks(self):
        self.case['publicationGate']['completeSignedItemListConfirmed'] = False
        self.assertIn('signed_item_scope_unconfirmed', candidate_validation(self.case)['blockers'])

    def test_unknown_permission_blocks(self):
        self.case['matchedItems'][0]['explicitItemAdhesion'] = None
        self.assertIn('item_adhesion_unconfirmed', candidate_validation(self.case)['blockers'])

    def test_total_mismatch_blocks(self):
        self.case['documentTotal'] = '21,00'
        self.assertIn('document_total_unconfirmed', candidate_validation(self.case)['blockers'])

    def test_duplicate_blocks(self):
        self.case['matchedItems'].append(deepcopy(self.case['matchedItems'][0]))
        self.case['documentTotal'] = '40,00'
        self.assertEqual(candidate_validation(self.case)['status'], 'blocked')

    def test_missing_hash_blocks(self):
        del self.case['documentSHA256']
        self.assertIn('document_fingerprint_missing', candidate_validation(self.case)['blockers'])

    def test_other_status_not_promoted(self):
        self.case['status'] = 'item_table_review_required'
        self.assertIsNone(candidate_validation(self.case))


class ExplicitScopeTests(unittest.TestCase):
    def setUp(self):
        self.structured = [(1, dict(item='00001', permission='Sim'), '12345678000199')]
        self.rows = [(1, 1, Decimal('2'), Decimal('10'), Decimal('20'))]
        self.text = 'TOTAL DA ATA: R$ 20,00'

    def test_reconciled(self):
        self.assertTrue(explicit_scope_evidence(self.structured, self.rows, self.text))

    def test_partial_total(self):
        self.assertFalse(explicit_scope_evidence(self.structured, self.rows, 'TOTAL DA ATA: R$ 30,00'))

    def test_missing_global_total(self):
        self.assertFalse(explicit_scope_evidence(self.structured, self.rows, 'Total: R$ 20,00'))

    def test_duplicate_total(self):
        self.assertFalse(explicit_scope_evidence(self.structured, self.rows, self.text+'\n'+self.text))

    def test_negative_permission(self):
        self.structured[0][1]['permission'] = 'Não'
        self.assertFalse(explicit_scope_evidence(self.structured, self.rows, self.text))

    def test_mismatched_item(self):
        self.structured[0][1]['item'] = '00002'
        self.assertFalse(explicit_scope_evidence(self.structured, self.rows, self.text))
