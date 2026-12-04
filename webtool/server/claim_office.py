# -*- coding: utf-8 -*-
"""
Abrechnungen in der Geschäftsstelle (Reiter "Abrechnungen", nur Geschäftsstelle
und Administratoren): Bearbeitungsstand, Rückfragen an den Trainer, Historie,
Sammelaktion "ausgezahlt" und Export für die Buchhaltung.

Ein Vorgang ist die Abrechnung eines Trainers für eine Veranstaltung (bzw. eine
Blanko-Reihe); er wird durch seine neueste Fassung vertreten, die einzige mit
Status "eingereicht". Der Bearbeitungsstand hängt an dieser Fassung:

    eingereicht -> in Bearbeitung -> geprüft -> ausgezahlt
                         |  ^
                         v  |   (Rückfrage zurücknehmen)
                      Rückfrage --(Trainer reicht korrigierte Fassung ein)--> eingereicht

Jeder Schritt landet in der Historie (ClaimEvent), auch das Zurücknehmen.
"""
import csv
import io
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from server import claims
from server.models import ClaimEvent, ClaimSubmission
from server.models.defaults import season_year

logger = logging.getLogger(__name__)

S = ClaimSubmission
E = ClaimEvent

# Aktion -> (erlaubt in diesen Ständen, Text Pflicht)
ACTIONS = {
    E.TAKE: ({S.STAGE_SUBMITTED, S.STAGE_WORKING}, False),
    E.RELEASE: ({S.STAGE_WORKING}, False),
    E.QUERY: ({S.STAGE_SUBMITTED, S.STAGE_WORKING}, True),
    E.UNQUERY: ({S.STAGE_QUERY}, False),
    E.APPROVE: ({S.STAGE_SUBMITTED, S.STAGE_WORKING, S.STAGE_QUERY}, False),
    E.UNAPPROVE: ({S.STAGE_APPROVED}, False),
    E.PAY: ({S.STAGE_APPROVED}, False),
    E.UNPAY: ({S.STAGE_PAID}, False),
    E.NOTE: (None, True),
}

WRONG_STAGE = {
    E.TAKE: 'Übernehmen geht nur, solange die Abrechnung eingereicht oder in Bearbeitung ist.',
    E.RELEASE: 'Freigeben geht nur, solange die Abrechnung in Bearbeitung ist.',
    E.QUERY: 'Eine Rückfrage geht nur, solange die Abrechnung eingereicht oder in Bearbeitung ist.',
    E.UNQUERY: 'Es gibt keine offene Rückfrage.',
    E.APPROVE: 'Diese Abrechnung ist schon geprüft.',
    E.UNAPPROVE: 'Zurücknehmen geht nur bei einer geprüften, noch nicht ausgezahlten Abrechnung.',
    E.PAY: 'Ausgezahlt werden kann nur, was geprüft ist.',
    E.UNPAY: 'Diese Abrechnung ist nicht als ausgezahlt vermerkt.',
}


def require_office(user):
    if not (user and user.is_authenticated and user.is_staff):
        raise PermissionDenied('Das ist der Geschäftsstelle vorbehalten.')


def open_stage(submission):
    """Wohin es nach dem Zurücknehmen geht: zur Bearbeiterin, sonst zurück auf "eingereicht"."""
    return S.STAGE_WORKING if submission.handler_id else S.STAGE_SUBMITTED


def record(submission, action, user, text='', internal=False, when=None):
    return ClaimEvent.objects.create(
        submission=submission, action=action, user=user if user and user.is_authenticated else None,
        text=text, internal=internal, created=when or timezone.now(),
    )


