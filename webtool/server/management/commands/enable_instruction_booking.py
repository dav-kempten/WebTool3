# -*- coding: utf-8 -*-
"""Buchungsstart für Kurse freischalten.

Setzt alle Kurse der gewählten Jahreszeit von "Noch nicht buchbar" auf
"Veröffentlicht". Touren bleiben unberührt, die schaltet enable_tour_booking frei --
der Buchungsstart liegt für Touren und Kurse auf zwei Terminen.

Aufruf (aus webtool/, auf dem Server mit der manage.py-Umgebung):

    python manage.py enable_instruction_booking winter             # Winterkategorien
    python manage.py enable_instruction_booking summer             # Sommerkategorien
    python manage.py enable_instruction_booking winter --dry-run   # nur auflisten, nichts ändern

Ob eine Kategorie zu Winter oder Sommer zählt, steht an der Kategorie
(Felder winter/summer). Andere Zustände (In Arbeit, Freigegeben, ...) werden
nicht angefasst. Die Ausgabe listet jeden freigeschalteten Buchungscode und
am Ende die Anzahl. Ein mehrfacher Aufruf schadet nicht: was schon
veröffentlicht ist, wird übersprungen.

Per Cron zum Buchungsstart, z. B. am 15.10. um 18:00:

    0 18 15 10 * cd .../webtool && python manage.py enable_instruction_booking winter
"""
from django.core.management.base import BaseCommand

from server.models import Instruction

from ._booking import add_season_argument, enable


class Command(BaseCommand):
    help = 'Open booking for instructions: "Noch nicht buchbar" -> "Veröffentlicht", winter or summer categories'

    def add_arguments(self, parser):
        add_season_argument(parser)

    def handle(self, *args, **options):
        enable(self, Instruction, 'instruction', 'instructions', options['season'], options['dry_run'])
