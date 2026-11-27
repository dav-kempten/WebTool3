# -*- coding: utf-8 -*-
"""
Abrechnungen einreichen: statt das PDF auszudrucken und zu unterschreiben,
reicht der Trainer seine Abrechnung im WebTool ein.

1. Er schickt die Angaben aus dem Dialog ab (``request_code``). Das WebTool legt
   eine wartende Einreichung an und mailt einen sechsstelligen Einmalcode an
   die E-Mail-Adresse aus der Mitgliederverwaltung (``user.email``) -- nicht an
   eine Adresse aus dem Dialog. Der Code belegt, dass der Absender das
   Postfach des Trainers kontrolliert; die Anmeldung mit der Mitgliedsnummer
   allein belegt das nicht, die Nummer steht auf dem Ausweis.
2. Mit dem Code bestätigt er (``confirm``). Erst dann entsteht das PDF, mit
   einem Vermerk über das Einreichen statt der Unterschrift; es wird mit seiner
   SHA-256-Prüfsumme gespeichert und geht an die Geschäftsstelle und an ihn.

Eine Korrektur ist eine neue Fassung; die vorige bleibt als "ersetzt" stehen.
Gelöscht wird nichts. Die Geschäftsstelle vermerkt "geprüft" und "ausgezahlt".
"""
import datetime
import hashlib
import json
import logging
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import EmailMessage
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import HttpResponse
from django.template.defaultfilters import date as date_format
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from server import claims, features
from server.models import ClaimSubmission

logger = logging.getLogger(__name__)

CODE_MINUTES = 15
MAX_ATTEMPTS = 5
# Mehr Codes pro Stunde braucht niemand; es schützt das Postfach des Trainers.
MAX_CODES_PER_HOUR = 5


def refuse_while_switched_off():
    if not features.is_enabled(features.CLAIM):
        raise PermissionDenied('Die Abrechnung ist derzeit nicht freigeschaltet.')


def mask(email):
    """j***@dav-kempten.de -- erkennbar für den Trainer, nicht ganz für jeden anderen."""
    local, _, domain = email.partition('@')
    return '{}***@{}'.format(local[:1], domain)


def client_address(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return (forwarded.split(',')[0].strip() or request.META.get('REMOTE_ADDR', ''))[:100]


def euro(value):
    return '{:,.2f} €'.format(value).replace(',', 'X').replace('.', ',').replace('X', '.')


def moment(value):
    return date_format(timezone.localtime(value), 'j.n.Y, H:i') + ' Uhr'


def event_of(activity, kind):
    return activity.tour if kind == 'tour' else activity.instruction


def activity_of(submission):
    return submission.tour if submission.kind == 'tour' else submission.instruction


# --- 1. Code anfordern ----------------------------------------------------------

def request_code(request, activity, kind):
    """POST /api/frontend/{tours,instructions}/<id>/claim/submit/ mit den Angaben des Dialogs."""
    refuse_while_switched_off()
    guide = next((g for g in claims.trainers_of(activity) if g.user_id == request.user.pk), None)
    if guide is None:
        raise PermissionDenied('Einreichen kann nur, wer die Veranstaltung leitet, und nur für sich selbst.')

    serializer = claims.ClaimInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data, trainerId=guide.pk)
    if not data['name'].strip():
        raise ValidationError({'name': 'Bitte den Namen angeben.'})

    email = (request.user.email or '').strip()
    if not email:
        raise ValidationError({'detail': 'Für dich ist keine E-Mail-Adresse hinterlegt. '
                                         'Bitte wende dich an die Geschäftsstelle.'})

    hour_ago = timezone.now() - datetime.timedelta(hours=1)
    if ClaimSubmission.objects.filter(guide=guide, created__gte=hour_ago).count() >= MAX_CODES_PER_HOUR:
        return Response({'detail': 'Zu viele Codes in der letzten Stunde. Bitte später noch einmal versuchen.'},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)

    event = event_of(activity, kind)
    code = '{:06d}'.format(secrets.randbelow(10 ** 6))
    submission = ClaimSubmission.objects.create(
        kind=kind,
        tour=activity if kind == 'tour' else None,
        instruction=activity if kind == 'course' else None,
        reference=str(event.reference),
        title=event.title[:200],
        guide=guide,
        trainer_name=data['name'].strip()[:100],
        data=json.loads(json.dumps(data, cls=DjangoJSONEncoder)),
        total=claims.compute(dict(data, kind=kind)).total,
        code_hash=make_password(code),
        code_email=email,
        code_expires=timezone.now() + datetime.timedelta(minutes=CODE_MINUTES),
    )

    message = EmailMessage(
        subject='{} Code {} für deine Abrechnung {}'.format(settings.CLAIM_SUBJECT_PREFIX, code, event.reference),
        body='\n'.join([
            'Hallo {},'.format(guide.user.first_name or submission.trainer_name),
            '',
            'mit diesem Code reichst du deine Abrechnung für {} "{}" ({}) ein:'.format(
                event.reference, event.title, euro(submission.total)),
            '',
            '    {}'.format(code),
            '',
            'Der Code gilt {} Minuten. Mit der Eingabe bestätigst du, dass deine Angaben stimmen.'.format(
                CODE_MINUTES),
            'Hast du keine Abrechnung eingereicht, ignoriere diese Mail und sag bitte der '
            'Geschäftsstelle Bescheid.',
            '',
            'Dein WebTool der Sektion Allgäu-Kempten',
        ]),
        from_email=settings.CLAIM_FROM_EMAIL,
        to=[email],
    )
    try:
        message.send(fail_silently=False)
    except Exception:
        logger.exception('Code für Abrechnung %s konnte nicht an %s gesendet werden', submission.pk, email)
        submission.delete()
        return Response({'detail': 'Der Code konnte nicht verschickt werden. Bitte später noch einmal versuchen.'},
                        status=status.HTTP_502_BAD_GATEWAY)

    return Response(
        {'id': submission.pk, 'email': mask(email), 'expires': submission.code_expires, 'minutes': CODE_MINUTES},
        status=status.HTTP_201_CREATED,
    )


