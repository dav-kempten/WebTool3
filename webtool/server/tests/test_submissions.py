# -*- coding: utf-8 -*-
"""
Abrechnungen einreichen (server/submissions.py): Code an die hinterlegte
Adresse, Bestätigen, Fassungen, Vermerke der Geschäftsstelle.

Das PDF rendert hier ein Platzhalter -- pdflatex braucht Sekunden je Lauf.
Ein Test am Ende geht den ganzen Weg mit echtem LaTeX.
"""
import datetime
import hashlib
import re
import shutil

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from server import claims, features, submissions
from server.models import ClaimSubmission
from server.tests.helpers import EMISSION, NEXT
from server.tests.test_claims import claim_enabled, client_for, make_guide, tour  # noqa: F401 (Fixtures)

pytestmark = pytest.mark.django_db

FAKE_PDF = b'%PDF-1.5 Platzhalter'
CLAIMS = '/api/frontend/claims/'
IBAN = 'DE02 1203 0000 0000 2020 51'


@pytest.fixture
def fake_pdf(monkeypatch):
    notes = []

    def render(kind, data, info, submitted=None, **kwargs):
        notes.append(submitted)
        return FAKE_PDF
    monkeypatch.setattr(claims, 'claim_pdf', render)
    return notes


def submit_url(tour):
    return f'/api/frontend/tours/{tour.pk}/claim/submit/'


def body(tour, **changes):
    data = {'trainerId': tour.guide.pk, 'name': 'Leiter Muster', 'iban': IBAN,
            'days': [{'date': f'{NEXT}-07-10', 'hours': '8'}], 'carKm': 100, 'emission': dict(EMISSION)}
    data.update(changes)
    return data


def request_code(tour, guide=None, **changes):
    """Fordert den Code an und liest ihn aus der Mail."""
    guide = guide or tour.guide
    mail.outbox.clear()
    response = client_for(guide).post(submit_url(tour), body(tour, **changes), format='json')
    assert response.status_code == 201, response.content
    code = re.search(r'^\s+(\d{6})$', mail.outbox[-1].body, re.M).group(1)
    return response.json()['id'], code


def confirm(guide, pk, code):
    return client_for(guide).post(f'{CLAIMS}{pk}/confirm/', {'code': code}, format='json')


# --- Code anfordern ---------------------------------------------------------------

def test_the_code_goes_to_the_registered_address_only(tour):
    response = client_for(tour.guide).post(submit_url(tour), body(tour, name='Leiter'), format='json')

    assert response.status_code == 201
    assert response.json()['email'] == 'l***@example.org'
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ['leiter@example.org']
    assert re.search(r'^\s+\d{6}$', mail.outbox[0].body, re.M)
    submission = ClaimSubmission.objects.get()
    assert submission.status == ClaimSubmission.PENDING
    assert submission.total == claims.compute(dict(
        days=[dict(date=datetime.date(NEXT, 7, 10), hours=8, kind='day')], carKm=100, kind='tour')).total
    # Gespeichert ist nur der Hash, nicht der Code.
    assert not re.fullmatch(r'\d{6}', submission.code_hash)


def test_submitting_is_for_oneself_only(tour):
    office = make_guide('buero', is_staff=True)
    stranger = make_guide('fremd')
    for guide in (office, stranger):
        assert client_for(guide).post(submit_url(tour), body(tour), format='json').status_code == 403

    # Wer im Team ist, reicht für sich ein, egal welche trainerId mitkommt.
    helper = tour.team.get()
    pk, _ = request_code(tour, helper, trainerId=tour.guide.pk)
    assert ClaimSubmission.objects.get(pk=pk).guide == helper


def test_without_a_registered_address_there_is_no_code(tour):
    tour.guide.user.email = ''
    tour.guide.user.save()
    response = client_for(tour.guide).post(submit_url(tour), body(tour), format='json')
    assert response.status_code == 400
    assert 'keine E-Mail-Adresse' in response.json()['detail']
    assert not ClaimSubmission.objects.exists()


def test_a_name_is_required(tour):
    response = client_for(tour.guide).post(submit_url(tour), body(tour, name=' '), format='json')
    assert response.status_code == 400


def test_codes_are_limited_per_hour(tour):
    for _ in range(5):
        request_code(tour)
    response = client_for(tour.guide).post(submit_url(tour), body(tour), format='json')
    assert response.status_code == 429


