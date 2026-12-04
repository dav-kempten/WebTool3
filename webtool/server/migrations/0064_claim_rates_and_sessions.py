# -*- coding: utf-8 -*-
# Abrechnungssätze im Django-Admin (ClaimRates, ein Stand je "gültig ab") und
# Abrechnung von Gruppenterminen (ClaimSubmission.session, Art "session").
# Der erste Stand sind die Sätze, die bis hierher fest in server/claims.py standen.

import datetime
from decimal import Decimal

import django.db.models.deletion
from django.db import migrations, models


def rate(name, default, decimals=2):
    return models.DecimalField(name, max_digits=7, decimal_places=decimals, default=Decimal(default))


def first_rates(apps, schema_editor):
    ClaimRates = apps.get_model('server', 'ClaimRates')
    if not ClaimRates.objects.exists():
        ClaimRates.objects.create(
            valid_from=datetime.date(2025, 8, 1),
            name='Abrechnungsleitfaden der Sektion, Stand August 2025; Formular Version 1/2026',
        )


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0063_claim_receipts'),
    ]

    operations = [
        migrations.CreateModel(
            name='ClaimRates',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('valid_from', models.DateField(help_text='Gilt für Veranstaltungen ab diesem Tag', unique=True,
                                                verbose_name='Gültig ab')),
                ('name', models.CharField(
                    help_text='Steht in der Fußzeile des PDFs, z. B. "Abrechnungsleitfaden der Sektion, Stand August '
                              '2025; Formular Version 1/2026"',
                    max_length=200, verbose_name='Grundlage')),
                ('tour_short', rate('Tour/Gruppentermin bis 6 Std.', '25')),
                ('tour_long', rate('Tour/Gruppentermin ab 6 Std.', '40')),
                ('course_1_hourly', rate('Kat. I: je Std. bis 3 Std.', '7')),
                ('course_1_short', rate('Kat. I: bis 6 Std.', '20')),
                ('course_1_long', rate('Kat. I: ab 6 Std.', '35')),
                ('course_2_hourly', rate('Kat. II: je Std. bis 3 Std.', '9')),
                ('course_2_short', rate('Kat. II: bis 6 Std.', '30')),
                ('course_2_long', rate('Kat. II: ab 6 Std.', '55')),
                ('course_3_hourly', rate('Kat. III: je Std. bis 3 Std.', '11')),
                ('course_3_short', rate('Kat. III: bis 6 Std.', '40')),
                ('course_3_long', rate('Kat. III: ab 6 Std.', '70')),
                ('course_4_hourly', rate('Kat. IV: je Std. bis 3 Std.', '13')),
                ('course_4_short', rate('Kat. IV: bis 6 Std.', '50')),
                ('course_4_long', rate('Kat. IV: ab 6 Std.', '85')),
                ('preliminary', rate('Vorbesprechung (Kurs)', '10')),
                ('night_flat', rate('Übernachtung pauschal', '25')),
                ('night_max', rate('Übernachtung mit Beleg höchstens', '50')),
                ('km_car', rate('PKW je km', '0.20')),
                ('km_bike', rate('Fahrrad je km', '0.15')),
                ('km_passenger', rate('Leiter als Mitfahrer je km', '0.07')),
                ('bahncard25', rate('Bahn mit BahnCard 25 (Faktor)', '1.05', decimals=3)),
                ('bahncard50', rate('Bahn mit BahnCard 50 (Faktor)', '1.10', decimals=3)),
            ],
            options={'verbose_name': 'Abrechnungssätze', 'verbose_name_plural': 'Abrechnungssätze',
                     'ordering': ('-valid_from',)},
        ),
        migrations.RunPython(first_rates, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='claimsubmission',
            name='kind',
            field=models.CharField(choices=[('tour', 'Tour'), ('course', 'Kurs'), ('session', 'Gruppentermin')],
                                   max_length=8, verbose_name='Art'),
        ),
        migrations.AddField(
            model_name='claimsubmission',
            name='session',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='claim_submissions', to='server.session',
                                    verbose_name='Gruppentermin'),
        ),
    ]
