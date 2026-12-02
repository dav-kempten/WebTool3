# -*- coding: utf-8 -*-
"""Shared code for enable_tour_booking and enable_instruction_booking.

Booking opens on two dates: tours on one, instructions on another. Each command
moves the events of its kind from "Noch nicht buchbar" to "Veröffentlicht",
limited to the winter or summer categories like enable_booking.
Usage: see the docstrings of the two commands.
"""
from django.core.management.base import CommandError

from server.models import State

BLOCKED = 'Noch nicht buchbar'
PUBLISHED = 'Veröffentlicht'
SEASONS = ('winter', 'summer')


def add_season_argument(parser):
    parser.add_argument('season', type=str.lower, choices=SEASONS,
                        help='winter or summer: which categories to open')
    parser.add_argument('--dry-run', action='store_true',
                        help='only list the events, change nothing')


def state(name):
    try:
        return State.objects.get(name=name, seasons__current=True)
    except (State.DoesNotExist, State.MultipleObjectsReturned):
        raise CommandError('No unique state "{}" in the current season'.format(name))


def enable(command, model, event_field, label, season, dry_run):
    """Publish every `model` row whose category belongs to `season` and whose
    state is "Noch nicht buchbar". `event_field` names the main event
    ('tour' or 'instruction')."""
    published = state(PUBLISHED)
    category = '{}__reference__category__{}'.format(event_field, season)
    rows = (model.objects
            .filter(state__name=BLOCKED, **{category: True})
            .select_related('{}__reference'.format(event_field)))

    count = 0
    for row in rows:
        command.stdout.write('  {}'.format(getattr(row, event_field).reference))
        if not dry_run:
            row.state = published
            row.save()
        count += 1

    verb = 'would be opened' if dry_run else 'opened for booking'
    command.stdout.write(command.style.SUCCESS(
        '{} {} {} {}'.format(count, season, label, verb)))