# --- Bestätigen ---------------------------------------------------------------------

def test_confirming_submits_and_mails_office_and_trainer(tour, fake_pdf):
    pk, code = request_code(tour)
    mail.outbox.clear()

    with override_settings(CLAIM_RECIPIENTS=['kurse@example.org', 'admin@example.org']):
        response = confirm(tour.guide, pk, code)

    assert response.status_code == 200, response.content
    data = response.json()
    assert (data['status'], data['version'], data['mailed']) == ('submitted', 1, True)

    submission = ClaimSubmission.objects.get(pk=pk)
    assert bytes(submission.pdf) == FAKE_PDF
    assert submission.sha256 == hashlib.sha256(FAKE_PDF).hexdigest()
    assert submission.code_hash == ''
    assert 'Einmalcode' in fake_pdf[0] and 'l***@example.org' in fake_pdf[0]

    office, trainer = mail.outbox
    assert office.to == ['kurse@example.org', 'admin@example.org']
    assert office.reply_to == ['leiter@example.org']
    assert trainer.to == ['leiter@example.org']
    for message in (office, trainer):
        assert submission.sha256 in message.body
        name, content, mimetype = message.attachments[0]
        assert (content, mimetype) == (FAKE_PDF, 'application/pdf')
        assert name.endswith('_Fassung1.pdf')


def test_a_wrong_code_counts_and_five_end_it(tour, fake_pdf):
    pk, code = request_code(tour)
    wrong = '000000' if code != '000000' else '111111'
    for left in (4, 3, 2, 1):
        response = confirm(tour.guide, pk, wrong)
        assert response.status_code == 400
        assert f'Noch {left}' in response.json()['code'][0]
    assert 'neuen Code' in confirm(tour.guide, pk, wrong).json()['code'][0]
    # Auch der richtige hilft jetzt nicht mehr.
    assert confirm(tour.guide, pk, code).status_code == 400
    assert ClaimSubmission.objects.get(pk=pk).status == ClaimSubmission.PENDING


def test_an_expired_code_is_refused(tour, fake_pdf):
    pk, code = request_code(tour)
    ClaimSubmission.objects.filter(pk=pk).update(code_expires=timezone.now() - datetime.timedelta(seconds=1))
    response = confirm(tour.guide, pk, code)
    assert response.status_code == 400
    assert 'abgelaufen' in response.json()['detail']


def test_nobody_else_confirms_not_even_the_office(tour, fake_pdf):
    pk, code = request_code(tour)
    assert confirm(make_guide('buero', is_staff=True), pk, code).status_code == 404
    assert confirm(tour.team.get(), pk, code).status_code == 404


def test_a_failed_pdf_keeps_the_code(tour, monkeypatch):
    pk, code = request_code(tour)
    monkeypatch.setattr(claims, 'claim_pdf', lambda *args, **kwargs: None)
    assert confirm(tour.guide, pk, code).status_code == 503
    submission = ClaimSubmission.objects.get(pk=pk)
    assert (submission.status, submission.version) == (ClaimSubmission.PENDING, None)

    monkeypatch.setattr(claims, 'claim_pdf', lambda *args, **kwargs: FAKE_PDF)
    assert confirm(tour.guide, pk, code).status_code == 200


def test_a_correction_is_a_new_version_and_the_office_hears_of_it(tour, fake_pdf):
    first, code = request_code(tour)
    confirm(tour.guide, first, code)
    ClaimSubmission.objects.filter(pk=first).update(approved=timezone.now(), paid=timezone.now())

    second, code = request_code(tour, carKm=120)
    mail.outbox.clear()
    response = confirm(tour.guide, second, code)

    assert response.json()['version'] == 2
    assert ClaimSubmission.objects.get(pk=first).status == ClaimSubmission.SUPERSEDED
    assert 'Ersetzt Fassung 1' in fake_pdf[-1]
    office = mail.outbox[0]
    assert 'KORREKTUR: ersetzt Fassung 1' in office.body
    assert 'bereits' in office.body and 'ausgezahlt' in office.body


def test_versions_count_per_trainer(tour, fake_pdf):
    pk, code = request_code(tour)
    confirm(tour.guide, pk, code)
    helper = tour.team.get()
    pk, code = request_code(tour, helper)
    assert confirm(helper, pk, code).json()['version'] == 1


