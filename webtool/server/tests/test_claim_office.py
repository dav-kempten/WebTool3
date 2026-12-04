# -*- coding: utf-8 -*-
"""
Abrechnungen in der Geschäftsstelle (server/claim_office.py): Bearbeitungsstand,
Rückfrage, Historie, Zähler, Sammelaktion und Export.
"""
import pytest
from django.core import mail

from server.models import ClaimEvent, ClaimSubmission
from server.tests.test_claims import claim_enabled, client_for, make_guide, tour  # noqa: F401 (Fixtures)
from server.tests.test_submissions import CLAIMS, IBAN, fake_pdf, submitted  # noqa: F401 (Fixtures)

pytestmark = pytest.mark.django_db


@pytest.fixture
def office():
    return client_for(make_guide('buero', is_staff=True))


def act(client, pk, action, text=''):
    return client.post(f'{CLAIMS}{pk}/act/', {'action': action, 'text': text}, format='json')


def stage(pk):
    return ClaimSubmission.objects.get(pk=pk).stage


def actions(pk):
    return list(ClaimEvent.objects.filter(submission_id=pk).values_list('action', flat=True))


def test_only_the_office_sees_the_desk(tour, fake_pdf, office):
    pk = submitted(tour)
    trainer = client_for(tour.guide)
    assert trainer.get(f'{CLAIMS}processes/').status_code == 403
    assert trainer.get(f'{CLAIMS}count/').status_code == 403
    assert act(trainer, pk, 'take').status_code == 403
    assert trainer.get(f'{CLAIMS}{pk}/history/').status_code == 403

    rows = office.get(f'{CLAIMS}processes/').json()
    assert [r['id'] for r in rows] == [pk]
    assert rows[0]['stage'] == 'submitted' and rows[0]['eventDate'] and rows[0]['season']
    assert office.get(f'{CLAIMS}count/').json() == {'submitted': 1}


def test_take_query_correct_approve_pay(tour, fake_pdf, office):
    pk = submitted(tour)
    assert act(office, pk, 'take').json()['handlerName'] == 'Buero Muster'
    assert office.get(f'{CLAIMS}count/').json() == {'submitted': 0}

    assert act(office, pk, 'query').status_code == 400  # ohne Text
    mail.outbox.clear()
    data = act(office, pk, 'query', 'Beleg Parkhaus fehlt').json()
    assert data['stage'] == 'query' and data['query'] == 'Beleg Parkhaus fehlt'
    assert 'Beleg Parkhaus fehlt' in mail.outbox[-1].body
    assert mail.outbox[-1].to == [ClaimSubmission.objects.get(pk=pk).code_email]

    # Der Trainer sieht die Rückfrage an seiner Fassung.
    own = client_for(tour.guide).get(f'{CLAIMS}?mine=1').json()
    assert own[0]['stage'] == 'query' and own[0]['query'] == 'Beleg Parkhaus fehlt'

    # Er korrigiert: neue Fassung, wieder "eingereicht", die Bearbeiterin bleibt.
    second = submitted(tour)
    row = ClaimSubmission.objects.get(pk=second)
    assert row.stage == 'submitted' and row.query == '' and row.handler.username == 'buero'
    assert act(office, pk, 'approve').status_code == 400  # die alte Fassung ist ersetzt

    assert act(office, second, 'pay').status_code == 400  # erst prüfen
    assert act(office, second, 'approve').json()['stage'] == 'approved'
    mail.outbox.clear()
    assert act(office, second, 'pay').json()['stage'] == 'paid'
    assert 'ausgezahlt' in mail.outbox[-1].body

    history = office.get(f'{CLAIMS}{second}/history/').json()
    assert [v['version'] for v in history['versions']] == [2, 1]
    assert [e['action'] for e in history['events']] == [
        'pay', 'approve', 'submitted', 'query', 'take', 'submitted']


def test_taking_back_lands_in_the_history(tour, fake_pdf, office):
    pk = submitted(tour)
    act(office, pk, 'take')
    act(office, pk, 'approve')
    assert act(office, pk, 'unapprove').json()['stage'] == 'working'
    act(office, pk, 'release')
    assert stage(pk) == 'submitted'
    act(office, pk, 'approve')
    act(office, pk, 'pay')
    assert act(office, pk, 'unpay').json()['stage'] == 'approved'
    assert actions(pk) == ['submitted', 'take', 'approve', 'unapprove', 'release', 'approve', 'pay', 'unpay']


def test_notes_are_internal(tour, fake_pdf, office):
    pk = submitted(tour)
    assert act(office, pk, 'note').status_code == 400
    assert act(office, pk, 'note', 'telefonisch geklärt').json()['stage'] == 'submitted'
    events = office.get(f'{CLAIMS}{pk}/history/').json()['events']
    assert events[0]['internal'] and events[0]['text'] == 'telefonisch geklärt'
    # Nichts davon in dem, was der Trainer abruft.
    assert 'telefonisch' not in client_for(tour.guide).get(f'{CLAIMS}?mine=1').content.decode()


def test_the_dashboard_marks_keep_stage_and_history(tour, fake_pdf, office):
    pk = submitted(tour)
    office.patch(f'{CLAIMS}{pk}/', {'approved': True}, format='json')
    assert stage(pk) == 'approved'
    office.patch(f'{CLAIMS}{pk}/', {'paid': True}, format='json')
    assert stage(pk) == 'paid'
    office.patch(f'{CLAIMS}{pk}/', {'paid': False, 'approved': False}, format='json')
    assert stage(pk) == 'submitted'
    assert actions(pk) == ['submitted', 'approve', 'pay', 'unpay', 'unapprove']


def test_bulk_paid_pays_only_approved(tour, fake_pdf, office):
    first = submitted(tour)
    other = submitted(tour, tour.team.get())
    act(office, first, 'approve')
    mail.outbox.clear()
    result = office.post(f'{CLAIMS}bulk-paid/', {'ids': [first, other]}, format='json').json()
    assert result['paid'] == [first]
    assert result['skipped'] == [{'id': other, 'reference': ClaimSubmission.objects.get(pk=other).reference,
                                  'reason': 'nicht geprüft'}]
    assert stage(first) == 'paid' and len(mail.outbox) == 1
    assert office.post(f'{CLAIMS}bulk-paid/', {'ids': []}, format='json').status_code == 400


def test_export_has_iban_and_semicolons(tour, fake_pdf, office):
    pk = submitted(tour)
    response = office.post(f'{CLAIMS}export/', {'ids': [pk]}, format='json')
    assert response.status_code == 200
    assert response['Content-Type'].startswith('text/csv')
    text = response.content.decode('utf-8')
    assert text.startswith('﻿Vorgang;Buchungscode;')
    assert IBAN in text and ';Eingereicht;' in text
    assert client_for(tour.guide).post(f'{CLAIMS}export/', {'ids': [pk]}, format='json').status_code == 403
