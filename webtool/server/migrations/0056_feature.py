# -*- coding: utf-8 -*-
# Schalter für Funktionen im Beta-Test (server/features.py).
#
# Von Hand auf das neue Modell beschränkt: makemigrations wollte zusätzlich den
# bekannten AlterField-Drift über den gesamten Bestand mitnehmen (siehe 0054).

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('server', '0055_event_overnight'),
    ]

    operations = [
        migrations.CreateModel(
            name='Feature',
            fields=[
                ('key', models.SlugField(max_length=40, primary_key=True, serialize=False, verbose_name='Schlüssel')),
                ('enabled', models.BooleanField(default=False, verbose_name='Aktiv')),
                ('updated', models.DateTimeField(auto_now=True, verbose_name='Geändert')),
                ('updated_by', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='Geändert von',
                )),
            ],
            options={
                'verbose_name': 'Beta-Funktion',
                'verbose_name_plural': 'Beta-Funktionen',
                'ordering': ('key',),
            },
        ),
    ]
