import {supplierContact} from '../lib/supplier-contacts';

const formatDate = new Intl.DateTimeFormat('pt-BR', {dateStyle: 'short', timeZone: 'UTC'});

export default function SupplierContact({pncp, document}: {pncp: unknown; document: unknown}) {
  const contact = supplierContact(pncp, document);
  if (!contact) return <p>Contato comercial não informado.</p>;

  return <>
    {contact.phone && <p>Telefone comercial <a href={`tel:+55${contact.phone.replace(/\D/g, '')}`}>{contact.phone}</a></p>}
    {contact.email && <p>E-mail comercial <a href={`mailto:${contact.email}`}>{contact.email}</a></p>}
    <p>Conferido em {formatDate.format(new Date(contact.verifiedOn))} na <a href={contact.sourceUrl} target="_blank" rel="noreferrer">ata oficial, página {contact.sourcePage}</a>.</p>
  </>;
}
