# -*- coding: utf-8 -*-
"""Buchungsstart getrennt für Touren und Kurse.

enable_tour_booking und enable_instruction_booking schalten jeweils nur ihre Art von
"Noch nicht buchbar" auf "Veröffentlicht", begrenzt auf Winter- oder
Sommerkategorien.
"""
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from server.models import Instruction, Tour
from server.tests.helpers import NEXT, day, post_course, post_tour

BLOCKED = 'Noch nicht buchbar'


def run(command, *args):
    out = StringIO()
    call_command(command, *args, stdout=out)
    return out.getvalue()


def state_of(row):
    return type(row).objects.get(pk=row.pk).state.name


@pytest.fixture
def winter_course(course_topic):
    course_topic.category.winter = True
    course_topic.category.save()
    return course_topic


def test_tour_booking_opens_only_tours(api, winter_course):
    tour = post_tour(api, day(NEXT, '02-01'), day(NEXT, '01-15'), state_name=BLOCKED)  # SKT: winter
    course = post_course(api, winter_course, day(NEXT, '02-10'), state_name=BLOCKED)

    output = run('enable_tour_booking', 'winter')

    assert state_of(tour) == 'Veröffentlicht'
    assert state_of(course) == BLOCKED
    assert '1 winter tours opened for booking' in output


def test_instruction_booking_opens_only_instructions(api, winter_course):
    tour = post_tour(api, day(NEXT, '02-01'), day(NEXT, '01-15'), state_name=BLOCKED)
    course = post_course(api, winter_course, day(NEXT, '02-10'), state_name=BLOCKED)

    output = run('enable_instruction_booking', 'Winter')

    assert state_of(course) == 'Veröffentlicht'
    assert state_of(tour) == BLOCKED
    assert '1 winter instructions opened for booking' in output


def test_other_season_and_other_states_stay(api):
    blocked = post_tour(api, day(NEXT, '02-01'), day(NEXT, '01-15'), state_name=BLOCKED)
    working = post_tour(api, day(NEXT, '02-08'), day(NEXT, '01-20'))

    run('enable_tour_booking', 'summer')
    assert state_of(blocked) == BLOCKED

    run('enable_tour_booking', 'winter')
    assert state_of(blocked) == 'Veröffentlicht'
    assert state_of(working) == 'In Arbeit'


def test_dry_run_changes_nothing(api):
    tour = post_tour(api, day(NEXT, '02-01'), day(NEXT, '01-15'), state_name=BLOCKED)

    output = run('enable_tour_booking', 'winter', '--dry-run')

    assert state_of(tour) == BLOCKED
    assert str(Tour.objects.get(pk=tour.pk).tour.reference) in output
    assert 'would be opened' in output


def test_unknown_season_is_rejected(seeded):
    with pytest.raises(CommandError):
        run('enable_instruction_booking', 'herbst')
