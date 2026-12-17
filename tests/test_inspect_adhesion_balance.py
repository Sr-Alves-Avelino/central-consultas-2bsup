import unittest

from inspect_adhesion_balance import inspect_balance


class AdhesionBalanceTests(unittest.TestCase):
    def inspect(self, *rows):
        def fetch(_, params):
            return dict(resultado=list(rows), totalRegistros=len(rows), totalPaginas=int(bool(rows)),
                        numeroPagina=params['pagina'])

        return inspect_balance('87/2026', '160416', 17, '160416', '39707683000157', fetch=fetch)

    def test_zero_requires_a_unique_exact_match(self):
        row = dict(numeroAta='00087/2026', unidadeGerenciadora='160416', numeroItem='00017',
                   codigoUnidade='160416', fornecedor='39.707.683/0001-57 - Empresa',
                   aceitaAdesao=True, saldoAdesoes=0)
        self.assertEqual(self.inspect(row)['adhesionBalance'], '0')
        self.assertEqual(self.inspect()['status'], 'no_matching_unit')
        self.assertEqual(self.inspect(dict(row, codigoUnidade='160417'))['status'], 'no_matching_unit')
        self.assertEqual(self.inspect(dict(row, numeroAta='87/2025'))['status'], 'no_matching_unit')
        self.assertEqual(self.inspect(dict(row, saldoAdesoes=None))['status'], 'balance_unconfirmed')
        self.assertEqual(self.inspect(row, dict(row, saldoAdesoes=10))['status'], 'ambiguous_unit')
