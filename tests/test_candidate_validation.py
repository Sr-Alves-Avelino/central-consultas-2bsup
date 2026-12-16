import sys
import unittest
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from triage_ata_documents import candidate_validation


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