# --- Liste, PDF, Vermerke -------------------------------------------------------------

def submitted(tour, guide=None):
    guide = guide or tour.guide
    pk, code = request_code(tour, guide)
    assert confirm(guide, pk, code).status_code == 200
    return pk


def test_trainers_see_their_own_the_office_sees_all(tour, fake_pdf):
    own = submitted(tour)
    other = submitted(tour, tour.team.get())
    request_code(tour)  # wartet noch -- erscheint nirgends

    assert [s['id'] for s in client_for(tour.guide).get(CLAIMS).json()] == [own]
    office = client_for(make_guide('buero', is_staff=True))
    assert {s['id'] for s in office.get(CLAIMS).json()} == {own, other}
    assert {s['id'] for s in office.get(f'{CLAIMS}?tour={tour.pk}').json()} == {own, other}
    assert office.get(f'{CLAIMS}?instruction={tour.pk}').json() == []


def test_mine_lists_only_ones_own_even_for_the_office(tour, fake_pdf):
    own = submitted(tour)
    submitted(tour, tour.team.get())

    assert [s['id'] for s in client_for(tour.guide).get(f'{CLAIMS}?mine=1').json()] == [own]
    office = client_for(make_guide('buero', is_staff=True))
    assert office.get(f'{CLAIMS}?mine=1').json() == []


def test_the_pdf_is_for_the_trainer_and_the_office(tour, fake_pdf):
    pk = submitted(tour)
    response = client_for(tour.guide).get(f'{CLAIMS}{pk}/pdf/')
    assert response.status_code == 200
    assert response.content == FAKE_PDF
    assert client_for(make_guide('buero', is_staff=True)).get(f'{CLAIMS}{pk}/pdf/').status_code == 200
    assert client_for(tour.team.get()).get(f'{CLAIMS}{pk}/pdf/').status_code == 404


def test_the_office_approves_then_pays(tour, fake_pdf):
    pk = submitted(tour)
    url = f'{CLAIMS}{pk}/'
    assert client_for(tour.guide).patch(url, {'approved': True}, format='json').status_code == 403

    office_guide = make_guide('buero', is_staff=True)
    office = client_for(office_guide)
    assert office.patch(url, {'paid': True}, format='json').status_code == 400

    data = office.patch(url, {'approved': True}, format='json').json()
    assert data['approved'] and data['approvedBy'] == 'Buero Muster'
    data = office.patch(url, {'paid': True}, format='json').json()
    assert data['paid'] and data['paidBy'] == 'Buero Muster'
    assert [s['id'] for s in office.get(f'{CLAIMS}?open=1').json()] == []

    # Zurücknehmen geht, solange es in der richtigen Reihenfolge passiert.
    assert office.patch(url, {'approved': False}, format='json').status_code == 400
    data = office.patch(url, {'paid': False, 'approved': False}, format='json').json()
    assert data['paid'] is None and data['approved'] is None


def test_a_superseded_version_is_not_paid_any_more(tour, fake_pdf):
    first = submitted(tour)
    submitted(tour)
    office = client_for(make_guide('buero', is_staff=True))
    office.patch(f'{CLAIMS}{first}/', {'approved': True}, format='json')
    assert office.patch(f'{CLAIMS}{first}/', {'paid': True}, format='json').status_code == 400


def test_everything_is_refused_while_switched_off(tour, fake_pdf):
    pk = submitted(tour)
    features.switch(features.CLAIM, False, None)
    client = client_for(tour.guide)
    assert client.post(submit_url(tour), body(tour), format='json').status_code == 403
    assert client.get(CLAIMS).status_code == 403
    assert client.get(f'{CLAIMS}{pk}/pdf/').status_code == 403


# --- Das echte PDF ----------------------------------------------------------------

def test_the_submitted_source_has_no_blanks_and_no_signature(tour):
    data = dict(claims.ClaimInputSerializer(data=body(tour)).initial_data)
    serializer = claims.ClaimInputSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data)
    claim = claims.compute(dict(data, kind='tour'))
    info = claims.defaults(tour, 'tour', tour.guide.user)

    source = claims.claim_source('tour', data, claim, info, submitted='Elektronisch eingereicht')
    assert '\\claimSubmitted{Elektronisch eingereicht}' in source
    assert '\\claimSignature' not in source
    assert '\\claimBlank' not in source
    assert 'IBAN: DE02 1203 0000 0000 2020 51' in source
    assert 'Mitgliederverwaltung' not in source


