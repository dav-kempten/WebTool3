# -*- coding: utf-8 -*-
"""
Abrechnungssätze aus dem Django-Admin (ClaimRates, ein Stand je "gültig ab")
und die Abrechnung von Gruppenterminen mit den Sätzen der Touren.
"""
import datetime
import re
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client

from server import claims
from server.models import ClaimRates, ClaimSubmission, Session
from server.tests.helpers import EMISSION, NEXT, day, state
from server.tests.test_claims import claim_enabled, client_for, make_guide, tour  # noqa: F401 (Fixtures)
from server.tests.test_events import make_collective, post_session
from server.tests.test_submissions import CLAIMS, IBAN, fake_pdf  # noqa: F401

pytestmark = pytest.mark.django_db


def eight_hours(date):
    return [{'date': date, 'hours': '8'}]


# --- Stände der Sätze -----------------------------------------------------------------

def test_the_first_stand_comes_with_the_migration():
    stand = ClaimRates.objects.get()
    assert stand.valid_from == datetime.date(2025, 8, 1)
    assert claims.rates_on(datetime.date(2026, 7, 1)) == claims.DEFAULT_RATES


def test_rates_follow_the_day_of_the_event():
    ClaimRates.objects.create(valid_from=datetime.date(NEXT, 1, 1), name='Leitfaden neu',
                              tour_long=Decimal('45'), night_flat=Decimal('30'))

    def total(date):
        return claims.compute(dict(kind='tour', days=eight_hours(date))).total

    assert total(datetime.date(NEXT, 7, 10)) == Decimal('45.00')
    assert total(datetime.date(NEXT - 1, 12, 31)) == Decimal('40.00')
    # Vor dem ersten Stand gilt der erste.
    assert total(datetime.date(2020, 5, 1)) == Decimal('40.00')

    claim = claims.compute(dict(kind='tour', days=eight_hours(datetime.date(NEXT, 7, 10)),
                                nights=[{'receipt': None}]))
    assert claims.claim_json(claim)['rates']['leitfaden'] == 'Leitfaden neu'
    assert claims.claim_json(claim)['rates']['nightFlat'] == '30.00'
    assert claim.night_amounts == [Decimal('30.00')]
    document = claims.claim_document('', 'AKT-1', claim.rates.name)
    assert 'Leitfaden neu' in document


def test_the_dialog_shows_the_rates_of_the_event_day(tour):
    ClaimRates.objects.create(valid_from=datetime.date(NEXT, 1, 1), name='Leitfaden neu', tour_short=Decimal('27'))
    defaults = client_for(tour.guide).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert defaults['rates']['tour']['short'] == '27.00'
    assert defaults['rates']['leitfaden'] == 'Leitfaden neu'


def test_the_office_keeps_the_rates_in_the_admin():
    admin = get_user_model().objects.create_superuser('admin', 'admin@example.org', 'x')
    client = Client(HTTP_HOST='localhost')
    client.force_login(admin)

    assert client.get('/admin/server/claimrates/').status_code == 200
    page = client.get(f'/admin/server/claimrates/{ClaimRates.objects.get().pk}/change/')
    assert page.status_code == 200
    assert 'Sichern als neu' in page.content.decode() or 'Als neu sichern' in page.content.decode()
    assert 'Abrechnung' in client.get('/admin/').content.decode()


# --- Gruppentermine ------------------------------------------------------------------

def done_session(api, seeded, code):
    group = make_collective(seeded, code, make_guide(f'gruppenleitung-{code}'))
    response = post_session(api, group)
    assert response.status_code == 201, response.content
    session = Session.objects.get(pk=response.json()['id'])
    event = session.session
    event.start_time, event.end_time = datetime.time(18), datetime.time(21)
    event.save()
    session.guide = make_guide(f'leiter-{code}')
    session.state = state('Durchgeführt')
    session.save()
    session.team.add(make_guide(f'helfer-{code}'))
    return session


@pytest.fixture
def group_date(api, seeded):
    return done_session(api, seeded, 'GRE')


def claim_url(session):
    return f'/api/frontend/sessions/{session.pk}/claim/'