def act(submission, action, user, text=''):
    """Führt einen Schritt aus und schreibt ihn in die Historie. Fragt oder zahlt er, geht eine Mail an den Trainer."""
    if action not in ACTIONS:
        raise ValidationError({'action': 'Unbekannte Aktion.'})
    stages, needs_text = ACTIONS[action]
    text = (text or '').strip()
    if needs_text and not text:
        raise ValidationError({'text': 'Bitte einen Text angeben.'})
    if submission.status != S.SUBMITTED:
        raise ValidationError({'detail': 'Diese Fassung ist ersetzt; bearbeitet wird die neueste.'})
    if stages is not None and submission.stage not in stages:
        raise ValidationError({'detail': WRONG_STAGE[action]})

    now = timezone.now()
    fields = ['stage']
    if action == E.TAKE:
        submission.handler, submission.stage = user, S.STAGE_WORKING
        fields.append('handler')
    elif action == E.RELEASE:
        submission.handler, submission.stage = None, S.STAGE_SUBMITTED
        fields.append('handler')
    elif action == E.QUERY:
        submission.query, submission.stage = text, S.STAGE_QUERY
        fields.append('query')
    elif action == E.UNQUERY:
        submission.query, submission.stage = '', open_stage(submission)
        fields.append('query')
    elif action == E.APPROVE:
        submission.approved, submission.approved_by = now, user
        submission.query, submission.stage = '', S.STAGE_APPROVED
        fields += ['approved', 'approved_by', 'query']
    elif action == E.UNAPPROVE:
        submission.approved, submission.approved_by = None, None
        submission.stage = open_stage(submission)
        fields += ['approved', 'approved_by']
    elif action == E.PAY:
        submission.paid, submission.paid_by, submission.stage = now, user, S.STAGE_PAID
        fields += ['paid', 'paid_by']
    elif action == E.UNPAY:
        submission.paid, submission.paid_by, submission.stage = None, None, S.STAGE_APPROVED
        fields += ['paid', 'paid_by']

    if action != E.NOTE:
        submission.save(update_fields=fields)
    record(submission, action, user, text, internal=action == E.NOTE, when=now)

    # Wie beim Einreichen: scheitert die Mail, bleibt der Schritt trotzdem gespeichert.
    if action == E.QUERY:
        send_query(submission, text)
    elif action == E.PAY:
        send_paid(submission)
    return submission


def sync_marks(submission, user, approved, paid):
    """
    Der alte Weg der Dashboard-Karte (PATCH approved/paid), auch für ersetzte
    Fassungen: setzt die Vermerke, schreibt die Historie und hält den Stand
    der neuesten Fassung in Ordnung.
    """
    now = timezone.now()
    events = []
    if paid is False and submission.paid is not None:
        submission.paid, submission.paid_by = None, None
        events.append(E.UNPAY)
    if approved and submission.approved is None:
        submission.approved, submission.approved_by = now, user
        events.append(E.APPROVE)
    elif approved is False and submission.approved is not None:
        submission.approved, submission.approved_by = None, None
        events.append(E.UNAPPROVE)
    if paid and submission.paid is None:
        submission.paid, submission.paid_by = now, user
        events.append(E.PAY)

    if submission.paid:
        submission.stage = S.STAGE_PAID
    elif submission.approved:
        submission.stage = S.STAGE_APPROVED
        submission.query = ''
    elif submission.stage in (S.STAGE_APPROVED, S.STAGE_PAID):
        submission.stage = open_stage(submission)
    submission.save(update_fields=['approved', 'approved_by', 'paid', 'paid_by', 'stage', 'query'])
    for action in events:
        record(submission, action, user, when=now)
    if E.PAY in events and submission.status == S.SUBMITTED:
        send_paid(submission)
    return submission


def carry_over(submission, previous):
    """Eine neue Fassung fängt bei "eingereicht" an; die Bearbeiterin bleibt."""
    submission.stage = S.STAGE_SUBMITTED
    submission.query = ''
    submission.handler_id = previous.handler_id if previous is not None else None


# --- Mails an den Trainer ---------------------------------------------------------

def office_address():
    recipients = list(settings.CLAIM_RECIPIENTS)
    return recipients[:1]