@pytest.mark.skipif(shutil.which('pdflatex') is None, reason='needs TeX Live (pdflatex)')
def test_the_whole_way_with_a_real_pdf(tour):
    pk = submitted(tour)
    submission = ClaimSubmission.objects.get(pk=pk)
    assert bytes(submission.pdf).startswith(b'%PDF')
    assert submission.sha256 == hashlib.sha256(bytes(submission.pdf)).hexdigest()


# --- Blanko-Formular ----------------------------------------------------------------

BLANK = '/api/frontend/claims/blank/'


def blank_body(**changes):
    data = {'name': 'Leiter Muster', 'iban': IBAN, 'eventKind': 'course', 'eventTitle': 'Kletterkurs Halle',
            'eventPlace': 'Kletterzentrum', 'eventBegin': f'{NEXT}-02-01', 'eventEnd': f'{NEXT}-02-02',
            'level': 2, 'days': [{'date': f'{NEXT}-02-01', 'hours': '4'}], 'emission': dict(EMISSION, nights=8)}
    data.update(changes)
    return data


def request_blank_code(guide, **changes):
    mail.outbox.clear()
    response = client_for(guide).post(BLANK + 'submit/', blank_body(**changes), format='json')
    assert response.status_code == 201, response.content
    code = re.search(r'^\s+(\d{6})$', mail.outbox[-1].body, re.M).group(1)
    return response.json()['id'], code


def test_blank_defaults_carry_the_person_only(tour):
    data = client_for(tour.guide).get(BLANK).json()
    assert data['blank'] is True
    assert data['trainerId'] == tour.guide.pk
    assert data['title'] == '' and data['days'] == []
    assert data['replaceable'] == []


def test_blank_is_for_trainers_and_the_office(seeded):
    from django.contrib.auth import get_user_model
    nobody = get_user_model().objects.create_user('niemand', 'n@example.org', 'x')
    client = APIClient(HTTP_HOST='localhost')
    client.force_authenticate(nobody)
    assert client.get(BLANK).status_code == 403
    assert client_for(make_guide('buero', is_staff=True)).get(BLANK).status_code == 200


def test_blank_preview_computes_by_the_chosen_kind(tour):
    data = client_for(tour.guide).post(BLANK, blank_body(), format='json').json()
    # Kurs Kat. II, 4 Std. = bis 6 Std. 30 €.
    assert data['total'] == '30.00'


def test_blank_source_takes_the_event_from_the_input(tour):
    serializer = submissions.BlankClaimSerializer(data=blank_body(eventReference='X-1'))
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data)
    info = submissions.blank_info(data)
    source = claims.claim_source('course', data, claims.compute(dict(data, kind='course')), info)
    for text in ('Kletterkurs Halle', 'X-1', 'Kletterzentrum', f'1.2.{NEXT}', f'2.2.{NEXT}'):
        assert text in source, text


def test_a_blank_claim_needs_title_and_begin(tour):
    client = client_for(tour.guide)
    assert client.post(BLANK + 'submit/', blank_body(eventTitle=' '), format='json').status_code == 400
    assert client.post(BLANK + 'submit/', blank_body(eventBegin=None), format='json').status_code == 400
    assert ClaimSubmission.objects.count() == 0


def test_blank_claims_are_versions_only_when_they_say_so(tour, fake_pdf):
    first, code = request_blank_code(tour.guide)
    assert confirm(tour.guide, first, code).json()['version'] == 1
    # Eine zweite, eigenständige Blanko-Abrechnung beginnt wieder bei Fassung 1.
    other, code = request_blank_code(tour.guide, eventTitle='Anderer Kurs')
    assert confirm(tour.guide, other, code).json()['version'] == 1
    assert ClaimSubmission.objects.get(pk=first).status == ClaimSubmission.SUBMITTED

    # Die Korrektur der ersten ersetzt nur die erste.
    fix, code = request_blank_code(tour.guide, replaces=first, carKm=20)
    data = confirm(tour.guide, fix, code).json()
    assert (data['version'], data['blank']) == (2, True)
    assert ClaimSubmission.objects.get(pk=first).status == ClaimSubmission.SUPERSEDED
    assert ClaimSubmission.objects.get(pk=other).status == ClaimSubmission.SUBMITTED
    assert 'Ersetzt Fassung 1' in fake_pdf[-1]

    offered = client_for(tour.guide).get(BLANK).json()['replaceable']
    assert {o['id'] for o in offered} == {other, fix}
    assert [s['id'] for s in client_for(tour.guide).get(CLAIMS + '?blank=1').json()] == [fix, other, first]


