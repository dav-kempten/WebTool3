# -*- coding: utf-8 -*-
# Touren mit einer Jugendkategorie (Jugendtour Sommer/Winter, Jugend-
# Erlebnisfreizeit), auch als Zusatzkategorie, sind "Jugend on Tour". Bisher
# setzte das WebTool die Markierung nur für die Hauptkategorie beim Anlegen.

from django.db import migrations
from django.db.models import Q


def mark_youth_tours(apps, schema_editor):
    Tour = apps.get_model('server', 'Tour')
    youth = Q(tour__reference__category__name__contains='Jugend') | Q(categories__name__contains='Jugend')
    ids = list(
        Tour.objects.filter(youth, deprecated=False, youth_on_tour=False)
        .values_list('pk', flat=True).distinct()
    )
    Tour.objects.filter(pk__in=ids).update(youth_on_tour=True)


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0059_youth'),
    ]

    operations = [
        migrations.RunPython(mark_youth_tours, migrations.RunPython.noop),
    ]
