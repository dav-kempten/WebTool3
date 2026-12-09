# -*- coding: utf-8 -*-
"""
Emissionsbilanz zur Abrechnung (server/emissions.py): Pflicht beim Einreichen,
Vorschlag aus der Veranstaltung bzw. vom Kollegen, Excel-Export je Saison.
"""
import io

import pytest
from openpyxl import load_workbook

from server import emissions
from server.models import ClaimSubmission
from server.tests.helpers import EMISSION, NEXT
from server.tests.test_claims import claim_enabled, client_for, make_guide, tour  # noqa: F401 (Fixtures)
from server.tests.test_submissions import (  # noqa: F401 (Fixtures)
    BLANK, CLAIMS, body, blank_body, confirm, fake_pdf, request_blank_code, request_code, submit_url,
)

pytestmark = pytest.mark.django_db

EXPORT = CLAIMS + 'emissions/'


def submit(tour, guide=None, **emission):
    pk, code = request_code(tour, guide, emission=dict(EMISSION, **emission))
    assert confirm(guide or tour.guide, pk, code).status_code == 200
    return ClaimSubmission.objects.get(pk=pk)


# --- Pflicht beim Einreichen ------------------------------------------------------

def test_no_code_without_the_emission_balance(tour):
    data = body(tour)
    del data['emission']
    response = client_for(tour.guide).post(submit_url(tour), data, format='json')
    assert response.status_code == 400
    assert 'Emissionsbilanz' in response.json()['emission'][0]
    assert not ClaimSubmission.objects.exists()


@pytest.mark.parametrize('change, field', [
    ({'persons': None}, 'Anzahl Personen'),
    ({'place': ' '}, 'Veranstaltungsort'),
    ({'kmFossil': 0, 'busKm': 50}, 'Kilometer PKW fossil'),
    ({'kmFossil': 0, 'carsFossil': 0}, 'Kilometer der Anreise'),
    ({'persons': 0}, 'Anzahl Personen'),
    ({'carsElectric': 0, 'kmElectric': 50}, 'Anzahl PKW elektrisch'),
    ({'mealsMeat': -1}, 'Mahlzeiten mit Fleisch'),
])
def test_an_incomplete_balance_is_refused_by_name(tour, change, field):
    response = client_for(tour.guide).post(
        submit_url(tour), body(tour, emission=dict(EMISSION, **change)), format='json')
    assert response.status_code == 400
    assert any(field in line for line in response.json()['emission'])


def test_empty_numbers_count_as_zero(tour, fake_pdf):
    pk, code = request_code(tour, emission={'persons': 3, 'place': 'Hinang', 'busKm': 90, 'mealsMeat': None})
    assert confirm(tour.guide, pk, code).status_code == 200
    stored = ClaimSubmission.objects.get(pk=pk).emission
    assert (stored['busKm'], stored['kmFossil'], stored['mealsMeat'], stored['nights']) == (90, 0, 0, 0)


def test_the_balance_is_stored_with_the_dates_of_the_event(tour, fake_pdf):
    submission = submit(tour)
    stored = submission.emission
    assert stored['start'] == stored['end'] == f'{NEXT}-07-10'
    assert stored['kmFossil'] == 180 and stored['place'] == 'Oberstdorf'
    # Ohne Übernachtung keine Hütte.
    assert submit(tour, alpineHut=True).emission['alpineHut'] is False


# --- Vorbelegung ------------------------------------------------------------------

def test_without_a_balance_the_dialog_proposes_what_it_knows(tour):
    data = client_for(tour.guide).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert data['emission']['place'] == 'Oberstdorf'
    assert data['emission']['kmFossil'] is None
    assert data['emissionFrom'] is None


def test_the_team_gets_the_balance_of_whoever_submitted_last(tour, fake_pdf):
    submit(tour, persons=11)
    helper = tour.team.get()
    data = client_for(helper).get(f'/api/frontend/tours/{tour.pk}/claim/').json()
    assert data['emission']['persons'] == 11
    assert 'start' not in data['emission']
    assert data['emissionFrom'] == 'Leiter Muster'
    # Die eigene Bilanz kommt ohne Hinweis.
    assert client_for(tour.guide).get(f'/api/frontend/tours/{tour.pk}/claim/').json()['emissionFrom'] is None


def test_the_blank_form_starts_empty_and_a_correction_brings_its_balance(tour, fake_pdf):
    data = client_for(tour.guide).get(BLANK).json()
    assert data['emission']['persons'] is None
    pk, code = request_blank_code(tour.guide)
    confirm(tour.guide, pk, code)
    data = client_for(tour.guide).get(BLANK).json()
    assert data['replaceable'][0]['emission']['nights'] == 8


# --- Export -----------------------------------------------------------------------

