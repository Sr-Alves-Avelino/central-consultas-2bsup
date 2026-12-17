import assert from 'node:assert/strict';
import {supplierContact} from '../lib/supplier-contacts.ts';

const gtmedAta = '00394452000103-1-020430/2026-000005';
const biohnanoAta = '18621825000199-1-000025/2026-000009';
const gtmed = supplierContact(gtmedAta, '39707683000157');
assert.equal(gtmed?.phone, '(43) 3336-9222');
assert.equal(gtmed?.email, 'licitacao@gtmedhospitalar.com.br');
assert.match(gtmed.sourceUrl, /^https:\/\/pncp\.gov\.br\//);
assert.deepEqual(supplierContact(gtmedAta, '39.707.683/0001-57'), gtmed);
assert.equal(supplierContact(gtmedAta, '39707683000238'), undefined);
assert.equal(supplierContact(biohnanoAta, '39707683000157'), undefined);
assert.equal(supplierContact(gtmedAta, '12345678901'), undefined);
assert.equal(supplierContact(gtmedAta, undefined), undefined);
const biohnano = supplierContact(biohnanoAta, '02944432000186');
assert.equal(biohnano?.email, 'contato@biohnano.com.br');
assert.equal(biohnano.phone, undefined);