def send_to_trainer(submission, subject, lines):
    message = EmailMessage(
        subject='{} {}'.format(settings.CLAIM_SUBJECT_PREFIX, subject),
        body='\n'.join(['Hallo {},'.format(submission.trainer_name), ''] + lines + [
            '', 'Dein WebTool der Sektion Allgäu-Kempten']),
        from_email=settings.CLAIM_FROM_EMAIL,
        to=[submission.code_email],
        reply_to=office_address(),
    )
    try:
        message.send(fail_silently=False)
        return True
    except Exception:
        logger.exception('Mail zur Abrechnung %s an %s fehlgeschlagen', submission.pk, submission.code_email)
        return False


def event_label(submission):
    return '{} "{}"'.format(submission.reference or 'Blanko', submission.title)


def send_query(submission, text):
    return send_to_trainer(submission, 'Rückfrage zu deiner Abrechnung {}'.format(submission.reference), [
        'die Geschäftsstelle hat eine Rückfrage zu deiner Abrechnung für {} (Fassung {}):'.format(
            event_label(submission), submission.version),
        '',
        *['    ' + line for line in text.splitlines()],
        '',
        'Bitte öffne die Abrechnung im WebTool, korrigiere sie und reiche sie noch einmal ein. '
        'Die neue Fassung ersetzt dann die alte. Bei Fragen antworte einfach auf diese Mail.',
    ])


def send_paid(submission):
    return send_to_trainer(submission, 'Ausgezahlt: deine Abrechnung {}'.format(submission.reference), [
        'deine Abrechnung für {} (Fassung {}) über {} ist ausgezahlt; '
        'das Geld ist auf dem Weg zu deinem Konto.'.format(
            event_label(submission), submission.version, euro(submission.total)),
    ])


def euro(value):
    return '{:,.2f} €'.format(value).replace(',', 'X').replace('.', ',').replace('X', '.')


# --- Vorgänge und Historie ------------------------------------------------------

def name_of(user):
    return (user.get_full_name() or user.get_username()) if user else ''


def process_of(submission):
    """Alle Fassungen des Vorgangs, zu dem diese gehört."""
    queryset = ClaimSubmission.objects.exclude(status=S.PENDING).filter(guide=submission.guide)
    if submission.blank:
        return queryset.filter(blank=True, series=submission.series or submission.pk)
    return queryset.filter(blank=False, kind=submission.kind,
                           tour=submission.tour, instruction=submission.instruction, session=submission.session)


class ProcessSerializer(serializers.ModelSerializer):
    """Eine Zeile der Tabelle: die neueste Fassung eines Vorgangs."""

    eventId = serializers.SerializerMethodField()
    trainerId = serializers.IntegerField(source='guide_id', read_only=True)
    trainerName = serializers.CharField(source='trainer_name', read_only=True)
    memberId = serializers.SerializerMethodField()
    handlerId = serializers.IntegerField(source='handler_id', read_only=True)
    handlerName = serializers.SerializerMethodField()
    eventDate = serializers.DateField(source='event_date', read_only=True)
    season = serializers.SerializerMethodField()
    approvedBy = serializers.SerializerMethodField()
    paidBy = serializers.SerializerMethodField()

    class Meta:
        model = ClaimSubmission
        fields = (
            'id', 'kind', 'blank', 'eventId', 'reference', 'title', 'eventDate', 'season',
            'trainerId', 'trainerName', 'memberId', 'version', 'total', 'confirmed',
            'stage', 'handlerId', 'handlerName', 'query',
            'approved', 'approvedBy', 'paid', 'paidBy',
        )

    def get_eventId(self, obj):
        return getattr(obj, claims.EVENT_FIELD[obj.kind] + '_id')

    def get_memberId(self, obj):
        return (obj.data or {}).get('memberId') or ''

    def get_handlerName(self, obj):
        return name_of(obj.handler)

    def get_season(self, obj):
        return season_year(obj.event_date) if obj.event_date else None

    def get_approvedBy(self, obj):
        return name_of(obj.approved_by)

    def get_paidBy(self, obj):
        return name_of(obj.paid_by)


