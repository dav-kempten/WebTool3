# -*- coding: utf-8 -*-
"""Schalter für Funktionen im Beta-Test (server/features.py)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from server import features
from server.models import Feature

pytestmark = pytest.mark.django_db

URL = '/api/frontend/features/'


def client_for(**flags):
    user = get_user_model().objects.create_user(
        'u{}'.format(get_user_model().objects.count()), 'u@example.org', 'x', **flags
    )
    client = APIClient(HTTP_HOST='localhost')
    client.force_authenticate(user)
    return client, user


def test_a_feature_without_a_row_is_off():
    assert features.is_enabled(features.CLAIM) is False
    assert features.overview()[0] == dict(
        key='claim', name='Abrechnung',
        description=features.FEATURES[0].description, enabled=False,
    )


def test_unknown_keys_are_refused():
    with pytest.raises(KeyError):
        features.is_enabled('gibtsnicht')


def test_everyone_logged_in_reads_the_switches():
    client, _ = client_for()
    response = client.get(URL)
    assert response.status_code == 200
    assert [f['key'] for f in response.json()] == ['claim', 'youth', 'group-on-tour']


def test_anonymous_reads_nothing():
    assert APIClient(HTTP_HOST='localhost').get(URL).status_code == 403


@pytest.mark.parametrize('flags', [{}, {'is_staff': True}])
def test_only_the_administrator_switches(flags):
    client, _ = client_for(**flags)
    assert client.patch(URL + 'claim/', {'enabled': True}, format='json').status_code == 403
    assert features.is_enabled(features.CLAIM) is False


def test_the_administrator_switches_on_and_off():
    client, admin = client_for(is_superuser=True, is_staff=True)

    response = client.patch(URL + 'claim/', {'enabled': True}, format='json')
    assert response.status_code == 200
    assert response.json()['enabled'] is True
    assert features.is_enabled(features.CLAIM) is True
    assert Feature.objects.get(key='claim').updated_by == admin

    client.patch(URL + 'claim/', {'enabled': False}, format='json')
    assert features.is_enabled(features.CLAIM) is False


def test_switching_an_unknown_feature_is_not_found():
    client, _ = client_for(is_superuser=True, is_staff=True)
    assert client.patch(URL + 'gibtsnicht/', {'enabled': True}, format='json').status_code == 404

