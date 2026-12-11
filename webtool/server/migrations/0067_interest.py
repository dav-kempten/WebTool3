# Von Hand geschrieben: makemigrations nähme die alten Abweichungen der
# übrigen Modelle (id als BigAutoField u. a.) mit.
import datetime

from django.conf import settings
from django.db import migrations, models
from django.utils import timezone

import server.models.interest


def climbing_group(apps, schema_editor):
    """Der erste Fragebogen: die neue Klettergruppe für Erwachsene; der Schlüssel ist je Datenbank neu."""
    InterestForm = apps.get_model('server', 'InterestForm')
    InterestForm.objects.create(
        key=server.models.interest.new_key(),
        kind='climbing-group',
        name='Klettergruppe für Erwachsene',
        recipient=settings.SUPPORT_RECIPIENTS[0],
        first_meeting=timezone.make_aware(datetime.datetime(2027, 2, 4, 19, 0)),
        schedule='Immer donnerstags, 19–21 Uhr',
    )


class Migration(migrations.Migration):

    dependencies = [
        ('server', '0066_claim_emission'),
    ]

    operations = [
        migrations.CreateModel(
            name='InterestForm',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(default=server.models.interest.new_key, help_text='Teil des Links. Wer ihn ändert, macht den alten Link ungültig.', max_length=40, unique=True, verbose_name='Schlüssel')),
                ('kind', models.SlugField(help_text='Welcher Fragebogen im WebTool gezeigt wird, z. B. "climbing-group".', max_length=40, verbose_name='Fragebogen')),
                ('name', models.CharField(max_length=100, verbose_name='Bezeichnung')),
                ('recipient', models.EmailField(default=server.models.interest.default_recipient, help_text='Jede Antwort geht von django@dav-kempten.de an diese Adresse.', max_length=254, verbose_name='Antworten an')),
                ('first_meeting', models.DateTimeField(blank=True, help_text='Erscheint erst nach dem Abschicken.', null=True, verbose_name='Erster Termin')),
                ('schedule', models.CharField(blank=True, help_text='Erscheint erst nach dem Abschicken, z. B. "Immer donnerstags, 19–21 Uhr".', max_length=100, verbose_name='Regeltermin')),
                ('active', models.BooleanField(default=True, help_text='Geschlossen zeigt der Link nur einen Hinweis.', verbose_name='Offen')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='Angelegt')),
            ],
            options={
                'verbose_name': 'Fragebogen für Interessierte',
                'verbose_name_plural': 'Fragebögen für Interessierte',
                'ordering': ('-created',),
            },
        ),
        migrations.CreateModel(
            name='InterestReply',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='Eingegangen')),
                ('first_name', models.CharField(max_length=60, verbose_name='Vorname')),
                ('last_name', models.CharField(max_length=60, verbose_name='Nachname')),
                ('email', models.EmailField(max_length=254, verbose_name='E-Mail')),
                ('phone', models.CharField(blank=True, max_length=40, verbose_name='Telefon')),
                ('answers', models.JSONField(default=dict, verbose_name='Antworten')),
                ('mailed', models.BooleanField(default=False, help_text='Aus, wenn die Mail nicht rausging.', verbose_name='Gemailt')),
                ('form', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='replies', to='server.interestform', verbose_name='Fragebogen')),
            ],
            options={
                'verbose_name': 'Antwort auf einen Fragebogen',
                'verbose_name_plural': 'Antworten auf Fragebögen',
                'ordering': ('-created',),
            },
        ),
        migrations.RunPython(climbing_group, migrations.RunPython.noop),
    ]
