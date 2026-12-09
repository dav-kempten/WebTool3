# -*- coding: utf-8 -*-
# Emissionsbilanz zur Abrechnung (server/emissions.py): ein JSON-Feld an der
# eingereichten Fassung. Bestehende Abrechnungen bleiben ohne (NULL).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0065_climbing_prices'),
    ]

    operations = [
        migrations.AddField(
            model_name='claimsubmission',
            name='emission',
            field=models.JSONField(blank=True, null=True, verbose_name='Emissionsbilanz'),
        ),
    ]
