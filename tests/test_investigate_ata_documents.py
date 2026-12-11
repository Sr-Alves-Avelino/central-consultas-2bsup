import hashlib
import io
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from investigate_ata_documents import investigate

ID='12345678000199-1-000001/2026-000001'
META=dict(numeroControlePNCP=ID,numeroAtaRegistroPreco='1',anoAta=2026,
    unidadeOrgao={'codigoUnidade':'160488'},possibilidadeAdesao=True)
URL='https://pncp.gov.br/pncp-api/v1/orgaos/12345678000199/compras/2026/1/atas/1/arquivos/1'

class InvestigateDocumentTests(unittest.TestCase):
    def test_mismatched_identity_is_explicit_and_never_downloaded(self):
        with tempfile.TemporaryDirectory() as temp,patch('investigate_ata_documents.pncp',return_value={'numeroControlePNCP':'other'}) as fetch:
            row=investigate(ID,Path(temp),threading.Event())
        self.assertEqual(row['errorCode'],'case_identity_mismatch')
        self.assertEqual(row['stage'],'ata_metadata')
        self.assertEqual(fetch.call_count,1)

    def test_official_document_host_is_required(self):
        with tempfile.TemporaryDirectory() as temp,patch('investigate_ata_documents.pncp',side_effect=[META,[{'tipoDocumentoId':11,'url':'https://example.org/file.pdf','sequencialDocumento':1}]]):
            row=investigate(ID,Path(temp),threading.Event())
        self.assertEqual(row['errorCode'],'document_host_invalid')
        self.assertEqual(row['stage'],'document_download')

    def test_document_rate_limit_stops_remaining_cases(self):
        stop=threading.Event()
        with tempfile.TemporaryDirectory() as temp,patch('investigate_ata_documents.pncp',side_effect=[META,[{'tipoDocumentoId':11,'url':URL,'sequencialDocumento':1}]]),patch('investigate_ata_documents.urllib.request.urlopen',side_effect=HTTPError(URL,429,'rate limited',{},None)):
            row=investigate(ID,Path(temp),stop)
            self.assertEqual(row['errorCode'],'http_429')
            self.assertTrue(stop.is_set())
            self.assertEqual(investigate(ID,Path(temp),stop)['status'],'not_attempted_source_retry')

    def test_uppercase_url_from_official_document_list_is_used(self):
        docs = [dict(tipoDocumentoId=11, URL=URL, sequencialDocumento=1)]
        with tempfile.TemporaryDirectory() as temp, patch(
            'investigate_ata_documents.pncp', side_effect=[META, docs]
        ), patch('investigate_ata_documents.urllib.request.urlopen', return_value=io.BytesIO(b'invalid')) as download:
            row = investigate(ID, Path(temp), threading.Event())
        download.assert_called_once_with(URL, timeout=35)
        self.assertEqual(row['errorCode'], 'document_not_pdf')

    def test_missing_or_conflicting_urls_are_distinguished(self):
        for fields, code in (({}, 'document_url_missing'),
                             ({'url': URL, 'URL': URL + '2'}, 'document_url_conflict')):
            with self.subTest(code=code):
                docs = [dict(tipoDocumentoId=11, sequencialDocumento=1, **fields)]
                with tempfile.TemporaryDirectory() as temp, patch(
                    'investigate_ata_documents.pncp', side_effect=[META, docs]
                ), patch('investigate_ata_documents.urllib.request.urlopen') as download:
                    row = investigate(ID, Path(temp), threading.Event())
                self.assertEqual(row['errorCode'], code)
                download.assert_not_called()

    def test_extraction_timeout_preserves_pdf_fingerprint(self):
        pdf = b'%PDF-1.7 test'
        documents = [dict(tipoDocumentoId=11, url=URL, sequencialDocumento=1)]
        with tempfile.TemporaryDirectory() as temp, patch(
            'investigate_ata_documents.pncp', side_effect=[META, documents]
        ), patch('investigate_ata_documents.urllib.request.urlopen', return_value=io.BytesIO(pdf)), patch(
            'investigate_ata_documents.subprocess.run', side_effect=subprocess.TimeoutExpired('pdftotext', 45)
        ):
            row = investigate(ID, Path(temp), threading.Event())
        self.assertEqual(row['errorCode'], 'pdf_text_extraction_timeout')
        self.assertEqual(row['stage'], 'document_text_extraction')
        evidence, = row['documents']
        self.assertEqual(evidence['sha256'], hashlib.sha256(pdf).hexdigest())
        self.assertFalse(evidence['textAccessible'])

if __name__=='__main__':unittest.main()
