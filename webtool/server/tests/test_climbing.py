# -*- coding: utf-8 -*-
"""
Abrechnung der Kletterschule (server/climbing.py): Preisliste aus dem
Django-Admin, Berechnung, PDF und derselbe Ablauf wie das Blanko-Formular.
Dazu die ausgezahlten Abrechnungen in "Meine Abrechnungen".
"""
import datetime
import re
import shutil
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client

from server import claims, climbing, submissions
from server.models import ClaimSubmission, ClimbingPrice, ClimbingPrices
from server.tests.helpers import NEXT
from server.tests.test_claims import claim_enabled, client_for, make_guide, tour  # noqa: F401 (Fixtures)
from server.tests.test_submissions import BLANK, CLAIMS, IBAN, blank_body, fake_pdf  # noqa: F401

pytestmark = pytest.mark.django_db

CLIMBING = f'{CLAIMS}climbing/'


def climbing_body(**changes):
    data = {'name': 'Kletter Trainerin', 'iban': IBAN, 'eventReference': 'KS-12', 'eventBegin': f'{NEXT}-02-01',
            'participants': 6, 'leaders': 1,
            'items': [{'label': 'Technikmodul 2', 'quantity': '1'},
                      {'label': 'sonstige Kurse nach Aufwand', 'quantity': '2.5', 'note': 'Vorbereitung'}]}
    data.update(changes)
    return data


def code_for(guide, url, body):
    mail.outbox.clear()
    response = client_for(guide).post(url, body, format='json')
    assert response.status_code == 201, response.content
    return response.json()['id'], re.search(r'^\s+(\d{6})$', mail.outbox[-1].body, re.M).group(1)


def confirm(guide, pk, code):
    return client_for(guide).post(f'{CLAIMS}{pk}/confirm/', {'code': code}, format='json')


def test_the_price_list_comes_with_the_migration():
    prices = climbing.prices_on(datetime.date(NEXT, 3, 1))
    assert prices.name == 'Abrechnung Kletterschule, Version 11/2026'
    labels = [i.label for i in prices.items]
    assert labels[0] == 'Schnupperklettern/-bouldern (1,5h)' and len(labels) == 20
    assert prices.find('Technikmodul 2').amount == Decimal('80')
    assert prices.find('sonstige Kurse nach Aufwand').unit == 'hour'
    assert prices.find('Master Class – Der nächste Grad').requirement.startswith('mind. TB')


def test_the_defaults_carry_the_price_list(tour):
    data = client_for(tour.guide).get(CLIMBING).json()
    assert data['kind'] == 'climbing' and data['climbing'] is True and data['blank'] is True
    assert data['prices']['items'][9] == {'label': 'Technikmodul 2', 'amount': '80.00', 'unit': 'flat',
                                          'requirement': 'mind. JL + Aufbaumodul oder TC oder Kletterbetreuer*in'}
    assert data['replaceable'] == []


def test_the_preview_adds_up_the_chosen_items(tour):
    data = client_for(tour.guide).post(CLIMBING, climbing_body(
        expenses=[{'label': 'Kreide', 'amount': '4.50'}]), format='json').json()
    # 80 € + 2,5 Std. × 12 € + 4,50 € Sonstiges.
    assert data['subtotals'] == {'compensation': '110.00', 'travel': '0.00', 'expenses': '4.50'}
    assert data['total'] == '114.50'
    assert data['compensation'][1] == {'label': 'sonstige Kurse nach Aufwand (Vorbereitung)', 'rate': '12 €/Std.',
                                       'quantity': '2,5 Std.', 'amount': '30.00'}
    assert data['prices']['name'].startswith('Abrechnung Kletterschule')


def test_prices_follow_the_day_of_the_course(tour):
    newer = ClimbingPrices.objects.create(valid_from=datetime.date(NEXT, 6, 1), name='Kletterschule neu')
    ClimbingPrice.objects.create(prices=newer, label='Technikmodul 2', amount=Decimal('90'))
    client = client_for(tour.guide)
    body = climbing_body(items=[{'label': 'Technikmodul 2', 'quantity': '1'}])
    assert client.post(CLIMBING, body, format='json').json()['total'] == '80.00'
    assert client.post(CLIMBING, dict(body, eventBegin=f'{NEXT}-07-01'), format='json').json()['total'] == '90.00'
    # Was es im neuen Stand nicht gibt, lehnt die Rechnung ab.
    response = client.post(CLIMBING, dict(body, eventBegin=f'{NEXT}-07-01',
                                          items=[{'label': 'Yogakurs', 'quantity': '1'}]), format='json')
    assert response.status_code == 400 and 'Yogakurs' in str(response.json())


