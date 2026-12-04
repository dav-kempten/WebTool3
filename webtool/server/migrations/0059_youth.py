# -*- coding: utf-8 -*-
# Jugend: Markierung an Gruppe und Gruppentermin, Bedarfsart "Jugend on Tour".

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0058_claimsubmission_blank'),
    ]

    operations = [
        migrations.AddField(
            model_name='collective',
            name='youth',
            field=models.BooleanField(
                db_index=True, default=False, verbose_name='Jugend',
                help_text='Gruppe der Jugend: ihre Termine sind immer als Jugend markiert '
                          'und erscheinen im WebTool im Abschnitt „Jugend“',
            ),
        ),
        migrations.AddField(
            model_name='session',
            name='youth',
            field=models.BooleanField(
                db_index=True, default=False, verbose_name='Jugend',
                help_text='Termin mit Jugendbezug, erscheint im Abschnitt „Jugend“. '
                          'Bei Terminen einer Jugendgruppe immer gesetzt',
            ),
        ),
        migrations.AlterField(
            model_name='requirement',
            name='kind',
            field=models.CharField(
                choices=[('instruction', 'Kurs'), ('tour', 'Tour'), ('youth', 'Jugend on Tour')],
                db_index=True, default='tour', help_text='Zählt der Bedarf Kurse oder Touren?',
                max_length=11, verbose_name='Art',
            ),
        ),
    ]
