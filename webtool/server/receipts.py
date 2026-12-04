# -*- coding: utf-8 -*-
"""
Belege zur Abrechnung: Fotos (JPEG, PNG) und PDFs, die der Trainer im
Abrechnungsdialog hochlädt. Der hochgeladene Beleg ersetzt das Original.

Beim Hochladen wird jede Seite zu einem Graustufenbild in Druckauflösung
(150 dpi, A4) -- die Originaldatei wird nicht aufbewahrt. Beim Erzeugen des
PDFs werden die Seiten so weit verkleinert, dass Abrechnung und Belege
zusammen höchstens ``LIMIT`` Bytes haben: erst in guter Qualität, dann
stufenweise kleiner bis etwa 100 dpi. Reicht auch das nicht, lehnt das
Einreichen ab (``TooLarge``).

Ghostscript bettet die Schriften der Abrechnung kompakt ein (pdfLaTeX allein
bringt sie auf fast 300 kB) und macht PDF-Belege zu Bildern; Pillow dreht,
verkleinert und beschriftet die Seiten.
"""
import base64
import datetime
import io
import logging
import os
import shutil
import subprocess
import tempfile

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from server.models import ClaimReceipt, ClaimReceiptPage

logger = logging.getLogger(__name__)

#: Höchstgröße des fertigen PDFs (Abrechnung und Belege).
LIMIT = 300_000
#: Was man für die Abrechnung selbst einplant, für die Anzeige im Dialog.
CLAIM_ESTIMATE = 40_000
#: Größte Datei, die angenommen wird -- Handyfotos haben ein paar MB.
MAX_UPLOAD = 15 * 1024 * 1024
MAX_PDF_PAGES = 6
MAX_RECEIPTS = 10
#: Aufbewahrung von Belegen, die keine Abrechnung verwendet.
ORPHAN_DAYS = 3

#: Druckauflösung der gespeicherten Seiten; A4 bei 150 dpi.
BASE_DPI = 150
MAX_SIDE = 1754
#: Stufen beim Verkleinern: Anteil der Auflösung und JPEG-Qualität (letzte ~100 dpi).
LEVELS = ((1.0, 60), (0.85, 50), (0.75, 42), (0.67, 35))
TIMEOUT = 60

TOO_LARGE = ('Die Belege passen nicht in die {} kB, die das PDF haben darf -- auch nicht stark verkleinert. '
             'Bitte weniger oder kleinere Belege hochladen (z. B. nur die Seiten mit den Beträgen).')


class TooLarge(Exception):
    pass


def ghostscript():
    return shutil.which('gs')


# --- Hochladen ------------------------------------------------------------------

def to_page(image):
    """Ein Bild als gespeicherte Seite: aufrecht, Graustufen, höchstens A4 bei 150 dpi."""
    from PIL import ImageOps

    image = ImageOps.exif_transpose(image)
    image = image.convert('L')
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    return image


def jpeg(image, quality, scale=1.0):
    from PIL import Image

    if scale != 1.0:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                             Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=quality, optimize=True)
    return out.getvalue()


def pdf_pages(data):
    """Die Seiten eines PDF-Belegs als Bilder, gerendert von Ghostscript."""
    from PIL import Image

    gs = ghostscript()
    if gs is None:
        raise ValidationError({'file': 'PDF-Belege gehen gerade nicht (Ghostscript fehlt auf dem Server). '
                                       'Bitte als Foto hochladen.'})
    with tempfile.TemporaryDirectory() as tempdir:
        source = os.path.join(tempdir, 'in.pdf')
        with open(source, 'wb') as f:
            f.write(data)
        try:
            subprocess.run(
                [gs, '-q', '-dSAFER', '-dBATCH', '-dNOPAUSE', '-sDEVICE=pnggray', f'-r{BASE_DPI}',
                 '-dFirstPage=1', f'-dLastPage={MAX_PDF_PAGES}', '-o', os.path.join(tempdir, 'page-%02d.png'), source],
                check=True, timeout=TIMEOUT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise ValidationError({'file': 'Das PDF ließ sich nicht lesen. Bitte als Foto hochladen.'})
        pages = []
        for name in sorted(n for n in os.listdir(tempdir) if n.startswith('page-')):
            with Image.open(os.path.join(tempdir, name)) as image:
                image.load()
                pages.append(image.copy())
        if not pages:
            raise ValidationError({'file': 'Das PDF hat keine Seiten.'})
        return pages


def image_pages(data):
    from PIL import Image, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(data))
        if image.format not in ('JPEG', 'PNG'):
            raise ValidationError({'file': 'Bitte ein Foto (JPG, PNG) oder ein PDF hochladen.'})
        image.load()
        return [image]
    except (UnidentifiedImageError, OSError):
        raise ValidationError({'file': 'Bitte ein Foto (JPG, PNG) oder ein PDF hochladen.'})


def thumbnail(image):
    small = image.copy()
    small.thumbnail((240, 240))
    return jpeg(small, 70)


def data_url(data):
    return 'data:image/jpeg;base64,' + base64.b64encode(bytes(data)).decode('ascii')


def as_json(receipt):
    return dict(id=receipt.pk, label=receipt.label, filename=receipt.filename,
                pages=receipt.pages.count(), size=receipt.size, thumb=data_url(receipt.thumb))


def remove_orphans():
    """Belege, die keine Abrechnung verwendet, nach ein paar Tagen löschen."""
    old = timezone.now() - datetime.timedelta(days=ORPHAN_DAYS)
    ClaimReceipt.objects.filter(created__lt=old, submissions__isnull=True).delete()


