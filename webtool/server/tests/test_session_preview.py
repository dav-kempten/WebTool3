# -*- coding: utf-8 -*-
"""
Die Homepage-Vorschau eines Gruppentermins (/api/frontend/sessions/<id>/preview/):
derselbe Inhalt wie in der Client-API, auch solange der Termin unveröffentlicht ist.
"""
import pytest

from server import features
from server.models import Category, Collective, Section, Session
from server.tests.helpers import NEXT, day

pytestmark = pytest.mark.django_db


@pytest.fixture
def session(api, seeded):
    category = Category.objects.create(code='GRX', name='Testgruppe', order=10, collective=True)
    category.seasons.add(seeded)
    collective = Collective.objects.create(
        category=category, section=Section.objects.first(), title='Testgruppe', name='Testgruppe',
    )
    collective.seasons.add(seeded)
    response = api.post('/api/frontend/sessions/', {
        'collectiveId': collective.pk,
        'session': {'startDate': day(NEXT, '03-14')},
    }, format='json')
    assert response.status_code == 201, response.content
    session = Session.objects.get(pk=response.json()['id'])
    event = session.session
    event.name = 'Hüttenabend am Kempter Haus'
    event.description = 'Gemütlicher Abend.'
    event.save()
    return session


def test_preview_shows_what_the_homepage_receives(api, session):
    response = api.get('/api/frontend/sessions/{}/preview/'.format(session.pk))
    assert response.status_code == 200, response.content
    assert response['Cache-Control'] == 'no-store'
    data = response.json()
    assert data['id'] == str(session.session.reference)
    assert data['startDate'] == day(NEXT, '03-14')
    assert data['description'].startswith('<h3>Hüttenabend am Kempter Haus</h3>')
    # The homepage gets no guide, participants or fee for group dates.
    assert data['guide'] is None
    assert data['quantity'] is None
    assert data['admission'] is None


def test_preview_needs_a_login(session):
    from rest_framework.test import APIClient

    response = APIClient(HTTP_HOST='localhost').get('/api/frontend/sessions/{}/preview/'.format(session.pk))
    assert response.status_code in (401, 403)


# --- Gruppe on Tour ---------------------------------------------------------

def preview_text(api, session):
    return api.get('/api/frontend/sessions/{}/preview/'.format(session.pk)).json()['description']


def put_session(api, session, **changes):
    body = api.get('/api/frontend/sessions/{}/'.format(session.pk)).json()
    body.update(changes)
    response = api.put('/api/frontend/sessions/{}/'.format(session.pk), body, format='json')
    assert response.status_code == 200, response.content


@pytest.fixture
def group_on_tour():
    features.switch(features.GROUP_ON_TOUR, True, None)


def test_group_on_tour_with_a_date_shows_the_notice(api, session, group_on_tour):
    put_session(api, session, groupOnTour=True, openFrom=day(NEXT, '02-01'))
    text = preview_text(api, session)
    assert '<strong>Gruppe on Tour:</strong>' in text
    assert 'Ab dem 1. Februar {}'.format(NEXT) in text


def test_the_switch_off_hides_the_notice(api, session):
    put_session(api, session, groupOnTour=True, openFrom=day(NEXT, '02-01'))
    assert 'Gruppe on Tour' not in preview_text(api, session)


@pytest.mark.parametrize('changes', [
    dict(groupOnTour=False, openFrom=None),      # beides leer
    dict(groupOnTour=True, openFrom=None),       # Haken ohne Datum
    dict(groupOnTour=False, openFrom='{}-02-01'),  # Datum ohne Haken
])
def test_without_both_there_is_no_notice(api, session, group_on_tour, changes):
    if changes['openFrom']:
        changes['openFrom'] = changes['openFrom'].format(NEXT)
    put_session(api, session, **changes)
    assert 'Gruppe on Tour' not in preview_text(api, session)
