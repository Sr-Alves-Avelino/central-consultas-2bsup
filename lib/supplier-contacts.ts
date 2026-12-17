type SupplierContact = {
  email?: string;
  phone?: string;
  sourceUrl: string;
  sourcePage: number;
  verifiedOn: string;
};

const reviewedContacts = new Map<string, SupplierContact>([
  ['00394452000103-1-020430/2026-000005:39707683000157', {
    email: 'licitacao@gtmedhospitalar.com.br',
    phone: '(43) 3336-9222',
    sourceUrl: 'https://pncp.gov.br/pncp-api/v1/orgaos/00394452000103/compras/2026/20430/atas/5/arquivos/1',
    sourcePage: 1,
    verifiedOn: '2026-12-17',
  }],
  ['18621825000199-1-000025/2026-000009:02944432000186', {
    email: 'contato@biohnano.com.br',
    sourceUrl: 'https://pncp.gov.br/pncp-api/v1/orgaos/18621825000199/compras/2026/25/atas/9/arquivos/1',
    sourcePage: 1,
    verifiedOn: '2026-12-17',
  }],
]);

export function supplierContact(pncp: unknown, document: unknown): SupplierContact | undefined {
  if (typeof pncp !== 'string' || typeof document !== 'string') return;
  if (!/^(?:\d{14}|\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2})$/.test(document)) return;
  return reviewedContacts.get(pncp + ':' + document.replace(/\D/g, ''));
}