# --- 2. Bestätigen --------------------------------------------------------------

def submitted_note(submission, previous):
    member_id = claims.member_id(submission.guide) if submission.guide else ''
    who = submission.trainer_name + (' (Mitgliedsnummer {})'.format(member_id) if member_id else '')
    text = (
        'Elektronisch eingereicht am {} von {} im WebTool der Sektion, bestätigt mit einem Einmalcode '
        'an die hinterlegte E-Mail-Adresse {}. Die Bestätigung ersetzt die Unterschrift. '
        'Vorgang {}, Fassung {}.'
    ).format(moment(submission.confirmed), who, mask(submission.code_email), submission.pk, submission.version)
    if previous is not None:
        text += ' Ersetzt Fassung {} vom {}.'.format(previous.version, date_format(
            timezone.localtime(previous.confirmed), 'j.n.Y'))
    return text


def confirm(request, submission):
    if submission.status != ClaimSubmission.PENDING:
        raise ValidationError({'detail': 'Diese Abrechnung ist bereits eingereicht.'})
    if submission.code_expires < timezone.now():
        raise ValidationError({'detail': 'Der Code ist abgelaufen. Bitte einen neuen anfordern.'})
    if submission.attempts >= MAX_ATTEMPTS:
        raise ValidationError({'detail': 'Zu viele Fehlversuche. Bitte einen neuen Code anfordern.'})

    code = str(request.data.get('code', '')).strip().replace(' ', '')
    if not check_password(code, submission.code_hash):
        submission.attempts += 1
        submission.save(update_fields=['attempts'])
        left = MAX_ATTEMPTS - submission.attempts
        raise ValidationError({'code': ['Der Code stimmt nicht.' + (
            ' Noch {} Versuch{}.'.format(left, 'e' if left != 1 else '') if left else
            ' Bitte einen neuen Code anfordern.')]})

    activity = activity_of(submission)
    if activity is None:
        raise ValidationError({'detail': 'Die Veranstaltung gibt es nicht mehr.'})

    serializer = claims.ClaimInputSerializer(data=submission.data)
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data)

    with transaction.atomic():
        siblings = ClaimSubmission.objects.select_for_update().filter(
            guide=submission.guide, kind=submission.kind,
            tour=submission.tour, instruction=submission.instruction,
        ).exclude(pk=submission.pk).exclude(status=ClaimSubmission.PENDING)
        # Gesperrt, damit zwei gleichzeitige Bestätigungen nicht dieselbe Fassung bekommen.
        earlier = list(siblings)
        current = [s for s in earlier if s.status == ClaimSubmission.SUBMITTED]
        previous = max(current, key=lambda s: s.version) if current else None

        submission.version = max((s.version or 0 for s in earlier), default=0) + 1
        submission.confirmed = timezone.now()
        submission.confirmed_from = client_address(request)
        note = submitted_note(submission, previous)
        pdf = claims.claim_pdf(activity, submission.kind, data,
                               claims.defaults(activity, submission.kind, request.user), note)
        if pdf is None:
            # Der Code bleibt gültig: am Trainer liegt es nicht.
            transaction.set_rollback(True)
            return Response({'detail': 'Das PDF konnte nicht erzeugt werden. Bitte gleich noch einmal versuchen.'},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        submission.pdf = pdf
        submission.sha256 = hashlib.sha256(pdf).hexdigest()
        submission.status = ClaimSubmission.SUBMITTED
        submission.code_hash = ''
        submission.save()
        ClaimSubmission.objects.filter(pk__in=[s.pk for s in current]).update(status=ClaimSubmission.SUPERSEDED)

    mailed = send_submitted(submission, previous)
    return Response(dict(SubmissionSerializer(submission).data, mailed=mailed))


def filename(submission):
    return 'Abrechnung_{}_{}_Fassung{}.pdf'.format(
        submission.reference, submission.trainer_name.replace(' ', '-'), submission.version)


def send_submitted(submission, previous):
    """An die Geschäftsstelle und als Eingangsbestätigung an den Trainer, beide mit dem PDF."""
    lines = [
        'Veranstaltung: {} {}'.format(submission.reference, submission.title),
        'Trainer: {}'.format(submission.trainer_name),
        'Mitgliedsnummer: {}'.format(submission.data.get('memberId') or '-'),
        'Ergebnis: {}'.format(euro(submission.total)),
        'Eingereicht: {}'.format(moment(submission.confirmed)),
        'Bestätigt per Code an: {}'.format(submission.code_email),
        'Vorgang {}, Fassung {}'.format(submission.pk, submission.version),
        'SHA-256 des PDFs: {}'.format(submission.sha256),
    ]
    if previous is not None:
        lines.append('')
        lines.append('KORREKTUR: ersetzt Fassung {} vom {} ({}).'.format(
            previous.version, moment(previous.confirmed), euro(previous.total)))
        if previous.paid:
            lines.append('ACHTUNG: Fassung {} ist bereits am {} als ausgezahlt vermerkt.'.format(
                previous.version, moment(previous.paid)))
        elif previous.approved:
            lines.append('Fassung {} war bereits am {} als geprüft vermerkt.'.format(
                previous.version, moment(previous.approved)))
    if (submission.data.get('note') or '').strip():
        lines += ['', 'Bemerkung: {}'.format(submission.data['note'].strip())]

    office = EmailMessage(
        subject='{} {} {}, Fassung {}'.format(
            settings.CLAIM_SUBJECT_PREFIX, submission.reference, submission.trainer_name, submission.version),
        body='\n'.join(lines),
        from_email=settings.CLAIM_FROM_EMAIL,
        to=list(settings.CLAIM_RECIPIENTS),
        reply_to=[submission.code_email],
    )
    trainer = EmailMessage(
        subject='{} Eingegangen: deine Abrechnung {}'.format(settings.CLAIM_SUBJECT_PREFIX, submission.reference),
        body='\n'.join([
            'Hallo {},'.format(submission.trainer_name),
            '',
            'deine Abrechnung ist bei der Geschäftsstelle eingegangen. Das PDF liegt bei.',
            '',
        ] + lines + [
            '',
            'Stimmt etwas nicht, reiche sie im WebTool einfach noch einmal ein; '
            'die neue Fassung ersetzt dann diese.',
            '',
            'Dein WebTool der Sektion Allgäu-Kempten',
        ]),
        from_email=settings.CLAIM_FROM_EMAIL,
        to=[submission.code_email],
    )
    mailed = True
    for message in (office, trainer):
        message.attach(filename(submission), bytes(submission.pdf), 'application/pdf')
        try:
            message.send(fail_silently=False)
        except Exception:
            # Die Einreichung steht trotzdem in der Datenbank, und die
            # Geschäftsstelle sieht sie auf dem Dashboard.
            logger.exception('Mail zur Abrechnung %s an %s fehlgeschlagen', submission.pk, message.to)
            mailed = False
    return mailed


# --- Liste, PDF, Vermerke ---------------------------------------------------------

def user_name(user):
    return (user.get_full_name() or user.get_username()) if user else ''


class SubmissionSerializer(serializers.ModelSerializer):
    eventId = serializers.SerializerMethodField()
    trainerId = serializers.IntegerField(source='guide_id', read_only=True)
    trainerName = serializers.CharField(source='trainer_name', read_only=True)
    approvedBy = serializers.SerializerMethodField()
    paidBy = serializers.SerializerMethodField()

    class Meta:
        model = ClaimSubmission
        fields = (
            'id', 'kind', 'eventId', 'reference', 'title', 'trainerId', 'trainerName',
            'version', 'status', 'total', 'confirmed', 'sha256',
            'approved', 'approvedBy', 'paid', 'paidBy',
        )

    def get_eventId(self, obj):
        return obj.tour_id if obj.kind == 'tour' else obj.instruction_id

    def get_approvedBy(self, obj):
        return user_name(obj.approved_by)

    def get_paidBy(self, obj):
        return user_name(obj.paid_by)


class MarkSerializer(serializers.Serializer):
    approved = serializers.BooleanField(required=False)
    paid = serializers.BooleanField(required=False)


class SubmissionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    /api/frontend/claims/: Trainer sehen ihre eigenen eingereichten Abrechnungen,
    die Geschäftsstelle alle. Filter: ``?tour=<id>``, ``?instruction=<id>``,
    ``?open=1`` (eingereicht und noch nicht ausgezahlt).
    """

    permission_classes = (permissions.IsAuthenticated, )
    serializer_class = SubmissionSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        refuse_while_switched_off()

    def get_queryset(self):
        queryset = ClaimSubmission.objects.select_related('approved_by', 'paid_by').defer('pdf')
        if not self.request.user.is_staff:
            queryset = queryset.filter(guide__user=self.request.user)
        if self.action == 'confirm':
            # Bestätigen kann nur der Trainer selbst, auch nicht die Geschäftsstelle.
            return queryset.filter(status=ClaimSubmission.PENDING, guide__user=self.request.user)
        queryset = queryset.exclude(status=ClaimSubmission.PENDING)
        params = self.request.query_params
        if params.get('tour'):
            queryset = queryset.filter(tour_id=params['tour'])
        if params.get('instruction'):
            queryset = queryset.filter(instruction_id=params['instruction'])
        if params.get('open'):
            queryset = queryset.filter(status=ClaimSubmission.SUBMITTED, paid__isnull=True)
        return queryset

    def get_object(self):
        try:
            return self.get_queryset().get(pk=self.kwargs['pk'])
        except (ClaimSubmission.DoesNotExist, ValueError):
            raise NotFound('Diese Abrechnung gibt es nicht.')

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        return confirm(request, self.get_object())

    @action(detail=True, methods=['get'])
    def pdf(self, request, pk=None):
        submission = ClaimSubmission.objects.filter(pk=self.get_object().pk).only(
            'pdf', 'reference', 'trainer_name', 'version').get()
        response = HttpResponse(bytes(submission.pdf), content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="{}"'.format(filename(submission))
        response['Cache-Control'] = 'no-store'
        return response

    def partial_update(self, request, pk=None):
        """Die Geschäftsstelle vermerkt "geprüft" und "ausgezahlt" (und nimmt es zurück)."""
        if not request.user.is_staff:
            raise PermissionDenied('Prüfen und Auszahlen vermerkt die Geschäftsstelle.')
        submission = self.get_object()
        serializer = MarkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        marks = serializer.validated_data
        now = timezone.now()

        approved = marks.get('approved', submission.approved is not None)
        paid = marks.get('paid', submission.paid is not None)
        if paid and not approved:
            raise ValidationError({'detail': 'Ausgezahlt werden kann nur, was geprüft ist.'})
        if paid and submission.status == ClaimSubmission.SUPERSEDED and submission.paid is None:
            raise ValidationError({'detail': 'Diese Fassung ist ersetzt; ausgezahlt wird die neueste.'})

        if approved and submission.approved is None:
            submission.approved, submission.approved_by = now, request.user
        elif not approved:
            submission.approved, submission.approved_by = None, None
        if paid and submission.paid is None:
            submission.paid, submission.paid_by = now, request.user
        elif not paid:
            submission.paid, submission.paid_by = None, None
        submission.save(update_fields=['approved', 'approved_by', 'paid', 'paid_by'])
        return Response(SubmissionSerializer(submission).data)
