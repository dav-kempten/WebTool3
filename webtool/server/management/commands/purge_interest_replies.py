# -*- coding: utf-8 -*-
import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from server.interest import KEEP_MONTHS, expired_replies


class Command(BaseCommand):

    help = (
        'Delete the replies to the public questionnaires (InterestReply) that '
        'came in more than {} months ago, as the consent text on the form '
        'promises. Meant to run daily from cron; safe to run any number of '
        'times.'.format(KEEP_MONTHS)
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Only count what would be deleted'
        )
        parser.add_argument(
            '--today', default=None,
            help='Pretend today is this date (YYYY-MM-DD), for tests and dry checks'
        )

    def handle(self, *args, **options):
        now = timezone.now()
        if options['today']:
            try:
                day = datetime.date.fromisoformat(options['today'])
            except ValueError:
                raise CommandError('--today must be YYYY-MM-DD')
            now = timezone.make_aware(datetime.datetime.combine(day, datetime.time()))

        replies = expired_replies(now)
        if options['dry_run']:
            self.stdout.write('would delete {} replies'.format(replies.count()))
            return
        deleted, _ = replies.delete()
        self.stdout.write('deleted {} replies'.format(deleted))