def test_the_source_looks_like_the_form(tour):
    serializer = submissions.BlankClaimSerializer(data=dict(climbing_body(), eventKind='climbing'))
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data)
    claim = claims.compute(dict(data, kind='climbing'))
    source = climbing.source(data, claim, submissions.blank_info(data))
    assert '\\claimHeader[Kletterschule]' in source
    assert 'Technikmodul 2*' in source
    assert '*) mind. JL + Aufbaumodul' in source
    assert 'KS-12' in source and f'1.2.{NEXT}' in source
    assert 'Fahrtkosten' not in source
    assert submissions.blank_info(data)['title'] == 'Kletterschule: Technikmodul 2, sonstige Kurse nach Aufwand'


def test_submitting_needs_items_and_a_date(tour):
    client = client_for(tour.guide)
    assert client.post(f'{CLIMBING}submit/', climbing_body(items=[]), format='json').status_code == 400
    assert client.post(f'{CLIMBING}submit/', climbing_body(eventBegin=None), format='json').status_code == 400
    # Die Kletterschule geht nicht über das allgemeine Blanko-Formular.
    assert client.post(f'{BLANK}submit/', blank_body(eventKind='climbing'), format='json').status_code == 400
    assert ClaimSubmission.objects.count() == 0


def test_a_climbing_claim_is_submitted_corrected_and_kept_apart(tour, fake_pdf):
    guide = tour.guide
    first, code = code_for(guide, f'{CLIMBING}submit/', climbing_body())
    confirmed = confirm(guide, first, code).json()
    assert (confirmed['kind'], confirmed['blank'], confirmed['eventId']) == ('climbing', True, None)
    assert confirmed['title'] == 'Kletterschule: Technikmodul 2, sonstige Kurse nach Aufwand'
    assert confirmed['total'] == '110.00'

    # Eine Korrektur ersetzt sie; das allgemeine Blanko-Formular bietet sie nicht an.
    client = client_for(guide)
    assert [r['id'] for r in client.get(CLIMBING).json()['replaceable']] == [first]
    assert client.get(BLANK).json()['replaceable'] == []
    response = client.post(f'{BLANK}submit/', blank_body(replaces=first), format='json')
    assert response.status_code == 400
    second, code = code_for(guide, f'{CLIMBING}submit/', climbing_body(replaces=first))
    assert confirm(guide, second, code).json()['version'] == 2
    assert ClaimSubmission.objects.get(pk=first).status == ClaimSubmission.SUPERSEDED

    assert [s['id'] for s in client.get(f'{CLAIMS}?climbing=1').json()] == [second, first]
    assert client.get(f'{CLAIMS}?blank=1').json() == []

    office = client_for(make_guide('buero', is_staff=True))
    row = next(r for r in office.get(f'{CLAIMS}processes/').json() if r['id'] == second)
    assert (row['kind'], row['eventId'], row['eventDate']) == ('climbing', None, f'{NEXT}-02-01')
    export = office.post(f'{CLAIMS}export/', {'ids': [second]}, format='json')
    assert 'Kletterschule' in export.content.decode('utf-8-sig')


def test_my_claims_list_the_paid_ones_too(tour, fake_pdf):
    guide = tour.guide
    first, code = code_for(guide, f'{CLIMBING}submit/', climbing_body())
    confirm(guide, first, code)
    client = client_for(guide)
    mine = client.get(f'{CLAIMS}mine/').json()
    assert [s['id'] for s in mine['submitted']] == [first] and mine['paid'] == []

    office = client_for(make_guide('buero', is_staff=True))
    for action in ('approve', 'pay'):
        assert office.post(f'{CLAIMS}{first}/act/', {'action': action}, format='json').status_code == 200
    mine = client.get(f'{CLAIMS}mine/').json()
    assert mine['submitted'] == []
    assert [(s['id'], s['stage']) for s in mine['paid']] == [(first, 'paid')]


def test_the_office_keeps_the_price_list_in_the_admin():
    admin = get_user_model().objects.create_superuser('admin', 'admin@example.org', 'x')
    client = Client(HTTP_HOST='localhost')
    client.force_login(admin)
    stand = ClimbingPrices.objects.get()
    assert client.get('/admin/server/climbingprices/').status_code == 200
    page = client.get(f'/admin/server/climbingprices/{stand.pk}/change/').content.decode()
    assert 'Technikmodul 2' in page
    assert 'Preislisten Kletterschule' in client.get('/admin/').content.decode()


@pytest.mark.skipif(shutil.which('pdflatex') is None, reason='needs TeX Live (pdflatex)')
def test_the_office_gets_a_real_pdf(tour):
    response = client_for(make_guide('buero', is_staff=True)).post(
        CLIMBING, climbing_body(), format='json', HTTP_ACCEPT='application/pdf')
    assert response.status_code == 200, response.content
    assert response.content.startswith(b'%PDF')
