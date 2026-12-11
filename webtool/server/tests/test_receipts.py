# -*- coding: utf-8 -*-
"""
Belege zur Abrechnung (server/receipts.py): Hochladen, Eigentum, Pflicht beim
Einreichen und die 300 kB des fertigen PDFs.
"""
import datetime
import io
import os
import random
import re
import shutil

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from server import receipts
from server.models import ClaimReceipt, ClaimSubmission
from server.tests.test_claims import claim_enabled, client_for, make_guide, tour  # noqa: F401 (Fixtures)
from server.tests.test_submissions import CLAIMS, body, confirm, fake_pdf, submit_url  # noqa: F401

pytestmark = pytest.mark.django_db

RECEIPTS = f'{CLAIMS}receipts/'
needs_gs = pytest.mark.skipif(shutil.which('gs') is None, reason='needs Ghostscript')


def photo(width=1200, height=1600, noise=False, fmt='JPEG', mode='RGB'):
    """Ein Foto; mit ``noise`` eines, das sich kaum komprimieren lässt."""
    from PIL import Image, ImageDraw

    if noise:
        image = Image.frombytes('L', (width, height), random.Random(1).randbytes(width * height)).convert(mode)
    else:
        image = Image.new(mode, (width, height), 'white')
        draw = ImageDraw.Draw(image)
        for y in range(100, height - 100, 60):
            draw.text((80, y), 'Hütte Übernachtung 38,50 EUR', fill='black')
    out = io.BytesIO()
    image.save(out, fmt)
    return out.getvalue()


def pdf_file(pages=2):
    from PIL import Image

    images = [Image.new('RGB', (620, 877), 'white') for _ in range(pages)]
    out = io.BytesIO()
    images[0].save(out, 'PDF', save_all=True, append_images=images[1:])
    return out.getvalue()


def upload(guide, data, name='beleg.jpg', label='Hütte'):
    return client_for(guide).post(
        RECEIPTS, {'file': SimpleUploadedFile(name, data), 'label': label}, format='multipart')


def uploaded(guide, **kwargs):
    response = upload(guide, photo(**kwargs))
    assert response.status_code == 201, response.content
    return response.json()['id']


# --- Hochladen ------------------------------------------------------------------------

def test_a_photo_becomes_a_gray_page_in_print_resolution(tour):
    response = upload(tour.guide, photo(3000, 4000))

    assert response.status_code == 201, response.content
    result = response.json()
    assert result['label'] == 'Hütte' and result['filename'] == 'beleg.jpg' and result['pages'] == 1
    assert result['thumb'].startswith('data:image/jpeg;base64,')
    assert 0 < result['size'] < receipts.LIMIT
    page = ClaimReceipt.objects.get(pk=result['id']).pages.get()
    assert max(page.width, page.height) == receipts.MAX_SIDE

    from PIL import Image
    assert Image.open(io.BytesIO(bytes(page.image))).mode == 'L'


def test_png_is_taken_too(tour):
    assert upload(tour.guide, photo(fmt='PNG'), name='beleg.png').status_code == 201


@needs_gs
def test_a_pdf_becomes_one_page_each(tour):
    response = upload(tour.guide, pdf_file(3), name='rechnung.pdf')

    assert response.status_code == 201, response.content
    assert response.json()['pages'] == 3


def test_other_files_are_refused(tour):
    response = upload(tour.guide, b'GIF89a nicht erlaubt', name='beleg.gif')
    assert response.status_code == 400
    assert 'Foto' in str(response.json())


def test_huge_files_are_refused(tour, monkeypatch):
    monkeypatch.setattr(receipts, 'MAX_UPLOAD', 1000)
    response = upload(tour.guide, photo())
    assert response.status_code == 400
    assert 'zu groß' in str(response.json())


def test_only_the_owner_changes_or_deletes(tour):
    own = uploaded(tour.guide)
    other = client_for(make_guide('fremd'))

    assert other.delete(f'{RECEIPTS}{own}/').status_code == 404
    assert other.patch(f'{RECEIPTS}{own}/', {'label': 'x'}, format='json').status_code == 404
    response = client_for(tour.guide).patch(f'{RECEIPTS}{own}/', {'label': 'Bahnticket'}, format='json')
    assert response.json()['label'] == 'Bahnticket'
    assert client_for(tour.guide).delete(f'{RECEIPTS}{own}/').status_code == 204
    assert not ClaimReceipt.objects.exists()


def test_unused_receipts_go_after_a_few_days(tour):
    old = uploaded(tour.guide)
    ClaimReceipt.objects.filter(pk=old).update(created=timezone.now() - datetime.timedelta(days=4))

    uploaded(tour.guide)

    assert not ClaimReceipt.objects.filter(pk=old).exists()


# --- Einreichen -------------------------------------------------------------------------

def test_receipt_bound_items_need_a_receipt_to_submit(tour, fake_pdf):
    for changes in ({'expenses': [{'label': 'Liftkarte', 'amount': '38'}]},
                    {'publicTransport': '24.90'},
                    {'nights': [{'receipt': '38.50'}]}):
        response = client_for(tour.guide).post(submit_url(tour), body(tour, **changes), format='json')
        assert response.status_code == 400, changes
        assert 'Belege' in str(response.json())

    # Die Pauschale braucht keinen Beleg.
    response = client_for(tour.guide).post(submit_url(tour), body(tour, nights=[{'receipt': None}]), format='json')
    assert response.status_code == 201


