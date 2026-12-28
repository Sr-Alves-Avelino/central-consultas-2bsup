import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from check_arp_repository import fingerprint


class ArpRepositoryTests(unittest.TestCase):
    def test_order_is_ignored_but_changes_and_duplicates_are_detected(self):
        header = 'numero_controle_pncp_ata;data_assinatura;data_hora_atualizacao\n'
        first = 'ata-a;2026-10-20;2026-09-04\n'
        second = 'ata-b;2026-10-18;2026-09-01\n'
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / 'atas.zip'

            def digest(*rows):
                with ZipFile(archive, 'w') as zipped:
                    zipped.writestr('atas.csv', header + ''.join(rows))
                return fingerprint(archive, 'atas.csv')

            original = digest(first, second)
            self.assertEqual(original, digest(second, first))
            self.assertNotEqual(original['sha256'], digest(first, second, second)['sha256'])
            self.assertNotEqual(original['sha256'], digest(first, second.replace('ata-b', 'ata-c'))['sha256'])
            self.assertEqual(original['latestSignature'], '2026-10-20')
            with self.assertRaises(ValueError):
                digest()