def test_group_dates_are_claimed_with_the_tour_rates(group_date):
    client = client_for(group_date.guide)
    defaults = client.get(claim_url(group_date)).json()
    assert defaults['kind'] == 'session'
    assert defaults['days'][0]['hours'] == '3.00'

    result = client.post(claim_url(group_date), {'trainerId': group_date.guide.pk,
                                                  'days': [{'date': day(NEXT, '07-01'), 'hours': '3'}]},
                         format='json').json()
    assert result['total'] == '25.00'
    assert result['compensation'][0]['label'] == 'Gruppentermin bis 6 Std.'

    data = dict(claims.ClaimInputSerializer(data={'name': 'Leiter', 'days': eight_hours(day(NEXT, '07-01'))})
                .run_validation({'name': 'Leiter', 'days': eight_hours(day(NEXT, '07-01'))}))
    claim = claims.compute(dict(data, kind='session'))
    assert claim.total == Decimal('40.00')
    source = claims.claim_source('session', data, claim, defaults)
    assert '{Art}{Gruppentermin}' in source


def test_done_group_dates_are_claimable_though_the_list_hides_them(group_date):
    client = client_for(group_date.guide)
    assert client.get(f'/api/frontend/sessions/{group_date.pk}/').status_code == 404
    assert client.get(claim_url(group_date)).status_code == 200
    # Nur Leitung, Team und Geschäftsstelle.
    assert client_for(make_guide('fremd')).get(claim_url(group_date)).status_code == 403


def test_a_group_date_claim_is_submitted_and_listed(group_date, fake_pdf):
    client = client_for(group_date.guide)
    mine = client.get(f'{CLAIMS}mine/').json()
    assert [(row['id'], row['kind']) for row in mine['pending']] == [(group_date.pk, 'session')]

    mail.outbox.clear()
    response = client.post(f'{claim_url(group_date)}submit/', {
        'trainerId': group_date.guide.pk, 'name': 'Leiter Muster', 'iban': IBAN,
        'days': eight_hours(day(NEXT, '07-01')), 'emission': EMISSION,
    }, format='json')
    assert response.status_code == 201, response.content
    code = re.search(r'^\s+(\d{6})$', mail.outbox[-1].body, re.M).group(1)
    confirmed = client.post(f'{CLAIMS}{response.json()["id"]}/confirm/', {'code': code}, format='json')
    assert confirmed.status_code == 200, confirmed.content
    assert confirmed.json()['kind'] == 'session'
    assert confirmed.json()['eventId'] == group_date.pk

    submission = ClaimSubmission.objects.get(pk=response.json()['id'])
    assert submission.session == group_date and submission.total == Decimal('40.00')
    mine = client.get(f'{CLAIMS}mine/').json()
    assert mine['pending'] == [] and [s['id'] for s in mine['submitted']] == [submission.pk]
    assert client.get(f'{CLAIMS}?session={group_date.pk}').json()[0]['id'] == submission.pk
    # Eine Korrektur startet mit den eingereichten Angaben.
    assert client.get(claim_url(group_date)).json()['previous']['id'] == submission.pk

    office = client_for(make_guide('buero', is_staff=True))
    row = next(r for r in office.get(f'{CLAIMS}processes/').json() if r['id'] == submission.pk)
    assert (row['kind'], row['eventId']) == ('session', group_date.pk)
    export = office.post(f'{CLAIMS}export/', {'ids': [submission.pk]}, format='json')
    assert 'Gruppentermin' in export.content.decode('utf-8-sig')


def test_the_blank_form_knows_group_dates(tour):
    guide = make_guide('blanko')
    response = client_for(guide).post(f'{CLAIMS}blank/', {
        'eventKind': 'session', 'eventTitle': 'Klettertreff', 'eventBegin': day(NEXT, '03-01'),
        'days': [{'date': day(NEXT, '03-01'), 'hours': '2'}],
    }, format='json')
    assert response.status_code == 200, response.content
    assert response.json()['total'] == '25.00'
    assert response.json()['compensation'][0]['label'] == 'Gruppentermin bis 6 Std.'


def test_events_are_not_claimed(api, seeded):
    event = done_session(api, seeded, 'EVT')
    client = client_for(event.guide)
    assert client.get(claim_url(event)).status_code == 404
    assert client.post(f'{claim_url(event)}submit/', {}, format='json').status_code == 404
    assert client.get(f'{CLAIMS}mine/').json()['pending'] == []
