import unittest
from unittest.mock import patch

from reload_reviewed_batch_20261215 import verify_stored


class ReviewedBatchVerificationTests(unittest.TestCase):
    def setUp(self):
        self.ident = '12345678000199-1-000001/2026-000001'
        self.stored = [dict(item=7, code=0, price='199.9', document='12345678000199')]
        self.evidence = dict(ataDocument={'sha256': 'verified'}, rawRows=[
            dict(numeroItem=7, codigoItem=0, valorUnitario='199.90',
                 niFornecedor='12345678000199', quantidadeRegistrada='2.0',
                 unidadeMedida='Unidade', aceitaAdesao=True),
        ])
        self.snapshots = {
            'new-ata-item-evidence:' + self.ident: dict(
                pncp=self.ident, source='PNCP/ata documental revisada',
                items=[dict(item=7, document='12345678000199', registeredQuantity='2',
                            unit='Unidade', adhesion=True)]),
            'reviewed-recovery:' + self.ident: self.evidence,
        }

    def verify(self):
        with patch('reload_reviewed_batch_20261215.load',
                   side_effect=lambda client, key: self.snapshots.get(key)):
            return verify_stored(None, self.ident, self.stored, self.evidence)

    def test_equivalent_decimal_and_absent_catalogue_code(self):
        self.assertEqual(self.verify(), dict(pncp=self.ident, verifiedItems=1, itemsWithoutCode=1))

    def test_divergent_or_missing_evidence(self):
        row = self.snapshots['new-ata-item-evidence:' + self.ident]['items'][0]
        for key, divergence in [('registeredQuantity', '9'), ('unit', 'Caixa'), ('adhesion', False)]:
            with self.subTest(key=key):
                prior = row[key]
                row[key] = divergence
                with self.assertRaises(ValueError):
                    self.verify()
                row[key] = prior
        del self.snapshots['reviewed-recovery:' + self.ident]
        with self.assertRaises(ValueError):
            self.verify()

    def test_repeated_item_is_rejected(self):
        self.stored.append(self.stored[0])
        with self.assertRaises(ValueError):
            self.verify()
