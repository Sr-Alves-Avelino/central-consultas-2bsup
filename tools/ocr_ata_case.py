"""OCR one already downloaded ata PDF; original signed bytes remain untouched.

OCR text is a reading aid. Never publish prices or quantities without visual
review and comparison with official structured item results.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def extract_scanned_pdf(pdf,destination,language='eng',max_pages=60):
    pdf=Path(pdf);destination=Path(destination)
    if not pdf.read_bytes().startswith(b'%PDF'):raise ValueError('O arquivo de origem não é PDF.')
    info=subprocess.run(['pdfinfo',str(pdf)],check=True,capture_output=True,text=True,timeout=30).stdout
    match=re.search(r'^Pages:\s+(\d+)',info,re.M)
    if not match or not 1<=int(match[1])<=max_pages:
        raise ValueError('Número de páginas ausente ou acima do limite de OCR individual.')
    pages=int(match[1]);destination.mkdir(parents=True,exist_ok=True)
    subprocess.run(['pdftoppm','-r','180','-png',str(pdf),str(destination/'page')],check=True,capture_output=True,timeout=180)
    images=sorted(destination.glob('page-*.png'))
    if len(images)!=pages:raise ValueError('Renderização incompleta; OCR não pode ser considerado integral.')
    env=dict(os.environ,OMP_THREAD_LIMIT='1');texts=[]
    for image in images:
        target=image.with_suffix('')
        subprocess.run(['tesseract',str(image),str(target),'-l',language,'--psm','3'],env=env,check=True,capture_output=True,timeout=90)
        texts.append(target.with_suffix('.txt').read_text())
    combined='\n\f\n'.join(texts);(destination/'document-ocr.txt').write_text(combined)
    return dict(status='official_document_accessible_with_ocr',pages=pages,ocrCharacters=len(combined),
        ocrLanguage=language,manualCommercialReviewRequired=True,originalPdfUnchanged=True,
        sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),remoteWrites=0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf',required=True,type=Path)
    parser.add_argument('--destination',required=True,type=Path)
    parser.add_argument('--language',default='eng')
    args=parser.parse_args();result=extract_scanned_pdf(args.pdf,args.destination,args.language)
    (args.destination/'ocr-result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)

if __name__=='__main__':main()
