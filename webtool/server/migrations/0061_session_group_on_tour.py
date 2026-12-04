# -*- coding: utf-8 -*-
# "Gruppe on Tour": ein Gruppentermin öffnet sich ab einem Datum auch für
# Teilnehmende außerhalb der Gruppe.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0060_youth_by_category'),
    ]

    operations = [
        migrations.AddField(
            model_name='session',
            name='group_on_tour',
            field=models.BooleanField(
                default=False, verbose_name='Gruppe on Tour',
                help_text='Der Termin steht auch Teilnehmenden außerhalb der Gruppe offen',
            ),
        ),
        migrations.AddField(
            model_name='session',
            name='open_from',
            field=models.DateField(
                blank=True, null=True, verbose_name='Offen ab',
                help_text='Ab wann sich auch andere Teilnehmende anschließen können (nur mit „Gruppe on Tour“)',
            ),
        ),
    ]