def sheets(response):
    book = load_workbook(io.BytesIO(response.content))
    return {name: [[cell.value for cell in row] for row in book[name].iter_rows()] for name in book.sheetnames}


def test_the_export_is_for_the_office_only(tour, fake_pdf):
    assert client_for(tour.guide).get(EXPORT, {'season': NEXT}).status_code == 403
    office = client_for(make_guide('buero', is_staff=True))
    assert NEXT in office.get(EXPORT).json()['seasons'] or not ClaimSubmission.objects.exists()


def test_the_export_has_one_row_per_event_with_the_latest_values(tour, fake_pdf):
    submit(tour, persons=5)
    submit(tour, tour.team.get(), persons=9)
    submit(tour, persons=7)          # Korrektur des Leiters: die neueste Bilanz
    pk, code = request_blank_code(tour.guide)
    confirm(tour.guide, pk, code)

    office = client_for(make_guide('buero', is_staff=True))
    assert NEXT in office.get(EXPORT).json()['seasons']
    response = office.get(EXPORT, {'season': NEXT})
    assert response.status_code == 200
    assert response['Content-Disposition'] == f'attachment; filename="Emissionsbilanz_{NEXT}.xlsx"'

    book = sheets(response)
    assert list(book) == ['TT', 'TT-Ö', 'MT_DAV', 'MT-Ö_DAV', 'MT', 'MT-Ö']
    header, row, total = book['TT']
    assert header[0] == 'Startdatum' and header[16] == 'Anzahl gekaufter Mahlzeiten'
    assert row[3] == str(tour.tour.reference) and row[4] == 7 and row[5] == 'Oberstdorf'
    assert (row[7], row[8], row[16]) == (2, 180, 8)
    assert (row[17], row[18], row[19]) == (12.5, 25, 62.5)
    assert total[4] == '=SUM(E2:E2)'
    assert 'SUMPRODUCT(R2:R2,Q2:Q2)' in total[17]
    # Das Blanko-Formular hat übernachtet: mehrtägig, keine Hütte.
    assert [r[2] for r in book['MT'][1:-1]] == ['Kletterkurs Halle']
    assert book['MT_DAV'] == [header]

    assert len(sheets(office.get(EXPORT, {'season': NEXT + 1}))['TT']) == 1


def test_the_export_refuses_a_nonsense_season(tour):
    office = client_for(make_guide('buero', is_staff=True))
    assert office.get(EXPORT, {'season': 'abc'}).status_code == 400


@pytest.mark.parametrize('values, sheet', [
    ({}, 'TT'),
    ({'publicPersons': 6, 'publicKm': 400}, 'TT'),
    ({'carsFossil': 0, 'kmFossil': 0, 'publicPersons': 6, 'publicKm': 400}, 'TT-Ö'),
    ({'nights': 6}, 'MT'),
    ({'nights': 6, 'alpineHut': True}, 'MT_DAV'),
    ({'nights': 6, 'alpineHut': True, 'carsFossil': 0, 'publicPersons': 6}, 'MT-Ö_DAV'),
    ({'nights': 6, 'carsFossil': 0, 'publicPersons': 6}, 'MT-Ö'),
    ({'nights': 6, 'carsFossil': 0, 'busKm': 300, 'publicPersons': 6}, 'MT'),
])
def test_sheets_follow_nights_hut_and_public_transport(values, sheet):
    assert emissions.sheet_of(dict(EMISSION, **values)) == sheet


def test_thirds_add_up_to_a_hundred():
    shares = [emissions.share(3, 9) for _ in range(3)]
    assert sum(shares) == pytest.approx(100)


def test_the_span_counts_only_the_days_outdoors(monkeypatch):
    from datetime import date
    from types import SimpleNamespace as Event

    def event(day, title='', end=None):
        return Event(start_date=date(NEXT, 3, day), end_date=end and date(NEXT, 3, end), title=title, reference=None)

    events = [event(10, 'Vorbesprechung'), event(12, 'Theorieabend'), event(14), event(21, 'Praxis', 22)]
    monkeypatch.setattr(emissions.claims, 'claim_events', lambda activity, kind: events)
    assert emissions.span_of(None, 'course') == (date(NEXT, 3, 14), date(NEXT, 3, 22))
    # Was der Trainer als Vorbesprechung abrechnet, zählt auch nicht.
    days = [{'date': date(NEXT, 3, 14), 'kind': 'preliminary'}]
    assert emissions.span_of(None, 'course', {'days': days}) == (date(NEXT, 3, 21), date(NEXT, 3, 22))
    # Nur Theorie: dann eben alle Termine.
    monkeypatch.setattr(emissions.claims, 'claim_events', lambda activity, kind: events[:2])
    assert emissions.span_of(None, 'course') == (date(NEXT, 3, 10), date(NEXT, 3, 12))
