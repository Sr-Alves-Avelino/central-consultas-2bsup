from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pdf_table_geometry import item_values, signed_rows


class PdfGeometryTests(unittest.TestCase):
    def test_wrong_arithmetic_is_rejected(self):
        self.assertIsNone(item_values(['5', 'Item', '3', 'R$ 4,50', 'R$ 12,50']))
        self.assertEqual(item_values(['5', 'Item', '3', 'R$ 4,50', 'R$ 13,50']),
                         (5, Decimal(3), Decimal('4.50'), Decimal('13.50')))

    def test_only_signed_rows_count_and_disagreement_is_rejected(self):
        lines = [
            (20, ['2.1.', 'O preço registrado']),
            (40, ['5', 'Item', '3', 'R$ 4,50', 'R$ 13,50']),
            (60, ['2.2.', 'A listagem do cadastro de reserva']),
            (80, ['7', 'Reserva', '3', 'R$ 4,50', 'R$ 13,50']),
        ]
        fields = 'level\tpage_num\tleft\ttop\twidth\ttext\n'
        tsv = fields + ''.join(
            f'5\t1\t{x * 60}\t{top}\t20\t{word}\n'
            for top, words in lines for x, word in enumerate(words))
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'ata.pdf'
            path.touch()
            with patch('pdf_table_geometry.subprocess.run', return_value=SimpleNamespace(stdout=tsv)):
                with patch('pdf_table_geometry.grid_item_rows', return_value=[]):
                    rows, method = signed_rows(path, Decimal('13.50'))
                    self.assertEqual(method, 'poppler_coordinates')
                    self.assertEqual([row[1] for row in rows], [5])
                conflicting = [(1, 8, Decimal(3), Decimal('4.50'), Decimal('13.50'))]
                with patch('pdf_table_geometry.grid_item_rows', return_value=conflicting):
                    self.assertEqual(signed_rows(path, Decimal('13.50')), ([], None))


class HeaderBlockTests(unittest.TestCase):
    def test_repeated_header_keeps_item_across_page_break(self):
        from pdf_table_geometry import header_item_rows

        def line(y, cells):
            return [(x, y, x + 10, word) for x, word in cells]

        header = [(20, 'Item'), (180, 'Qtd'), (250, 'Unitário'), (325, 'Total')]
        pages = {
            1: line(20, header) + line(50, [(20, '24'), (180, '4')]),
            2: (line(20, header) + line(30, [(250, '5,00'), (325, '20,00')])
                + line(40, [(80, 'Continuação')])
                + line(70, [(20, '30'), (180, '2'), (250, '3,00'), (325, '6,00')])),
        }
        issues = []
        rows = header_item_rows(pages, (1, 0), (2, 90), issues)
        self.assertEqual([(page, item, total) for page, item, _, _, total in rows],
                         [(1, 24, Decimal('20.00')), (2, 30, Decimal('6.00'))])
        self.assertEqual(issues, [])

        pages[1] = [word for word in pages[1] if word[3] != '4']
        self.assertEqual(header_item_rows(pages, (1, 0), (2, 90), issues), [])
        self.assertIn(dict(page=1, item=24, field='quantity', reason='missing_cell'), issues)
