# -*- coding: utf-8 -*-
"""Events sind die Termine der Gruppe EVT: anlegen und bearbeiten darf sie nur
die Geschäftsstelle (is_staff), auch wenn ein Trainer als Gruppenleiter
eingetragen wäre. Andere Gruppen verwalten ihre Leiter weiterhin selbst.
"""
import pytest

from server.models import Category, Collective, Section, Session
from server.tests.helpers import NEXT, day
from server.tests.test_edit_lock import client_for, make_guide

pytestmark = pytest.mark.django_db


def make_collective(season, code, manager):
    category = Category.objects.create(code=code, name=f'Gruppe {code}', order=60, collective=True)
    category.seasons.add(season)
    collective = Collective.objects.create(
        category=category, section=Section.objects.first(), title=code, name=code,
    )
    collective.seasons.add(season)
    collective.managers.add(manager)
    return collective


@pytest.fixture
def manager(seeded):
    return make_guide('gruppenleiter')


@pytest.fixture
def events(seeded, manager):
    return make_collective(seeded, 'EVT', manager)


@pytest.fixture
def group(seeded, manager):
    return make_collective(seeded, 'GRE', manager)


def post_session(client, collective):
    return client.post('/api/frontend/sessions/', {
        'collectiveId': collective.pk, 'session': {'startDate': day(NEXT, '07-01')},
    }, format='json')


def test_staff_creates_events(api, events):
    response = post_session(api, events)
    assert response.status_code == 201, response.content


def test_a_manager_cannot_create_events(events, manager):
    response = post_session(client_for(manager), events)
    assert response.status_code == 403
    assert not Session.objects.filter(collective=events).exists()


def test_a_manager_still_creates_dates_of_his_group(group, manager):
    response = post_session(client_for(manager), group)
    assert response.status_code == 201, response.content


def test_a_manager_cannot_edit_events(api, events, manager):
    response = post_session(api, events)
    assert response.status_code == 201, response.content
    session_id = response.json()['id']
    client = client_for(manager)
    body = client.get(f'/api/frontend/sessions/{session_id}/').json()
    response = client.put(f'/api/frontend/sessions/{session_id}/', body, format='json')
    assert response.status_code == 403


def test_a_manager_cannot_move_a_date_into_the_events(api, events, group, manager):
    client = client_for(manager)
    response = post_session(client, group)
    assert response.status_code == 201, response.content
    session_id = response.json()['id']
    body = client.get(f'/api/frontend/sessions/{session_id}/').json()
    body['collectiveId'] = events.pk
    response = client.put(f'/api/frontend/sessions/{session_id}/', body, format='json')
    assert response.status_code == 403