def processes():
    return ClaimSubmission.objects.filter(status=S.SUBMITTED).select_related(
        'handler', 'approved_by', 'paid_by').defer('pdf').order_by('-confirmed')


def pending_count():
    """Für den Zähler am Reiter: was noch niemand angefasst hat."""
    return ClaimSubmission.objects.filter(status=S.SUBMITTED, stage=S.STAGE_SUBMITTED).count()


def history(submission):
    """Fassungen und Historie des Vorgangs, neueste zuerst."""
    versions = list(process_of(submission).select_related('approved_by', 'paid_by')
                    .defer('pdf').order_by('-version'))
    events = ClaimEvent.objects.filter(submission__in=versions).select_related('user', 'submission') \
        .order_by('-created', '-pk')
    return dict(
        versions=[dict(id=v.pk, version=v.version, status=v.status, total=str(v.total),
                       confirmed=v.confirmed, stage=v.stage) for v in versions],
        events=[dict(id=e.pk, action=e.action, label=e.get_action_display(), user=name_of(e.user),
                     created=e.created, text=e.text, internal=e.internal, version=e.submission.version)
                for e in events],
    )


# --- Sammelaktion und Export --------------------------------------------------------

def ids_of(request):
    ids = request.data.get('ids')
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        raise ValidationError({'ids': 'Bitte mindestens eine Abrechnung auswählen.'})
    return ids


def bulk_paid(request):
    ids = ids_of(request)
    paid, skipped = [], []
    with transaction.atomic():
        for submission in ClaimSubmission.objects.select_for_update().filter(pk__in=ids).defer('pdf'):
            if submission.status != S.SUBMITTED or submission.stage != S.STAGE_APPROVED:
                skipped.append(dict(id=submission.pk, reference=submission.reference,
                                    reason='schon ausgezahlt' if submission.stage == S.STAGE_PAID else 'ersetzt' if submission.status != S.SUBMITTED else 'nicht geprüft'))
                continue
            act(submission, E.PAY, request.user)
            paid.append(submission.pk)
    return dict(paid=paid, skipped=skipped)


EXPORT_COLUMNS = (
    'Vorgang', 'Buchungscode', 'Veranstaltung', 'Art', 'Veranstaltung am', 'Trainer', 'Mitgliedsnummer',
    'IBAN', 'Bank', 'Fassung', 'Betrag', 'Status', 'In Bearbeitung von', 'Eingereicht',
    'Geprüft', 'Geprüft von', 'Ausgezahlt', 'Ausgezahlt von',
)


def local(value, fmt='%d.%m.%Y %H:%M'):
    return timezone.localtime(value).strftime(fmt) if value else ''


def export(request):
    """CSV der ausgewählten Vorgänge, so wie Excel sie öffnet: Semikolon, UTF-8 mit BOM."""
    ids = ids_of(request)
    rows = processes().filter(pk__in=ids)
    out = io.StringIO()
    out.write('﻿')
    writer = csv.writer(out, delimiter=';', lineterminator='\r\n')
    writer.writerow(EXPORT_COLUMNS)
    for s in rows:
        data = s.data or {}
        writer.writerow([
            s.pk, s.reference, s.title, ('Blanko ' if s.blank else '') + s.get_kind_display(),
            s.event_date.strftime('%d.%m.%Y') if s.event_date else '',
            s.trainer_name, data.get('memberId') or '',
            claims.format_iban(data.get('iban') or ''), data.get('bank') or '',
            s.version, '{:.2f}'.format(s.total).replace('.', ','), s.get_stage_display(), name_of(s.handler),
            local(s.confirmed), local(s.approved), name_of(s.approved_by), local(s.paid), name_of(s.paid_by),
        ])
    response = HttpResponse(out.getvalue().encode('utf-8'), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="Abrechnungen_{}.csv"'.format(
        timezone.localdate().isoformat())
    response['Cache-Control'] = 'no-store'
    return response