def test_someone_elses_receipt_is_not_attached(tour, fake_pdf):
    foreign = uploaded(make_guide('fremd'))
    response = client_for(tour.guide).post(
        submit_url(tour), body(tour, publicTransport='24.90', receipts=[foreign]), format='json')
    assert response.status_code == 400
    assert 'gehört nicht dir' in str(response.json())


def submit_with(tour, ids, **changes):
    from django.core import mail
    import re

    mail.outbox.clear()
    response = client_for(tour.guide).post(submit_url(tour), body(tour, receipts=ids, **changes), format='json')
    assert response.status_code == 201, response.content
    code = re.search(r'^\s+(\d{6})$', mail.outbox[-1].body, re.M).group(1)
    return confirm(tour.guide, response.json()['id'], code)


def test_confirmed_receipts_stay_and_a_correction_takes_them_over(tour, fake_pdf):
    first = uploaded(tour.guide)
    response = submit_with(tour, [first], publicTransport='24.90')
    assert response.status_code == 200, response.content

    submission = ClaimSubmission.objects.get(pk=response.json()['id'])
    assert list(submission.receipts.values_list('pk', flat=True)) == [first]
    # Eingereicht: weder löschen noch umbenennen.
    assert client_for(tour.guide).delete(f'{RECEIPTS}{first}/').status_code == 204
    assert ClaimReceipt.objects.filter(pk=first).exists()
    assert client_for(tour.guide).patch(f'{RECEIPTS}{first}/', {'label': 'x'}, format='json').status_code == 400
    # Auch nach Tagen nicht aufgeräumt.
    ClaimReceipt.objects.filter(pk=first).update(created=timezone.now() - datetime.timedelta(days=30))
    uploaded(tour.guide)
    assert ClaimReceipt.objects.filter(pk=first).exists()

    defaults = client_for(tour.guide).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert [r['id'] for r in defaults['receipts']] == [first]


# --- Das fertige PDF ---------------------------------------------------------------------

@pytest.fixture
def claim_pdf():
    from PIL import Image

    out = io.BytesIO()
    Image.new('L', (100, 140), 255).save(out, 'PDF')
    return out.getvalue()


@needs_gs
def test_receipts_are_shrunk_until_the_pdf_fits(tour, claim_pdf):
    # Rauschen ist der schlimmste Fall: zwei solche Seiten passen erst verkleinert.
    ids = [uploaded(tour.guide, noise=True, width=600, height=850) for _ in range(2)]
    assert sum(r.size for r in ClaimReceipt.objects.all()) > receipts.LIMIT
    attached = receipts.owned(tour.guide.user, ids)

    pdf = receipts.finish(claim_pdf, attached, strict=True)

    assert pdf.startswith(b'%PDF') and len(pdf) <= receipts.LIMIT


@needs_gs
def test_what_does_not_fit_is_refused_on_submitting_only(tour, claim_pdf, monkeypatch):
    attached = receipts.owned(tour.guide.user, [uploaded(tour.guide, noise=True)])
    monkeypatch.setattr(receipts, 'LIMIT', 20_000)

    with pytest.raises(receipts.TooLarge):
        receipts.finish(claim_pdf, attached, strict=True)
    assert receipts.finish(claim_pdf, attached).startswith(b'%PDF')


@needs_gs
@pytest.mark.skipif(shutil.which('pdflatex') is None, reason='needs TeX Live (pdflatex)')
def test_the_whole_way_with_receipts(tour):
    ids = [uploaded(tour.guide), uploaded(tour.guide, noise=True, width=600, height=850)]
    response = submit_with(tour, ids, publicTransport='24.90')

    assert response.status_code == 200, response.content
    pdf = bytes(ClaimSubmission.objects.get(pk=response.json()['id']).pdf)
    assert pdf.startswith(b'%PDF') and len(pdf) <= receipts.LIMIT


def test_the_dialog_names_the_limits_the_server_applies():
    """The claim dialog tells the limits; they must be the ones receipts.py enforces."""
    path = os.path.join(os.path.dirname(__file__), '..', '..', 'frontend', 'src', 'app', 'models', 'claim.ts')
    if not os.path.exists(path):
        pytest.skip('frontend sources not mounted')
    with open(path, encoding='utf-8') as source:
        constants = {name: int(value.replace('_', '')) for name, value in
                     re.findall(r'export const (RECEIPT_\w+) = ([\d_]+);', source.read())}
    assert constants['RECEIPT_LIMIT'] == receipts.LIMIT
    assert constants['RECEIPT_MAX_MB'] * 1024 * 1024 == receipts.MAX_UPLOAD
    assert constants['RECEIPT_MAX_PDF_PAGES'] == receipts.MAX_PDF_PAGES
    assert constants['RECEIPT_MAX_COUNT'] == receipts.MAX_RECEIPTS
