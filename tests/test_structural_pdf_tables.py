import sys
import unittest
from pathlib import Path
from decimal import Decimal
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from structural_pdf_tables import parse_table, columns

class StructuralTableTests(unittest.TestCase):
    def test_reordered_columns(self):
        table = [['Valor total','Item','Quantidade','Valor unitário'],
                 ['20,00','1','2','10,00']]
        self.assertEqual(parse_table(table, 1), [(1,1,Decimal(2),Decimal(10),Decimal(20))])

    def test_bad_total(self):
        self.assertEqual(parse_table([['Item','Qtd.','Valor unitário','Valor total'],
                                     ['1','2','10,00','21,00']],1), [])

    def test_ambiguous_quantity(self):
        self.assertIsNone(columns(['Item','Quantidade mínima','Quantidade máxima','Valor unitário','Valor total']))

    def test_repeated_header(self):
        h=['Item','Qtd.','Valor unitário','Valor total']
        self.assertEqual(len(parse_table([h,['1','2','10,00','20,00'],h,['2','3','10,00','30,00']],1)),2)

    def test_fragmented_numeric_fields(self):
        h=['Item','Qtd.','Valor unitário','Valor total']
        self.assertEqual(parse_table([h,['1','2','',''],['','','10,00',''],['','','','20,00']],1),
                         [(1,1,Decimal(2),Decimal(10),Decimal(20))])

    def test_conflicting_fragment(self):
        h=['Item','Qtd.','Valor unitário','Valor total']
        self.assertEqual(parse_table([h,['1','2','',''],['','3','10,00','20,00']],1), [])

    def test_incomplete_item_before_next(self):
        h=['Item','Qtd.','Valor unitário','Valor total']
        self.assertEqual(parse_table([h,['1','2','',''],['2','3','10,00','30,00']],1), [])

    def test_inherited_header(self):
        h=['Item','Qtd.','Valor unitário','Valor total']
        self.assertEqual(parse_table([['2','3','10,00','30,00']],2,columns(h)),
                         [(2,2,Decimal(3),Decimal(10),Decimal(30))])

    def test_no_header_without_inheritance(self):
        self.assertEqual(parse_table([['2','3','10,00','30,00']],2), [])