def upload(request):
    """POST /api/frontend/claims/receipts/ (multipart: file, label)."""
    upload = request.FILES.get('file')
    if upload is None:
        raise ValidationError({'file': 'Bitte eine Datei auswählen.'})
    if upload.size > MAX_UPLOAD:
        raise ValidationError({'file': f'Die Datei ist zu groß (höchstens {MAX_UPLOAD // (1024 * 1024)} MB).'})
    data = upload.read()
    pages = pdf_pages(data) if data[:5] == b'%PDF-' else image_pages(data)
    pages = [to_page(p) for p in pages]

    remove_orphans()
    with transaction.atomic():
        receipt = ClaimReceipt.objects.create(
            user=request.user,
            label=(request.data.get('label') or '').strip()[:80],
            filename=os.path.basename(upload.name or '')[:120],
            size=sum(len(jpeg(p, LEVELS[0][1])) for p in pages),
            thumb=thumbnail(pages[0]),
        )
        for number, page in enumerate(pages, start=1):
            ClaimReceiptPage.objects.create(receipt=receipt, number=number, image=jpeg(page, 88),
                                            width=page.width, height=page.height)
    return as_json(receipt)


def owned(user, ids):
    """Die Belege zu den Ids, in dieser Reihenfolge -- nur eigene."""
    ids = list(dict.fromkeys(ids or []))
    if len(ids) > MAX_RECEIPTS:
        raise ValidationError({'receipts': f'Höchstens {MAX_RECEIPTS} Belege.'})
    found = {r.pk: r for r in ClaimReceipt.objects.filter(pk__in=ids, user=user).prefetch_related('pages')}
    if len(found) != len(ids):
        raise ValidationError({'receipts': 'Ein Beleg fehlt oder gehört nicht dir. Bitte neu hochladen.'})
    return [found[i] for i in ids]


# --- Zusammenfügen ---------------------------------------------------------------

def caption(image, text):
    """Ein schmaler Streifen über der Seite: "Beleg 2: Hütte (Seite 1/2)"."""
    from PIL import Image, ImageDraw, ImageFont

    size = max(14, image.width // 60)
    bar = size * 2
    out = Image.new('L', (image.width, image.height + bar), 255)
    out.paste(image, (0, bar))
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:  # Pillow ohne FreeType
        font = ImageFont.load_default()
    draw.text((size // 2, size // 2), text, fill=0, font=font)
    return out


def receipts_pdf(receipts, scale, quality):
    """Die Belege als PDF, eine Seite je Bild; die JPEGs gehen unverändert hinein."""
    from PIL import Image

    images = []
    for index, receipt in enumerate(receipts, start=1):
        pages = list(receipt.pages.all())
        for page in pages:
            with Image.open(io.BytesIO(bytes(page.image))) as source:
                source.load()
                text = f'Beleg {index}' + (f': {receipt.label}' if receipt.label else '')
                if len(pages) > 1:
                    text += f' (Seite {page.number}/{len(pages)})'
                images.append(Image.open(io.BytesIO(jpeg(caption(source, text), quality, scale))))
    out = io.BytesIO()
    # quality='keep': sonst kodiert Pillow die JPEGs mit Qualität 75 neu, bis zu 45 % größer.
    images[0].save(out, 'PDF', save_all=True, append_images=images[1:], resolution=BASE_DPI * scale,
                   quality='keep')
    return out.getvalue()


def run_gs(inputs, tempdir):
    """Fügt PDFs zusammen und bettet die Schriften kompakt ein; die JPEGs bleiben, wie sie sind."""
    paths = []
    for number, data in enumerate(inputs):
        path = os.path.join(tempdir, f'in-{number}.pdf')
        with open(path, 'wb') as f:
            f.write(data)
        paths.append(path)
    target = os.path.join(tempdir, 'out.pdf')
    subprocess.run(
        [ghostscript(), '-q', '-dSAFER', '-dBATCH', '-dNOPAUSE', '-sDEVICE=pdfwrite', '-dCompatibilityLevel=1.5',
         '-dPassThroughJPEGImages=true', '-dDownsampleGrayImages=false', '-dAutoFilterGrayImages=false',
         '-dGrayImageFilter=/DCTEncode', '-o', target, *paths],
        check=True, timeout=TIMEOUT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    with open(target, 'rb') as f:
        return f.read()


def finish(claim_pdf, receipts=(), strict=False):
    """
    Das fertige PDF: die Abrechnung mit kompakten Schriften, dahinter die Belege,
    zusammen höchstens LIMIT Bytes. Mit ``strict`` (Einreichen) wird abgelehnt,
    was nicht passt; sonst (PDF zum Ausdrucken) kommt die kleinste Stufe.
    Ohne Ghostscript bleibt die Abrechnung, wie pdfLaTeX sie liefert.
    """
    if ghostscript() is None:
        if receipts:
            raise ValidationError({'receipts': 'Belege gehen gerade nicht (Ghostscript fehlt auf dem Server).'})
        logger.warning('Ghostscript fehlt: Abrechnung ohne kompakte Schriften')
        return claim_pdf
    with tempfile.TemporaryDirectory() as tempdir:
        try:
            if not receipts:
                return run_gs([claim_pdf], tempdir)
            result = None
            for scale, quality in LEVELS:
                result = run_gs([claim_pdf, receipts_pdf(receipts, scale, quality)], tempdir)
                if len(result) <= LIMIT:
                    return result
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            logger.exception('Ghostscript ist an der Abrechnung gescheitert')
            if receipts:
                raise ValidationError({'receipts': 'Die Belege ließen sich nicht ins PDF bringen.'})
            return claim_pdf
    if strict:
        raise TooLarge(TOO_LARGE.format(LIMIT // 1000))
    return result
