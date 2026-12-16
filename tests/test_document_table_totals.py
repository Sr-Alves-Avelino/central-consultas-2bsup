from decimal import Decimal
import unittest

from triage_ata_documents import MAXIMUM_SPLIT_HEADER, document_totals, maximum_split_rows


class DocumentTableTotalsTests(unittest.TestCase):
    def test_alternative_label_only_in_signed_section(self):
        text = (
            '2.1. O preço registrado\n'
            'Valor total registrado nesta Ata R$ 20,00\n'
            '2.2. A listagem do cadastro de reserva\n'
            'Valor Total R$ 999,00\n'
        )
        self.assertEqual(document_totals(text), ['20,00'])
        self.assertEqual(document_totals(text.replace('20,00', '20,00\u200b')), ['20,00'])
        self.assertEqual(document_totals(text.replace('Valor total registrado nesta Ata',
                                                      'Valor global da proposta')), [])

    def test_split_quantity_requires_printed_value_and_exact_arithmetic(self):
        text = (
            '2.1. O preço registrado\n'
            '     Item\n'
            '                                           Marca/                 Quantidade     Valor\n'
            '       do           Descrição                          Unidade                               Valor Total\n'
            '                                           Modelo                  Máxima       Unitário\n'
            '      TR\n'
            '            Material                            R$ 10,00     R$ 20,00\n'
            '     24                                               Unidade        2\n'
            'Valor Total R$ 20,00\n'
            '2.2. A listagem do cadastro de reserva\n'
        )
        self.assertEqual(maximum_split_rows(text, MAXIMUM_SPLIT_HEADER.search(text)),
                         [(1, 24, Decimal(2), Decimal('10.00'), Decimal('20.00'))])
        inconsistent = text.replace('Unidade        2', 'Unidade        3')
        self.assertEqual(maximum_split_rows(inconsistent, MAXIMUM_SPLIT_HEADER.search(inconsistent)), [])
