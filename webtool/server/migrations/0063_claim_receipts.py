# -*- coding: utf-8 -*-
# Belege zur Abrechnung: hochgeladene Fotos und PDFs, gespeichert als Seitenbilder;
# eine eingereichte Fassung hängt an ihren Belegen (server/receipts.py).

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('server', '0062_claim_office'),
    ]

    operations = [
        migrations.CreateModel(
            name='ClaimReceipt',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('label', models.CharField(blank=True, default='', max_length=80, verbose_name='Beschreibung')),
                ('filename', models.CharField(blank=True, default='', max_length=120, verbose_name='Dateiname')),
                ('created', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Hochgeladen')),
                ('size', models.PositiveIntegerField(default=0, verbose_name='Größe im PDF (geschätzt)')),
                ('thumb', models.BinaryField(editable=False, verbose_name='Vorschau')),
                ('user', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='+',
                    to=settings.AUTH_USER_MODEL, verbose_name='Hochgeladen von',
                )),
            ],
            options={'verbose_name': 'Beleg', 'verbose_name_plural': 'Belege', 'ordering': ('pk',)},
        ),
        migrations.CreateModel(
            name='ClaimReceiptPage',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.PositiveSmallIntegerField(verbose_name='Seite')),
                ('image', models.BinaryField(editable=False, verbose_name='Bild')),
                ('width', models.PositiveIntegerField(verbose_name='Breite (px)')),
                ('height', models.PositiveIntegerField(verbose_name='Höhe (px)')),
                ('receipt', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='pages',
                    to='server.claimreceipt', verbose_name='Beleg',
                )),
            ],
            options={'verbose_name': 'Belegseite', 'verbose_name_plural': 'Belegseiten',
                     'ordering': ('receipt', 'number')},
        ),
        migrations.AddField(
            model_name='claimsubmission',
            name='receipts',
            field=models.ManyToManyField(blank=True, related_name='submissions', to='server.claimreceipt',
                                         verbose_name='Belege'),
        ),
    ]
