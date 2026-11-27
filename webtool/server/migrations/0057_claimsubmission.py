# -*- coding: utf-8 -*-
# Eingereichte Abrechnungen (server/submissions.py).
#
# Von Hand auf das neue Modell beschränkt: makemigrations wollte zusätzlich den
# bekannten AlterField-Drift über den gesamten Bestand mitnehmen (siehe 0054).

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('server', '0056_feature'),
    ]

    operations = [
        migrations.CreateModel(
            name='ClaimSubmission',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('tour', 'Tour'), ('course', 'Kurs')], max_length=6, verbose_name='Art')),
                ('reference', models.CharField(max_length=20, verbose_name='Buchungscode')),
                ('title', models.CharField(max_length=200, verbose_name='Veranstaltung')),
                ('trainer_name', models.CharField(max_length=100, verbose_name='Name')),
                ('status', models.CharField(
                    choices=[('pending', 'Wartet auf Bestätigung'), ('submitted', 'Eingereicht'), ('superseded', 'Ersetzt')],
                    default='pending', max_length=12, verbose_name='Status',
                )),
                ('version', models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='Fassung')),
                ('data', models.JSONField(verbose_name='Angaben')),
                ('total', models.DecimalField(decimal_places=2, max_digits=9, verbose_name='Ergebnis')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='Angelegt')),
                ('code_hash', models.CharField(max_length=128, verbose_name='Code (Hash)')),
                ('code_email', models.EmailField(max_length=254, verbose_name='Code gesendet an')),
                ('code_expires', models.DateTimeField(verbose_name='Code gültig bis')),
                ('attempts', models.PositiveSmallIntegerField(default=0, verbose_name='Fehlversuche')),
                ('confirmed', models.DateTimeField(blank=True, null=True, verbose_name='Eingereicht')),
                ('confirmed_from', models.CharField(blank=True, default='', max_length=100, verbose_name='Eingereicht von (IP)')),
                ('pdf', models.BinaryField(blank=True, editable=False, null=True, verbose_name='PDF')),
                ('sha256', models.CharField(blank=True, default='', max_length=64, verbose_name='SHA-256 des PDFs')),
                ('approved', models.DateTimeField(blank=True, null=True, verbose_name='Geprüft')),
                ('paid', models.DateTimeField(blank=True, null=True, verbose_name='Ausgezahlt')),
                ('approved_by', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+',
                    to=settings.AUTH_USER_MODEL, verbose_name='Geprüft von',
                )),
                ('paid_by', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+',
                    to=settings.AUTH_USER_MODEL, verbose_name='Ausgezahlt von',
                )),
                ('guide', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='claim_submissions', to='server.guide', verbose_name='Trainer',
                )),
                ('instruction', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='claim_submissions', to='server.instruction', verbose_name='Kurs',
                )),
                ('tour', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='claim_submissions', to='server.tour', verbose_name='Tour',
                )),
            ],
            options={
                'verbose_name': 'Eingereichte Abrechnung',
                'verbose_name_plural': 'Eingereichte Abrechnungen',
                'ordering': ('-confirmed', '-created'),
            },
        ),
    ]
