# -*- coding: utf-8 -*-
# Abrechnung Kletterschule: Preisliste im Django-Admin (ClimbingPrices mit ihren
# Posten, ein Stand je "gültig ab") und die Art "climbing" an ClaimSubmission.
# Der erste Stand ist das Formular "Abrechnung Kletterschule", Version 11/2026.

import datetime
from decimal import Decimal

import django.db.models.deletion
from django.db import migrations, models

BASIC = 'mind. JL + Aufbaumodul oder TC oder Kletterbetreuer*in'
ADVANCED = 'mind. TB / TCLS oder vergleichbar'

FIRST_ITEMS = (
    ('Schnupperklettern/-bouldern (1,5h)', '20', 'flat', ''),
    ('Schnupperklettern/-bouldern (2h)', '25', 'flat', ''),
    ('Grundkurs Bouldern', '30', 'flat', ''),
    ('Aufbaukurs Bouldern', '60', 'flat', BASIC),
    ('Grundkurs Klettern (DAV Schein Toprope)', '110', 'flat', BASIC),
    ('Aufbaukurs Klettern (DAV Schein Vorstieg)', '110', 'flat', BASIC),
    ('Sicherungs- und Sturztraining (DAV Schein Update)', '50', 'flat', BASIC),
    ('Grundlagen der Klettertechnik', '200', 'flat', BASIC),
    ('Technikmodul 1', '30', 'flat', ''),
    ('Technikmodul 2', '80', 'flat', BASIC),
    ('Technikmodul 3', '120', 'flat', BASIC),
    ('Techniksnacks', '30', 'flat', BASIC),
    ('Master Class – Kunst des Sicherns', '135', 'flat', ADVANCED),
    ('Master Class – Der nächste Grad', '300', 'flat', ADVANCED),
    ('Kindergeburtstag', '45', 'flat', ''),
    ('Kinder-Kletterkurs (pro Kurstag)', '22', 'day', ''),
    ('Yogakurs', '260', 'flat', ''),
    ('sonstige Kurse nach Aufwand', '12', 'hour', ''),
    ('Ferienprogramm 1/1 Tag', '90', 'day', ''),
    ('Ferienprogramm 1/2 Tag (bis 6 Std.)', '55', 'day', ''),
)


def first_prices(apps, schema_editor):
    ClimbingPrices = apps.get_model('server', 'ClimbingPrices')
    ClimbingPrice = apps.get_model('server', 'ClimbingPrice')
    if ClimbingPrices.objects.exists():
        return
    prices = ClimbingPrices.objects.create(
        valid_from=datetime.date(2026, 11, 1), name='Abrechnung Kletterschule, Version 11/2026')
    for order, (label, amount, unit, requirement) in enumerate(FIRST_ITEMS, 1):
        ClimbingPrice.objects.create(prices=prices, label=label, amount=Decimal(amount), unit=unit,
                                     requirement=requirement, order=order * 10)


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0064_claim_rates_and_sessions'),
    ]

    operations = [
        migrations.CreateModel(
            name='ClimbingPrices',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('valid_from', models.DateField(help_text='Gilt für Kurse ab diesem Tag', unique=True,
                                                verbose_name='Gültig ab')),
                ('name', models.CharField(
                    help_text='Steht in der Fußzeile des PDFs, z. B. "Abrechnung Kletterschule, Version 11/2026"',
                    max_length=200, verbose_name='Grundlage')),
            ],
            options={'verbose_name': 'Preisliste Kletterschule', 'verbose_name_plural': 'Preislisten Kletterschule',
                     'ordering': ('-valid_from',)},
        ),
        migrations.CreateModel(
            name='ClimbingPrice',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('label', models.CharField(
                    help_text='Bleibt der Name über die Stände gleich, finden Korrekturen ihn wieder.',
                    max_length=100, verbose_name='Posten')),
                ('amount', models.DecimalField(decimal_places=2, default=Decimal('0'), max_digits=7,
                                               verbose_name='Betrag')),
                ('unit', models.CharField(choices=[('flat', 'je Kurs (ankreuzen)'), ('hour', 'je Stunde'),
                                                   ('day', 'je Tag')], default='flat', max_length=4,
                                          verbose_name='Einheit')),
                ('requirement', models.CharField(
                    blank=True, default='',
                    help_text='z. B. "mind. JL + Aufbaumodul oder TC oder Kletterbetreuer*in"',
                    max_length=120, verbose_name='Voraussetzung')),
                ('order', models.PositiveSmallIntegerField(default=0, verbose_name='Reihenfolge')),
                ('prices', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items',
                                             to='server.climbingprices', verbose_name='Preisliste')),
            ],
            options={'verbose_name': 'Posten', 'verbose_name_plural': 'Posten', 'ordering': ('order', 'pk'),
                     'unique_together': {('prices', 'label')}},
        ),
        migrations.RunPython(first_prices, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='claimsubmission',
            name='kind',
            field=models.CharField(choices=[('tour', 'Tour'), ('course', 'Kurs'), ('session', 'Gruppentermin'),
                                            ('climbing', 'Kletterschule')],
                                   max_length=8, verbose_name='Art'),
        ),
    ]
