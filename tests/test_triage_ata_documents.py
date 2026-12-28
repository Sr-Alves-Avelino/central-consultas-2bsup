import json
from unittest.mock import Mock
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

from triage_ata_documents import actions_summary, classify, item_permission_rows, item_rows, pending_cases, review_worklist

IDENT = '11806275000133-1-000068/2026-000002'
PURCHASE = IDENT.rsplit('-', 1)[0]
SUPPLIER = '37429301000145'
TABLE = 'Item  Especificação  Quantidade  Valor Unitário  Valor total\n3    Microondas    40    R$ 550,00    R$ 22.000,00\n'
ADHESION = 'Poderão aderir à ata de registro de preços na condição de não participantes.'


class TriageDocumentTests(unittest.TestCase):
    def test_actions_summary_excludes_unexamined_from_reasons_and_hides_case_details(self):
        cases = [
            dict(pncp=IDENT, status='item_table_review_required', tableIssue='unrecognized_table_cells'),
            dict(pncp=IDENT, status='cross_checked_candidate'),
            dict(pncp=IDENT, status='not_attempted_source_retry'),
        ]
        report = dict(total=4, examined=2, pendingRun=2, reusedDocumentReviews=0,
                      d1RowsRead=4, remoteWrites=0, seconds=2,
                      statuses={case['status']: 1 for case in cases},
                      reviewWorklist=review_worklist(cases))
        summary = actions_summary(report)
        self.assertIn('Atas sem exame nesta rodada: 2', summary)
        self.assertIn('unrecognized_table_cells | — | 1', summary)
        self.assertIn('Candidata com itens cruzados', summary)
        self.assertNotIn('not_attempted_source_retry', summary)
        self.assertNotIn(IDENT, summary)
        self.assertIn('Sem relatório disponível', actions_summary(None))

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

    def test_recent_publication_enters_review_without_changing_historical_window(self):
        path = self.scratch / 'ata.json'
        metadata = json.loads(path.read_text())
        metadata.update(dataPublicacaoPncp='2026-12-10')
        path.write_text(json.dumps(metadata))
        text = 'Casa Mix Ltda. 37.429.301/0001-45\n' + ADHESION + '\f' + TABLE
        self.assertEqual(self.classify(text)['status'], 'outside_scope')
        result = classify(self.report, self.scratch, threading.Event(), {},
                          self.fetch, '2026-12-10', recent=True)
        self.assertEqual(result['status'], 'cross_checked_candidate')
        self.assertEqual(result['item'], 3)

    def test_pending_cases_interleave_and_deduplicate_recent_and_historical_entries(self):
        another = IDENT[:-1] + '4'
        third = IDENT[:-1] + '3'
        client = Mock(spec=['rows'])
        client.rows.side_effect = [
            [{'id': 'federal-recent-retry:' + IDENT}, {'id': 'federal-recent-retry:' + another}],
            [{'id': 'new-ata-retry:' + IDENT}, {'id': 'new-ata-retry:' + third}],
        ]
        self.assertEqual(pending_cases(client), [(IDENT, 'recent'), (another, 'recent'), (third, 'historical')])

    def test_single_alternate_title_uses_same_item_validation(self):
        path = self.scratch / 'ata.json'
        metadata = json.loads(path.read_text())
        metadata.update(numeroAtaRegistroPreco='00553', anoAta=2026)
        path.write_text(json.dumps(metadata))
        title = '  ATA DE REGISTRO DE PREÇOS Nº 552/2026\n'
        content = 'Casa Mix Ltda. 37.429.301/0001-45\n' + ADHESION + '\f' + TABLE
        result = self.classify(title + content)
        self.assertEqual(result['status'], 'cross_checked_candidate')
        self.assertEqual(result['documentAta'], '552/2026')
        self.calls.clear()
        result = self.classify(title + title.replace('552','554') + content)
        self.assertEqual(result['status'], 'document_identity_review_required')
        self.assertFalse(self.calls)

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

    def test_split_description_uses_only_the_next_numbered_line_with_matching_document_total(self):
        table = ('Especificação     Quantidade      Valor unit     Valor total\n'
                 '     Medalha    1000    R$ 5,32    R$ 5.320,00\n'
                 '02     transparente diâmetro 60 mm\n'
                 'TOTAL DA ATA…………    R$ 5.320,00')
        row, = item_rows(table)
        self.assertEqual(row[1:3],(2,1000))
        self.assertEqual(item_rows(table.replace('ATA…………    R$ 5.320,00','ATA…………    R$ 6.000,00')),[])

    def test_four_decimal_prices_preserve_precision(self):
        table = 'Item     Valor unitário    Valor global\n16    Ampola    500    R$ 6,4800    R$ 3.240,0000'
        row, = item_rows(table)
        self.assertEqual(str(row[3]),'6.4800')

    def test_item_permission_column_and_split_supplier_document(self):
        table = ('CNPJ      Fornecedor      Item      Quantidade      Valor      Valor       Aceita\n'
                 '                                                unitário     total       adesão\n'
                 '37.429.301/0001-    Casa Mix Ltda    00003    Microondas    40    550,0000    22.000,00    80    0    Não\n'
                 '45                   de mercadorias')
        _,match,document = item_permission_rows(table)[0]
        self.assertEqual((int(match['item']),document),(3,SUPPLIER))
        self.assertEqual(self.classify(ADHESION+'\f'+table)['status'],'item_permission_review_required')
        self.assertEqual(self.calls,[])

    def test_quantity_after_price_with_split_column_header(self):
        table = ('Valor    QT Total\nTR  Descrição    UF    Unitário   Valor (R$)\n'
                 '37    Alimento    UND   R$ 1,80   15480     R$ 27.864,00')
        row, = item_rows(table)
        self.assertEqual(row[1:3],(37,15480))
        self.assertEqual(str(row[3]),'1.80')

    def test_fragmented_permission_column_reports_each_flag_and_requires_review(self):
        table = ('Quantid     limte Aceit\n'
                 'Qtd.\n'
                 'ade     Valor     adesão    a\n'
                 'Item      Especificação      Valor total    limte\n'
                 'Registra     unitário    informa adesã\n'
                 'adesão\n'
                 'da     da na    o\n'
                 'compra\n'
                 '02    1400    38,93    54.502,00    2800    2800    Sim\n'
                 '06    1400    48,96    68.544,00    2800    2800    Não')
        result = self.classify(ADHESION + '\f' + table)
        self.assertEqual(result['status'], 'item_permission_review_required')
        self.assertEqual(result['itemPermissions'], [
            dict(item=2, itemPage=2, acceptsAdhesion=True, registeredQuantity=1400,
                 unitPrice='38.93', lineTotal='54502.00', homologation='supplier_not_identified'),
            dict(item=6, itemPage=2, acceptsAdhesion=False, registeredQuantity=1400,
                 unitPrice='48.96', lineTotal='68544.00', homologation='supplier_not_identified'),
        ])
        self.assertEqual(self.calls, [])

        self.result.update(numeroItem=2, quantidadeHomologada='1400',
                           valorUnitarioHomologado='38.93', valorTotalHomologado='54502')
        signed = 'FORNECEDOR: CASA MIX LTDA\nCNPJ: 37.429.301/0001-45\n'
        result = self.classify(ADHESION + '\f' + signed + table.replace('68.544,00', '68.544,01'))
        self.assertEqual(result['status'], 'item_permission_review_required')
        self.assertEqual([r['homologation'] for r in result['itemPermissions']],
                         ['matched', 'document_values_inconsistent'])
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.calls[0].endswith('/2/resultados'))

    def test_large_table_reports_value_difference_before_request_limit(self):
        heading = 'Item  Especificação  Quantidade  Valor Unitário  Valor total\n'
        rows = ''.join(f'{n}    Produto    2    R$ 15,00    R$ 30,00\n' for n in range(1, 22))
        result = self.classify(ADHESION + '\n' + heading + rows + 'TOTAL DO FORNECEDOR:    R$ 600,00')
        self.assertEqual(result['tableIssue'], 'unreconciled_document_total')
        self.assertEqual((result['recognizedRows'], result['calculatedTotal'],
                          result['documentTotalDifference']), (21, '630.00', '30.00'))
        self.assertEqual(self.calls, [])
        result = self.classify(ADHESION + '\n' + heading + rows + 'Total:    R$ 630,00')
        self.assertEqual(result['tableIssue'], 'row_limit_exceeded')
        self.assertEqual(self.calls, [])

    def test_total_difference_checks_only_the_unique_coinciding_item(self):
        heading = 'Item  Especificação  Quantidade  Valor Unitário  Valor total\n'
        rows = ('3    Produto    2    R$ 15,00    R$ 30,00\n'
                '4    Produto    2    R$ 20,00    R$ 40,00\n')
        self.fetch = lambda path: self.calls.append(path) or dict(
            numeroItem=3, temResultado=False, situacaoCompraItemNome='Fracassado')
        result = self.classify(ADHESION + '\n' + heading + rows + 'Total:    R$ 40,00')
        self.assertEqual(result['status'], 'item_table_review_required')
        self.assertEqual(result['recognizedRows'], 2)
        self.assertEqual(result['discrepancyItem'], dict(item=3, itemPage=1, status='item_reported',
                                                        hasResult=False, situation='Fracassado'))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.calls[0].endswith('/3'))

    def test_catmat_grid_uses_its_header_on_each_page(self):
        header = 'ITEM  CATMAT   DESCRIÇÃO   UNIDADE   QTD   R$ UNIT   R$ TOTAL\n'
        first = '3     123456   Microondas  UNIDADE    40   R$        R$\n'
        prices = '                                          550,00    22.000,00\n'
        other = '4     123457   Televisor   UNIDADE    20   R$        R$\n'
        table = (header + first + prices + '\f' + '  ' + header + '  ' + other
                 + '  ' + prices.replace('22.000,00', '11.000,00')
                 + '3       ÓRGÃO(S) GERENCIADOR E PARTICIPANTE(S)')
        self.assertEqual([(r[0], r[1], r[2]) for r in item_rows(table)], [(1, 3, 40), (2, 4, 20)])
        self.assertEqual(item_rows(table.replace('11.000,00', '11.001,00')), [])

    def test_direct_grid_ignores_number_at_start_of_description_continuation(self):
        table = ('Ite    Descrição/Especificação     Und   Qtd  Valor   Valor Total\n'
                 ' m                                            Unitário  (R$)\n'
                 '3 Microondas   UND    40    550,00    22.000,00\n'
                 '    150 MM, largura externa\n'
                 '2.2 A listagem do cadastro de reserva consta no anexo.')
        row, = item_rows(table)
        self.assertEqual((row[1], row[2]), (3, 40))
        self.assertEqual(item_rows(table.replace('550,00', '551,00')), [])

    def test_decimal_quantity_in_global_value_table(self):
        table = ('Item  Descrição  Unidade de  Quantidade  Valor Unitário  Valor Global\n'
                 '3    Microondas    UN    40.00    550,0000    22.000,0000')
        row, = item_rows(table)
        self.assertEqual((row[1], row[2], str(row[3])), (3, 40, '550.0000'))
        self.assertEqual(self.classify(ADHESION + '\n' + table)['tableIssue'],
                         'unreconciled_document_total')
        self.assertEqual(self.calls, [])

    def test_split_maximum_table_rejects_wrong_subtotal(self):
        table = ('                        Quantidade  Quantidade  Valor  Valor\n'
                 '     Especificação  Unidade\n'
                 '                        máxima  mínima  Unitário  Total\n'
                 '    3    Microondas    UN    40    -\n'
                 '                                      550,00    22.000,00\n'
                 'TOTAL    R$ 22.000,00\n'
                 '3. ÓRGÃO(S) GERENCIADOR E PARTICIPANTE(S)')
        row, = item_rows(table)
        self.assertEqual((row[1], row[2], str(row[4])), (3, 40, '22000.00'))
        self.assertEqual(item_rows(table.replace('550,00', '551,00')), [])

    def test_grid_links_wrapped_prices_and_quantity(self):
        table = ('Item      Material           Unidade Marca    Qnt\n'
                 '                                                   Unitário    Total\n'
                 '                                                   R$          R$\n'
                 ' 3        Microondas         Und     X        40\n'
                 '                                                   550,00      22.000,00\n'
                 '2.2. Não há listagem de cadastro de reserva.')
        row, = item_rows(table)
        self.assertEqual((row[1], row[2], str(row[3]), str(row[4])), (3, 40, '550.00', '22000.00'))
        self.assertEqual(item_rows(table.replace('40\n', '41\n')), [])

    def test_maximum_and_minimum_are_not_interchanged(self):
        table = ('2.1.\u200bO preço registrado consta na tabela.\n'
                 'CASA MIX LTDA\nCNPJ: 37.429.301/0001-45\n'
                 'Especificação  Unidade  Quantidade  Quantidade  Valor  Prazo garantia ou\n'
                 'X                       Máxima      Mínima      Unitário        validade\n'
                 '03    Microondas    Unidade    40    1    550,00    12 meses\n'
                 '2.2.\u200bA listagem do cadastro de reserva consta no anexo.\n')
        result = self.classify(ADHESION + '\n' + table)
        self.assertEqual(result['status'], 'cross_checked_without_document_total')
        self.assertIsNone(result['documentTotal'])
        self.calls.clear()
        result = self.classify(ADHESION + '\n' + table.replace('40    1', '40    41'))
        self.assertEqual(result['tableIssue'], 'maximum_term_evidence_incomplete')
        self.assertEqual(self.calls, [])

    def test_wrapped_table_pairs_number_and_values_before_reserve(self):
        table = ('2.1. O preço registrado consta na tabela.\n'
                 'CASA MIX LTDA\nCNPJ: 37.429.301/0001-45\n'
                 'Especificação    Unidade de Qtd    Valor unit    Valor total\n'
                 '                  medida    total   R$           R$\n'
                 '        Microondas    Und    40    R$ 550,00 R$ 22.000,00\n'
                 '    3    descrição continua\n'
                 'TOTAL DA ATA……    R$ 22.000,00\n'
                 '2.2. A listagem do cadastro de reserva consta no anexo.\n'
                 '4    Reserva    Und    1    R$ 1,00 R$ 1,00')
        result = self.classify(ADHESION + '\n' + table)
        self.assertEqual((result['status'], result['item'], result['documentTotal']),
                         ('cross_checked_candidate', 3, '22.000,00'))
        for invalid in (
            table.replace('    3    descrição', '    4    segundo número\n    3    descrição'),
            table.replace('Und    40    R$', 'Und    0,40    R$'),
            table.replace('……    R$ 22.000,00', '……    R$ 22.001,00'),
        ):
            self.calls.clear()
            result = self.classify(ADHESION + '\n' + invalid)
            self.assertEqual(result['status'], 'item_table_review_required')
            self.assertEqual(self.calls, [])

    def test_grouped_table_reconciles_split_values_and_excludes_reserve_annex(self):
        table = ('2.1. O preço registrado consta da tabela.\n'
                 'CNPJ: 37.429.301/0001-45 - CASA MIX LTDA\n'
                 'Descrição/identificação  Marca/ Fabricante  Unid  Qtd  Valor  Valor Total\n'
                 '                    unitário\n'
                 '             Modelo/Versão\n'
                 'Microondas    40    R$    R$\n'
                 '                 550,00    22.000,00\n'
                 '\f    3   descrição continua\n'
                 'Valor Total do Fornecedor 22.000,00\n'
                 '2.2. A listagem do cadastro de reserva consta no anexo.\n'
                 '    4   fornecedor reserva')
        result = self.classify(ADHESION + '\n' + table)
        self.assertEqual(result['status'], 'cross_checked_candidate')
        self.assertEqual(result['matchedItems'][0]['itemPage'], 2)
        self.assertEqual(result['matchedItems'][0]['item'], 3)
        self.assertEqual(len(self.calls), 1)
        self.calls.clear()
        result = self.classify(ADHESION + '\n' + table.replace(
            'Fornecedor 22.000,00', 'Fornecedor 23.000,00'))
        self.assertEqual(result['tableIssue'], 'unreconciled_document_total')
        self.assertEqual(self.calls, [])

    def test_worklist_prioritizes_recurring_issues_and_keeps_document_hash(self):
        cases = [
            dict(pncp='c', status='outside_scope'),
            dict(pncp='b', status='item_table_review_required', tableIssue='no_recognized_rows',
                 documents=[dict(sha256='hash')]),
            dict(pncp='a', status='item_table_review_required', tableIssue='no_recognized_rows'),
            dict(pncp='d', status='source_error', errorCode='http_429', stage='document_list', retryAt='tomorrow'),
        ]
        rows = review_worklist(cases)
        self.assertEqual([row['count'] for row in rows], [2, 1])
        self.assertEqual(rows[0]['reason'], 'no_recognized_rows')
        self.assertEqual(rows[0]['cases'], [dict(pncp='a'), dict(pncp='b', documentHashes=['hash'])])
        self.assertEqual(rows[1]['stage'], 'document_list')
        self.assertEqual(rows[1]['cases'][0]['retryAt'], 'tomorrow')

    def test_campus_rows_group_quantities_and_exclude_reserve(self):
        table = ('2.1. O preço registrado consta na tabela.\n'
                 '  FORNECEDOR CASA MIX LTDA\n  CNPJ 37.429.301/0001-45\n'
                 '   VALOR  VALOR\n ITEM  DESCRIÇÃO  UNIDADE  QTD.  CAMPUS\n   UNITÁRIO  TOTAL\n'
                 '   3     Microondas    UNIDADE  15  R$ 550,00    Campus A\n'
                 '\f   3     Microondas    UNIDADE  25  R$ 550,00    Campus B\n'
                 '2.2. A listagem do cadastro de reserva consta no anexo.\n'
                 '   3     Microondas    UNIDADE  50  R$ 550,00    Reserva')
        result = self.classify(ADHESION + '\n' + table)
        self.assertEqual(result['status'], 'locality_table_review_required')
        item, = result['allocationItems']
        self.assertEqual((item['allocationQuantities'], item['itemPages'], item['homologation']),
                         ([15, 25], [1, 2], 'matched'))
        self.calls.clear()
        result = self.classify(ADHESION + '\n' + table.replace('25  R$ 550', '25  R$ 560'))
        self.assertEqual(result['tableIssue'], 'campus_prices_or_item_count')
        self.assertEqual(self.calls, [])

    def test_locality_table_reconciles_separate_allocations(self):
        supplier = 'Fornecedor: CASA MIX LTDA, inscrita no CNPJ sob Nº 37.429.301/0001-45'
        header = 'Item do TR  Especificação  Marca  Unidade  Localidade'
        quantity_column = len(header) + 2
        price_column = quantity_column + 13
        description = '3           Microondas  Marca  Peça  Local A'
        table = (' ' * quantity_column + 'Quantidade\n'
                 + header.ljust(price_column) + 'Valor Unitário\n'
                 + description.ljust(quantity_column) + '15'.ljust(13) + 'R$ 550,00\n'
                 + '     Local B'.ljust(quantity_column) + '25\n')
        reserve = '2.2. A listagem do cadastro de reserva consta no anexo.'
        prefix = ADHESION + '\f' + supplier + '\n'
        result = self.classify(prefix + table + reserve)
        self.assertEqual(result['status'], 'locality_table_review_required')
        self.assertEqual(result['allocationQuantities'], [15, 25])
        self.assertEqual(result['registeredQuantity'], 40)
        self.assertEqual(result['homologation'], 'matched')
        for invalid in (table.replace('25\n', '1O\n'),
                        table + '4           Outro item\n'):
            self.calls.clear()
            result = self.classify(prefix + invalid + reserve)
            self.assertEqual(result['tableIssue'], 'unrecognized_table_cells')
            self.assertEqual(self.calls, [])
        self.calls.clear()
        result = self.classify(prefix + table + '\f' + reserve)
        self.assertEqual(result['tableIssue'], 'table_boundary_unconfirmed')
        self.assertEqual(self.calls, [])

    def test_bare_total_requires_matching_table_and_section(self):
        header = ('                      Marca      Valor\n'
                  'Item  Unid.  Especificações  Quant  Valor Total\n'
                  '                      Modelo     Unitário')
        row = '3    UND Microondas    40    MARCA    R$ 550,00    R$ 22.000,00'
        total = 'TOTAL    R$ 22.000,00'
        section = '3. ÓRGÃO(S) GERENCIADOR E PARTICIPANTE(S)'
        document = 'Casa Mix Ltda. 37.429.301/0001-45\n' + ADHESION + '\n' + header
        table = document + '\f' + row + '\n' + total + '\n' + section
        result = self.classify(table)
        self.assertEqual(result['status'], 'cross_checked_candidate')
        self.assertEqual(result['documentTotal'], '22.000,00')
        for invalid in (table.replace(total, 'TOTAL    R$ 23.000,00'),
                        table.replace(section, ''),
                        table.replace(total, total + '\n' + total)):
            with self.subTest(invalid=invalid):
                self.calls.clear()
                result = self.classify(invalid)
                self.assertEqual(result['tableIssue'], 'unreconciled_document_total')
                self.assertEqual(self.calls, [])

    def test_wrapped_unit_price_header_extracts_rows_for_review(self):
        table = ('                                        Valor\n'
                 'do  Especificação  Marca/Modelo  Unidade  Quantidade\n'
                 '                                        Unitário\n'
                 'TR\n'
                 '1    CABO HDMI 10 METROS    PIX    Peça    187    R$ 37,08\n'
                 '     CABO USB MACHO/MACHO 2\n'
                 '10                          IT BLUE    Peça    95    R$ 10,79\n'
                 '     METROS')
        self.assertEqual([(row[1], row[2], str(row[3])) for row in item_rows(table)],
                         [(1, 187, '37.08'), (10, 95, '10.79')])
        result = self.classify(ADHESION + '\n' + table)
        self.assertEqual(result['recognizedRows'], 2)
        self.assertEqual(result['tableIssue'], 'unreconciled_document_total')
        self.assertEqual(self.calls, [])

    def test_wrapped_unit_price_header_requires_total_even_with_one_recognized_row(self):
        table = ('                    Valor\n'
                 'do  Especificação  Marca/Modelo  Unidade  Quantidade\n'
                 '                    Unitário\n'
                 '3    Microondas    Marca    Peça    40    R$ 550,00')
        result = self.classify(ADHESION + '\n' + table)
        self.assertEqual(result['status'], 'item_table_review_required')
        self.assertEqual(result['recognizedRows'], 1)
        self.assertEqual(self.calls, [])

    def test_wrapped_table_cross_checks_signed_supplier_without_document_total(self):
        prefix = ('2.1. O preço registrado consta na tabela.\n'
                  'Casa Mix Ltda.\nCNPJ: 37.429.301/0001-45\n'
                  '                    Valor\n'
                  'do  Especificação  Marca/Modelo  Unidade  Quantidade\n'
                  '                    Unitário\n'
                  'TR\n'
                  '3    Microondas    Marca    Peça    40    R$ 550,00\n')
        suffix = '\f2.2. A listagem do cadastro de reserva consta no anexo.\n' + ADHESION
        result = self.classify(prefix + suffix)
        self.assertEqual(result['status'], 'cross_checked_without_document_total')
        self.assertEqual(result['item'], 3)
        self.assertIsNone(result['documentTotal'])
        for extra in ('4    Item com preço ilegível\n', 'Outro item    R$ 1,00\n'):
            with self.subTest(extra=extra):
                self.calls.clear()
                result = self.classify(prefix + extra + suffix)
                self.assertEqual(result['status'], 'item_table_review_required')
                self.assertEqual(self.calls, [])
        self.result.update(niFornecedor='59566602000153', nomeRazaoSocialFornecedor='Outro fornecedor')
        result = self.classify(prefix + suffix + '\nOutro fornecedor 59.566.602/0001-53')
        self.assertEqual(result['status'], 'homologation_review_required')

    def test_maximum_column_is_used_instead_of_the_minimum(self):
        table = ('Especificação    Marca    Unidade Quant. Quant.    Valor\n'
                 'Item                                 máxima mínima    unitário\n'
                 '06    Lupa digital    Marca    UND     20       01    R$ 825,00')
        row, = item_rows(table)
        self.assertEqual(row[1:3],(6,20))
        self.assertIsNone(row[4])

    def test_decimal_quantity_at_start_of_row_keeps_decimal_point(self):
        table = ('Preço Unitário       Preço\nITEM    UNID.    QTD.       ESPECIFICAÇÃO\n'
                 '3    UNIDADE    14.0                        7.200,00           100.800,00')
        row, = item_rows(table)
        self.assertEqual(row[1:3],(3,14))
        self.assertEqual(str(row[3]),'7200.00')

    def test_denial_overrides_general_permission(self):
        r = self.classify(ADHESION+'\nNão será admitida a adesão.\f'+TABLE)
        self.assertEqual(r['status'], 'permission_conflict_or_restriction')
        self.assertEqual(self.calls, [])

    def test_link_to_education_ministry_restricts_adhesion(self):
        result = self.classify(
            'Os órgãos e entidades vinculados ao Ministério da Educação que não participaram '
            'do procedimento de IRP poderão aderir à ata de registro de preços na condição '
            'de não participantes.\f' + TABLE)
        self.assertEqual(result['status'], 'permission_conflict_or_restriction')
        self.assertEqual(self.calls, [])

    def test_wrong_supplier_or_value_stays_in_review(self):
        self.result['valorUnitarioHomologado'] = '500'
        r = self.classify('Casa Mix Ltda. 37.429.301/0001-45\n'+ADHESION+'\f'+TABLE)
        self.assertEqual(r['status'], 'homologation_review_required')
