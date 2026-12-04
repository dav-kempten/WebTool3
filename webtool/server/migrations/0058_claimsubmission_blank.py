# -*- coding: utf-8 -*-
# Abrechnungen aus dem Blanko-Formular, ohne Veranstaltung im WebTool.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0057_claimsubmission'),
    ]

    operations = [
        migrations.AddField(
            model_name='claimsubmission',
            name='blank',
            field=models.BooleanField(default=False, verbose_name='Blanko'),
        ),
        migrations.AddField(
            model_name='claimsubmission',
            name='series',
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name='Reihe'),
        ),
    ]
