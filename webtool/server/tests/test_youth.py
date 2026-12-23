# -*- coding: utf-8 -*-
"""Jugend: Jugendgruppen, Termine mit Jugendbezug und der Bedarf "Jugend on Tour".

Termine einer Jugendgruppe sind immer als Jugend markiert; andere Termine
(etwa Events) bekommen die Markierung von Hand.
"""
import pytest

from server import features
from server.models import Category, Requirement, Season, Session
from server.tests.helpers import THIS, day, post_tour, state
from server.tests.test_events import make_collective, post_session
from server.tests.test_edit_lock import make_guide

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager(seeded):
    return make_guide('jugendleiter')


@pytest.fixture
def youth_group(seeded, manager):
    collective = make_collective(seeded, 'JUG', manager)
    collective.youth = True
    collective.save()
    return collective


@pytest.fixture
def group(seeded, manager):
    return make_collective(seeded, 'GRE', manager)


def created(response):
    assert response.status_code == 201, response.content
    return Session.objects.get(pk=response.json()['id'])


# --- Gruppentermine ---------------------------------------------------------

def test_dates_of_a_youth_group_are_youth_dates(api, youth_group):
    assert created(post_session(api, youth_group)).youth is True


def test_other_dates_are_not(api, group):
    assert created(post_session(api, group)).youth is False


def test_a_date_can_be_marked_by_hand(api, group):
    session = created(post_session(api, group))
    body = api.get(f'/api/frontend/sessions/{session.pk}/').json()
    body['youth'] = True
    response = api.put(f'/api/frontend/sessions/{session.pk}/', body, format='json')
    assert response.status_code == 200, response.content
    session.refresh_from_db()
    assert session.youth is True


def test_a_youth_group_date_cannot_be_unmarked(api, youth_group):
    session = created(post_session(api, youth_group))
    body = api.get(f'/api/frontend/sessions/{session.pk}/').json()
    body['youth'] = False
    api.put(f'/api/frontend/sessions/{session.pk}/', body, format='json')
    session.refresh_from_db()
    assert session.youth is True


def test_a_put_without_the_field_keeps_the_mark(api, group):
    """Ein älteres Frontend kennt das Feld nicht und darf es nicht löschen."""
    session = created(post_session(api, group))
    Session.objects.filter(pk=session.pk).update(youth=True)
    body = api.get(f'/api/frontend/sessions/{session.pk}/').json()
    del body['youth']
    api.put(f'/api/frontend/sessions/{session.pk}/', body, format='json')
    session.refresh_from_db()
    assert session.youth is True


def test_becoming_a_youth_group_marks_the_existing_dates(api, group):
    session = created(post_session(api, group))
    group.youth = True
    group.save()
    session.refresh_from_db()
    assert session.youth is True


def test_the_list_carries_the_mark(api, youth_group):
    session = created(post_session(api, youth_group))
    rows = api.get('/api/frontend/sessions/').json()
    assert next(row for row in rows if row['id'] == session.pk)['youth'] is True


# --- Bedarf "Jugend on Tour" ------------------------------------------------

@pytest.fixture
def skitour(seeded):
    return Category.objects.get(code='SKT')


def youth_tour(api):
    tour = post_tour(api, day(THIS, '03-01'), day(THIS, '02-20'))
    tour.youth_on_tour = True
    tour.save()
    return tour


@pytest.fixture
def youth_category(seeded):
    category = Category.objects.create(code='JOT', name='Jugendtour (Sommer)', order=10, tour=True, summer=True)
    category.seasons.add(seeded)
    return category


def put_tour(api, tour, **changes):
    body = api.get(f'/api/frontend/tours/{tour.pk}/').json()
    body.update(changes)
    response = api.put(f'/api/frontend/tours/{tour.pk}/', body, format='json')
    assert response.status_code == 200, response.content
    tour.refresh_from_db()
    return tour


def test_a_youth_extra_category_makes_youth_on_tour(api, seeded, youth_category):
    tour = post_tour(api, day(THIS, '03-01'), day(THIS, '02-20'))
    assert tour.youth_on_tour is False
    assert put_tour(api, tour, categoryIds=[youth_category.pk]).youth_on_tour is True


def test_with_a_youth_category_the_mark_stays(api, seeded, youth_category):
    tour = post_tour(api, day(THIS, '03-01'), day(THIS, '02-20'))
    put_tour(api, tour, categoryIds=[youth_category.pk])
    assert put_tour(api, tour, youthOnTour=False).youth_on_tour is True


