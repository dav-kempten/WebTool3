# -*- coding: utf-8 -*-
# Abrechnungen in der Geschäftsstelle: Bearbeitungsstand, Bearbeiter, Rückfrage,
# Datum der Veranstaltung und die Historie (ClaimEvent). Die Historie der schon
# eingereichten Abrechnungen wird aus ihren Zeitstempeln nachgetragen.

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def event_date(submission):
    if submission.blank:
        begin = (submission.data or {}).get('eventBegin')
        if begin:
            try:
                import datetime
                return datetime.date.fromisoformat(str(begin)[:10])
            except ValueError:
                return None
        return None
    activity = submission.tour if submission.kind == 'tour' else submission.instruction
    if activity is None:
        return None
    event = activity.tour if submission.kind == 'tour' else activity.instruction
    return event.start_date if event else None


def backfill(apps, schema_editor):
    ClaimSubmission = apps.get_model('server', 'ClaimSubmission')
    ClaimEvent = apps.get_model('server', 'ClaimEvent')
    Guide = apps.get_model('server', 'Guide')

    for submission in ClaimSubmission.objects.exclude(status='pending').defer('pdf'):
        submission.event_date = event_date(submission)
        submission.stage = 'paid' if submission.paid else 'approved' if submission.approved else 'submitted'
        submission.save(update_fields=['event_date', 'stage'])

        trainer = Guide.objects.filter(pk=submission.guide_id).values_list('user_id', flat=True).first()
        if submission.confirmed:
            ClaimEvent.objects.create(submission=submission, action='submitted', user_id=trainer,
                                      created=submission.confirmed,
                                      text='Fassung {}'.format(submission.version or 1))
        if submission.approved:
            ClaimEvent.objects.create(submission=submission, action='approve', user_id=submission.approved_by_id,
                                      created=submission.approved)
        if submission.paid:
            ClaimEvent.objects.create(submission=submission, action='pay', user_id=submission.paid_by_id,
                                      created=submission.paid)


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('server', '0061_session_group_on_tour'),
    ]

    operations = [
        migrations.AddField(
            model_name='claimsubmission',
            name='stage',
            field=models.CharField(
                choices=[('submitted', 'Eingereicht'), ('working', 'In Bearbeitung'), ('query', 'Rückfrage'),
                         ('approved', 'Geprüft'), ('paid', 'Ausgezahlt')],
                default='submitted', max_length=10, verbose_name='Bearbeitungsstand',
            ),
        ),
        migrations.AddField(
            model_name='claimsubmission',
            name='handler',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+',
                to=settings.AUTH_USER_MODEL, verbose_name='In Bearbeitung von',
            ),
        ),
        migrations.AddField(
            model_name='claimsubmission',
            name='query',
            field=models.TextField(blank=True, default='', verbose_name='Rückfrage'),
        ),
        migrations.AddField(
            model_name='claimsubmission',
            name='event_date',
            field=models.DateField(blank=True, null=True, verbose_name='Veranstaltung am'),
        ),
        migrations.CreateModel(
            name='ClaimEvent',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('action', models.CharField(
                    choices=[('submitted', 'Eingereicht'), ('take', 'Übernommen'), ('release', 'Freigegeben'),
                             ('query', 'Rückfrage'), ('unquery', 'Rückfrage zurückgenommen'),
                             ('approve', 'Geprüft'), ('unapprove', 'Geprüft zurückgenommen'),
                             ('pay', 'Ausgezahlt'), ('unpay', 'Ausgezahlt zurückgenommen'), ('note', 'Notiz')],
                    max_length=10, verbose_name='Aktion',
                )),
                ('created', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Zeitpunkt')),
                ('text', models.TextField(blank=True, default='', verbose_name='Text')),
                ('internal', models.BooleanField(default=False, verbose_name='Intern')),
                ('submission', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='events',
                    to='server.claimsubmission', verbose_name='Fassung',
                )),
                ('user', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+',
                    to=settings.AUTH_USER_MODEL, verbose_name='Von',
                )),
            ],
            options={
                'verbose_name': 'Historie einer Abrechnung',
                'verbose_name_plural': 'Historie der Abrechnungen',
                'ordering': ('created', 'pk'),
            },
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