def test_nobody_corrects_someone_elses_blank_claim(tour, fake_pdf):
    first, code = request_blank_code(tour.guide)
    confirm(tour.guide, first, code)
    response = client_for(tour.team.get()).post(BLANK + 'submit/', blank_body(replaces=first), format='json')
    assert response.status_code == 400


def test_team_members_claim_like_the_leader(tour, fake_pdf):
    helper = tour.team.get()
    assert client_for(helper).get(f'/api/frontend/tours/{tour.pk}/claim/').json()['trainerId'] == helper.pk
    pk = submitted(tour, helper)
    assert ClaimSubmission.objects.get(pk=pk).trainer_name


def test_a_code_does_not_outlive_a_state_change(tour, fake_pdf):
    from server.tests.helpers import state
    pk, code = request_code(tour)
    tour.state = state('In Arbeit')
    tour.save()
    response = confirm(tour.guide, pk, code)
    assert response.status_code == 400
    assert 'Durchgeführt' in response.json()['detail']


def test_no_code_without_an_iban(tour):
    response = client_for(tour.guide).post(submit_url(tour), body(tour, iban=''), format='json')
    assert response.status_code == 400
    assert response.json()['iban'] == ['Bitte die IBAN angeben.']
    response = client_for(tour.guide).post(BLANK + 'submit/', blank_body(iban=''), format='json')
    assert response.status_code == 400
    assert not ClaimSubmission.objects.exists()


# --- Meine Abrechnungen und Korrigieren -----------------------------------------------

MINE = f'{CLAIMS}mine/'


def test_my_claims_list_what_is_still_to_claim_and_what_is_unpaid(tour, fake_pdf):
    from server.tests.helpers import state

    mine = client_for(tour.guide).get(MINE).json()
    assert [(row['id'], row['kind']) for row in mine['pending']] == [(tour.pk, 'tour')]
    assert mine['submitted'] == []

    pk = submitted(tour)
    mine = client_for(tour.guide).get(MINE).json()
    assert mine['pending'] == []
    assert [s['id'] for s in mine['submitted']] == [pk]

    # Das Team rechnet für sich ab: bei ihm ist die Tour noch offen.
    assert [row['id'] for row in client_for(tour.team.get()).get(MINE).json()['pending']] == [tour.pk]

    # Ausgezahlt ist nicht mehr offen, steht aber unter "Ausgezahlt".
    ClaimSubmission.objects.filter(pk=pk).update(paid=timezone.now())
    mine = client_for(tour.guide).get(MINE).json()
    assert mine['submitted'] == [] and [s['id'] for s in mine['paid']] == [pk]

    # Noch nicht durchgeführt: nichts abzurechnen.
    tour.state = state('Fertig')
    tour.save()
    assert client_for(make_guide('neu')).get(MINE).json() == {'pending': [], 'submitted': [], 'paid': []}


def test_a_correction_starts_from_the_submitted_version(tour, fake_pdf):
    defaults = client_for(tour.guide).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert defaults['previous'] is None

    pk, code = request_code(tour, carKm=123, note='erste Fassung')
    confirm(tour.guide, pk, code)

    defaults = client_for(tour.guide).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert defaults['previous']['id'] == pk and defaults['previous']['version'] == 1
    assert defaults['previous']['data']['carKm'] == 123
    assert defaults['previous']['data']['note'] == 'erste Fassung'
    # Die Fassung des Leiters ist nicht die des Teams.
    team = client_for(tour.team.get()).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert team['previous'] is None


def test_the_receipt_mail_explains_how_to_correct(tour, fake_pdf):
    submitted(tour)
    trainer = next(m for m in mail.outbox if m.to == ['leiter@example.org'] and 'Eingegangen' in m.subject)
    assert 'Meine Abrechnungen' in trainer.body and 'Korrigieren' in trainer.body