def test_without_a_youth_category_the_mark_can_be_removed(api, seeded):
    tour = youth_tour(api)
    assert put_tour(api, tour, youthOnTour=False).youth_on_tour is False


def test_a_tour_can_be_created_as_youth_on_tour(api, seeded, skitour):
    """So legt „Anlegen“ in der Bedarfsanzeige Jugendtouren jeder Kategorie an."""
    response = api.post('/api/frontend/tours/', {
        'category': skitour.pk, 'tour': {'startDate': day(THIS, '03-01')},
        'deadline': {'startDate': day(THIS, '02-20')}, 'guideId': None,
        'skillId': seeded.skill_list.order_by('pk').first().pk,
        'fitnessId': seeded.fitness_list.order_by('pk').first().pk,
        'stateId': state('In Arbeit').pk, 'youthOnTour': True,
    }, format='json')
    assert response.status_code == 201, response.content
    assert Requirement.actual_counts(seeded, Requirement.YOUTH) == {skitour.pk: 1}


def test_only_youth_on_tour_counts(api, seeded, skitour):
    Requirement.objects.create(season=seeded, category=skitour, kind=Requirement.YOUTH, minimum=2)
    youth_tour(api)
    post_tour(api, day(THIS, '03-08'), day(THIS, '02-27'))  # keine Jugendtour

    data = Requirement.overview(seeded, 'youth')
    groups = [g for s in data['sections'] for g in s['groups']]
    assert [g['kind'] for g in groups] == ['youth']
    row = groups[0]['entries'][0]
    assert (row['code'], row['minimum'], row['actual']) == ('SKT', 2, 1)


def test_the_dashboard_shows_youth_on_tour_besides_the_tours(api, seeded, skitour):
    """Eine Jugendtour zählt im Dashboard bei "Jugend on Tour" und bei den Touren."""
    Requirement.objects.create(season=seeded, category=skitour, kind=Requirement.YOUTH, minimum=2)
    Requirement.objects.create(season=seeded, category=skitour, kind=Requirement.TOUR, minimum=5)
    youth_tour(api)

    data = Requirement.overview(seeded)
    groups = {g['kind']: g for s in data['sections'] for g in s['groups']}
    assert list(groups) == ['tour', 'youth']
    assert (groups['youth']['actual'], groups['tour']['actual']) == (1, 1)


def test_the_youth_section_shows_only_youth_on_tour(api, seeded, skitour):
    Requirement.objects.create(season=seeded, category=skitour, kind=Requirement.TOUR, minimum=5)
    youth_tour(api)

    data = Requirement.overview(seeded, 'youth')
    kinds = {g['kind'] for s in data['sections'] for g in s['groups']}
    assert kinds == {'youth'}  # die Jugendtour steht dort ohne Vorgabe


def test_endpoint_takes_the_scope(api, seeded):
    response = api.get('/api/frontend/requirements/?scope=youth')
    assert response.status_code == 200
    assert api.get('/api/frontend/requirements/?scope=quatsch').status_code == 400


# --- Schalter "Jugend" ------------------------------------------------------

@pytest.fixture
def planning_season(seeded):
    return Season.for_year(Requirement.program_year())


def dashboard_kinds(api, query=''):
    body = api.get('/api/frontend/requirements/' + query).json()
    return {g['kind'] for s in body['sections'] for g in s['groups']}


def test_without_the_switch_youth_stays_out_of_the_endpoint(api, planning_season, skitour):
    Requirement.objects.create(season=planning_season, category=skitour, kind=Requirement.YOUTH, minimum=2)
    Requirement.objects.create(season=planning_season, category=skitour, kind=Requirement.TOUR, minimum=5)

    assert dashboard_kinds(api) == {'tour'}
    assert dashboard_kinds(api, '?scope=youth') == set()


def test_with_the_switch_the_dashboard_lists_youth(api, planning_season, skitour):
    features.switch(features.YOUTH, True, None)
    Requirement.objects.create(season=planning_season, category=skitour, kind=Requirement.YOUTH, minimum=2)
    Requirement.objects.create(season=planning_season, category=skitour, kind=Requirement.TOUR, minimum=5)

    assert dashboard_kinds(api) == {'tour', 'youth'}
    assert dashboard_kinds(api, '?scope=youth') == {'youth'}
