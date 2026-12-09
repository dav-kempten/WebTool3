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
from django.http import HttpResponse, JsonResponse
from django.template.defaultfilters import date as date_format
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from server import claim_office, claims, climbing, emissions, features, printouts, receipts
from server.models import ClaimEvent, ClaimReceipt, ClaimSubmission, Guide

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
    return claims.event_of(activity, kind)


def activity_of(submission):
    """Tour, Kurs oder Gruppentermin einer Abrechnung; die Felder heißen wie in claims.EVENT_FIELD."""
    name = claims.EVENT_FIELD.get(submission.kind)
    return getattr(submission, name) if name else None


def start_of(activity, kind, data):
    """Beginn der Veranstaltung, für den Saisonfilter der Geschäftsstelle."""
    if activity is not None:
        return event_of(activity, kind).start_date
    return data.get('eventBegin')


# --- 1. Code anfordern ----------------------------------------------------------

def request_code(request, activity, kind):
    """POST /api/frontend/{tours,instructions,sessions}/<id>/claim/submit/ mit den Angaben des Dialogs."""
    refuse_while_switched_off()
    guide = next((g for g in claims.trainers_of(activity) if g.user_id == request.user.pk), None)
    if guide is None:
        raise PermissionDenied('Einreichen kann nur, wer die Veranstaltung leitet, und nur für sich selbst.')
    if not claims.claimable(activity):
        raise PermissionDenied(claims.NOT_CLAIMABLE)

    serializer = claims.ClaimInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    event = event_of(activity, kind)
    data = dict(serializer.validated_data)
    emission = emissions.for_activity(emissions.validated(request.data, kind), activity, kind, data)
    return send_code(request, guide, kind, data, activity=activity,
                     reference=str(event.reference), title=event.title,
                     info=claims.defaults(activity, kind, request.user), emission=emission)


def check_receipts(user, kind, data, info):
    """
    Belege, die die Angaben verlangen, müssen hochgeladen sein, und alles muss
    in die 300 kB passen -- das prüft schon das Anfordern des Codes, damit der
    Trainer nicht erst nach der Code-Eingabe davon erfährt.
    """
    attached = receipts.owned(user, data.get('receipts'))
    if claims.needs_receipt(data) and not attached:
        raise ValidationError(claims.MISSING_RECEIPTS)
    if attached:
        try:
            claims.claim_pdf(kind, data, info, 'Elektronisch eingereicht', receipts=attached, strict=True)
        except receipts.TooLarge as error:
            raise ValidationError({'receipts': [str(error)]})


def send_code(request, guide, kind, data, activity=None, reference='', title='', blank=False, series=None,
              info=None, emission=None):
    """Legt die wartende Einreichung an und mailt den Code an die hinterlegte Adresse."""
    data = dict(data, trainerId=guide.pk)
    if not data['name'].strip():
        raise ValidationError({'name': 'Bitte den Namen angeben.'})
    claims.require_iban(data)
    check_receipts(request.user, kind, data, info or blank_info(data))

    email = (request.user.email or '').strip()
    if not email:
        raise ValidationError({'detail': 'Für dich ist keine E-Mail-Adresse hinterlegt. '
                                         'Bitte wende dich an die Geschäftsstelle.'})

    hour_ago = timezone.now() - datetime.timedelta(hours=1)
    if ClaimSubmission.objects.filter(guide=guide, created__gte=hour_ago).count() >= MAX_CODES_PER_HOUR:
        return Response({'detail': 'Zu viele Codes in der letzten Stunde. Bitte später noch einmal versuchen.'},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)

    code = '{:06d}'.format(secrets.randbelow(10 ** 6))
    submission = ClaimSubmission.objects.create(
        kind=kind,
        **({claims.EVENT_FIELD[kind]: activity} if activity is not None else {}),
        blank=blank,
        series=series,
        reference=reference[:20],
        title=title[:200],
        guide=guide,
        trainer_name=data['name'].strip()[:100],
        event_date=start_of(activity, kind, data),
        data=json.loads(json.dumps(data, cls=DjangoJSONEncoder)),
        emission=json.loads(json.dumps(emission, cls=DjangoJSONEncoder)) if emission is not None else None,
        total=claims.compute(dict(data, kind=kind)).total,
        code_hash=make_password(code),
        code_email=email,
        code_expires=timezone.now() + datetime.timedelta(minutes=CODE_MINUTES),
    )

    message = EmailMessage(
        subject='{} Code {} für deine Abrechnung {}'.format(settings.CLAIM_SUBJECT_PREFIX, code, reference or title),
        body='\n'.join([
            'Hallo {},'.format(guide.user.first_name or submission.trainer_name),
            '',
            'mit diesem Code reichst du deine Abrechnung für {} "{}" ({}) ein:'.format(
                reference or '-', title, euro(submission.total)),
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


# --- Blanko-Formular: ohne Veranstaltung im WebTool ---------------------------------

class BlankClaimSerializer(claims.ClaimInputSerializer):
    """Die Angaben des Dialogs plus das, was sonst aus Tour oder Kurs käme."""

    eventKind = serializers.ChoiceField(choices=['tour', 'course', 'session', climbing.KIND], default='tour')
    eventTitle = serializers.CharField(max_length=200, allow_blank=True, default='')
    eventReference = serializers.CharField(max_length=20, allow_blank=True, default='')
    eventPlace = serializers.CharField(max_length=100, allow_blank=True, default='')
    eventBegin = serializers.DateField(allow_null=True, required=False, default=None)
    eventEnd = serializers.DateField(allow_null=True, required=False, default=None)
    leaders = serializers.IntegerField(min_value=1, max_value=30, default=1)
    # Eine frühere eigene Blanko-Abrechnung, die diese korrigiert.
    replaces = serializers.IntegerField(allow_null=True, required=False, default=None)
    # Kletterschule: die angekreuzten Posten der Preisliste (server/climbing.py).
    items = climbing.ItemSerializer(many=True, default=list)

    def validate(self, data):
        data = super().validate(data)
        if len(data['items']) > 40:
            raise serializers.ValidationError({'items': 'Höchstens 40 Einträge.'})
        return data


def blank_info(data):
    """Die Angaben zur Veranstaltung für das PDF, wie sie ``claims.defaults()`` sonst liefert."""
    begin = data.get('eventBegin')
    end = data.get('eventEnd') or begin
    if data.get('eventKind') == climbing.KIND:
        end = begin
    return dict(
        title=climbing.title_of(data) if data.get('eventKind') == climbing.KIND else (data.get('eventTitle') or ''),
        reference=data.get('eventReference') or '',
        place=data.get('eventPlace') or '',
        begin=claims.moment(begin, None) if begin else '',
        end=claims.moment(end, None) if end else '',
        leaders=data.get('leaders') or 1,
    )


def own_guide(user):
    return Guide.objects.filter(user=user).select_related('user').first()


def own_blank(queryset, mode):
    """Blanko-Formulare ohne bzw. nur die der Kletterschule."""
    if mode == climbing.KIND:
        return queryset.filter(kind=climbing.KIND)
    return queryset.exclude(kind=climbing.KIND)


def blank_defaults(user, mode='blank'):
    guide = own_guide(user)
    trainer = claims.trainer_data(guide) if guide else None
    earlier = own_blank(ClaimSubmission.objects.filter(guide=guide, blank=True, status=ClaimSubmission.SUBMITTED),
                        mode) if guide else ClaimSubmission.objects.none()
    return dict(
        kind=climbing.KIND if mode == climbing.KIND else 'tour',
        blank=True,
        **({'climbing': True, 'prices': climbing.prices_json(climbing.prices_on())} if mode == climbing.KIND else {}),
        reference='', title='', date='', place='', begin='', end='',
        leaders=1,
        trainers=[trainer] if trainer else [],
        trainerId=trainer['id'] if trainer else None,
        name=trainer['name'] if trainer else (user.get_full_name() or ''),
        phone=trainer['phone'] if trainer else '',
        memberId=trainer['memberId'] if trainer else '',
        qualification=trainer['qualification'] if trainer else '',
        level=trainer['level'] if trainer else 1,
        days=[], nights=[], carKm=0, shuttle=False, participants=None,
        invoiceDate=datetime.date.today().isoformat(),
        rates=claims.rates_json(claims.rates_on()),
        # Blanko: die Bilanz ganz von Hand (die Kletterschule braucht keine).
        **({} if mode == climbing.KIND else dict(emission=emissions.empty(), emissionFrom=None)),
        # Was eine Korrektur ersetzen kann: die jeweils neueste Fassung, mit ihren
        # Angaben und Belegen -- der Dialog übernimmt sie beim Auswählen.
        replaceable=[
            dict(id=s.pk, title=s.title, reference=s.reference, version=s.version,
                 confirmed=s.confirmed, total=str(s.total), stage=s.stage, paid=s.paid is not None,
                 data=s.data, receipts=claims.own_receipts(s, user), emission=emissions.inputs(s.emission) or None)
            for s in earlier.defer('pdf')
        ],
    )


def blank_respond(request, mode='blank'):
    """
    /api/frontend/claims/blank/ bzw. …/climbing/ (Kletterschule): GET die
    Vorbelegung (nur die Person), POST die Rechnung als JSON für die Vorschau
    oder, mit "Accept: application/pdf", als PDF. Offen für Trainer und Geschäftsstelle.
    """
    refuse_while_switched_off()
    guide = own_guide(request.user)
    if guide is None and not request.user.is_staff:
        raise PermissionDenied('Das Blanko-Formular ist für Trainer und die Geschäftsstelle.')

    if request.method == 'GET':
        response = Response(blank_defaults(request.user, mode))
        response['Cache-Control'] = 'no-store'
        return response

    data = blank_data(request, mode)
    if guide is not None and not request.user.is_staff:
        data['trainerId'] = guide.pk
    kind = data['eventKind']

    if getattr(request.accepted_renderer, 'format', None) != 'pdf':
        return Response(claims.claim_json(claims.compute(dict(data, kind=kind))))

    if not request.user.is_staff:
        return JsonResponse({'detail': claims.PDF_FOR_OFFICE}, status=403)
    if claims.missing_iban(data):
        return claims.missing_iban(data)
    try:
        pdf = claims.claim_pdf(kind, data, blank_info(data), receipts=claims.attached(request.user, data))
    except ValidationError as error:
        return JsonResponse(error.detail, status=400)
    if pdf is None:
        return JsonResponse({'detail': 'Die Abrechnung konnte nicht erzeugt werden (LaTeX fehlt oder ist fehlgeschlagen).'},
                            status=503)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="Abrechnung_{}_{}.pdf"'.format(
        (data.get('eventReference') or 'Blanko').replace('"', ''), datetime.date.today().isoformat())
    response['Cache-Control'] = 'no-store'
    return response


def blank_data(request, mode):
    """Die Angaben des Blanko-Formulars; die Kletterschule ist immer Art "climbing"."""
    serializer = BlankClaimSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = dict(serializer.validated_data)
    if mode == climbing.KIND:
        data['eventKind'] = climbing.KIND
    elif data['eventKind'] == climbing.KIND:
        raise ValidationError({'eventKind': 'Die Kletterschule hat ihr eigenes Formular.'})
    return data


def request_blank_code(request, mode='blank'):
    """POST /api/frontend/claims/{blank,climbing}/submit/: wie request_code, nur ohne Veranstaltung im WebTool."""
    refuse_while_switched_off()
    guide = own_guide(request.user)
    if guide is None:
        raise PermissionDenied('Einreichen kann nur, wer als Trainer im WebTool steht.')

    data = blank_data(request, mode)
    if mode == climbing.KIND:
        if not climbing.chosen(data):
            raise ValidationError(climbing.MISSING_ITEMS)
        if data.get('eventBegin') is None:
            raise ValidationError(climbing.MISSING_DATE)
        title = climbing.title_of(data)
    else:
        if not data['eventTitle'].strip():
            raise ValidationError({'eventTitle': 'Bitte die Veranstaltung angeben.'})
        if data.get('eventBegin') is None:
            raise ValidationError({'eventBegin': 'Bitte angeben, wann die Veranstaltung begann.'})
        title = data['eventTitle'].strip()

    emission = emissions.validated(request.data, data['eventKind'])
    if emission is not None:
        emission = emissions.for_blank(emission, data)

    series = None
    if data.get('replaces'):
        previous = own_blank(ClaimSubmission.objects.filter(
            pk=data['replaces'], guide=guide, blank=True,
        ), mode).exclude(status=ClaimSubmission.PENDING).first()
        if previous is None:
            raise ValidationError({'replaces': 'Diese Abrechnung gibt es nicht oder sie ist nicht deine.'})
        series = previous.series or previous.pk

    return send_code(request, guide, data['eventKind'], data,
                     reference=data['eventReference'].strip(), title=title,
                     blank=True, series=series, emission=emission)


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

    if submission.blank:
        serializer = BlankClaimSerializer(data=submission.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        info = blank_info(data)
    else:
        activity = activity_of(submission)
        if activity is None:
            raise ValidationError({'detail': 'Die Veranstaltung gibt es nicht mehr.'})
        if not claims.claimable(activity):
            raise ValidationError({'detail': claims.NOT_CLAIMABLE})
        serializer = claims.ClaimInputSerializer(data=submission.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        info = claims.defaults(activity, submission.kind, request.user)

    with transaction.atomic():
        if submission.blank:
            # Blanko: Fassungen derselben Reihe, die der Trainer beim Korrigieren gewählt hat.
            siblings = ClaimSubmission.objects.select_for_update().filter(
                guide=submission.guide, blank=True, series=submission.series or 0)
        else:
            siblings = ClaimSubmission.objects.select_for_update().filter(
                guide=submission.guide, kind=submission.kind, blank=False,
                tour=submission.tour, instruction=submission.instruction, session=submission.session,
            )
        siblings = siblings.exclude(pk=submission.pk).exclude(status=ClaimSubmission.PENDING)
        # Gesperrt, damit zwei gleichzeitige Bestätigungen nicht dieselbe Fassung bekommen.
        earlier = list(siblings)
        current = [s for s in earlier if s.status == ClaimSubmission.SUBMITTED]
        previous = max(current, key=lambda s: s.version) if current else None

        submission.version = max((s.version or 0 for s in earlier), default=0) + 1
        submission.confirmed = timezone.now()
        submission.confirmed_from = client_address(request)
        note = submitted_note(submission, previous)
        attached = receipts.owned(request.user, data.get('receipts'))
        if claims.needs_receipt(data) and not attached:
            transaction.set_rollback(True)
            raise ValidationError(claims.MISSING_RECEIPTS)
        try:
            pdf = claims.claim_pdf(submission.kind, data, info, note, receipts=attached, strict=True)
        except receipts.TooLarge as error:
            transaction.set_rollback(True)
            raise ValidationError({'receipts': [str(error)]})
        if pdf is None:
            # Der Code bleibt gültig: am Trainer liegt es nicht.
            transaction.set_rollback(True)
            return Response({'detail': 'Das PDF konnte nicht erzeugt werden. Bitte gleich noch einmal versuchen.'},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        submission.pdf = pdf
        submission.sha256 = hashlib.sha256(pdf).hexdigest()
        submission.status = ClaimSubmission.SUBMITTED
        submission.code_hash = ''
        if submission.blank and not submission.series:
            submission.series = submission.pk
        claim_office.carry_over(submission, previous)
        submission.save()
        submission.receipts.set(attached)
        ClaimSubmission.objects.filter(pk__in=[s.pk for s in current]).update(status=ClaimSubmission.SUPERSEDED)
        claim_office.record(submission, ClaimEvent.SUBMITTED, request.user,
                            'Fassung {}'.format(submission.version), when=submission.confirmed)

    mailed = send_submitted(submission, previous)
    return Response(dict(SubmissionSerializer(submission).data, mailed=mailed))


def filename(submission):
    return 'Abrechnung_{}_{}_Fassung{}.pdf'.format(
        submission.reference or 'Blanko', submission.trainer_name.replace(' ', '-'), submission.version)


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
            'Stimmt etwas nicht, kannst du sie jederzeit selbst korrigieren: im WebTool auf dem '
            'Dashboard unter "Meine Abrechnungen" auf "Korrigieren" (oder über "Abgerechnet" in der '
            'Touren- bzw. Kursliste). Deine Angaben und Belege sind dort schon eingetragen; du änderst '
            'nur, was nicht stimmt, und reichst noch einmal ein. Die neue Fassung ersetzt dann diese.',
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


# --- Meine Abrechnungen (Dashboard der Trainer) -------------------------------------

#: So viele ausgezahlte Abrechnungen zeigt "Meine Abrechnungen" höchstens.
PAID_LISTED = 50


def trainer_overview(user):
    """
    Was für den Trainer offen ist: durchgeführte oder verschobene Touren,
    Kurse und Gruppentermine (ohne Events), die er leitet oder im Team begleitet und noch nicht abgerechnet hat,
    aus der letzten, dieser und der nächsten Saison; dazu seine eingereichten
    Abrechnungen, die noch nicht ausgezahlt sind (die neueste Fassung je Vorgang),
    und die ausgezahlten.
    """
    from django.db.models import Q
    from server.models import Instruction, Season, Session, Tour

    guide = own_guide(user)
    if guide is None:
        return dict(pending=[], submitted=[], paid=[])

    claimed = ClaimSubmission.objects.filter(guide=guide, blank=False).exclude(status=ClaimSubmission.PENDING)
    pending = []
    for model, kind, field in ((Tour, 'tour', 'tour'), (Instruction, 'course', 'instruction'),
                               (Session, 'session', 'session')):
        activities = model.objects.filter(
            Q(guide=guide) | Q(team=guide), Q(state__done=True) | Q(state__moved=True),
            deprecated=False, **{f'{field}__season__in': Season.visible('frontend')},
        ).exclude(pk__in=claimed.exclude(**{f'{field}': None}).values(f'{field}_id')) \
            .select_related(field, 'state').distinct()
        if model is Session:
            activities = claims.claimable_sessions(activities)
        for activity in activities:
            event = event_of(activity, kind)
            pending.append(dict(id=activity.pk, kind=kind, reference=str(event.reference), title=event.title,
                                startDate=event.start_date, stateName=activity.state.name))
    pending.sort(key=lambda row: row['startDate'])

    current = ClaimSubmission.objects.filter(guide=guide, status=ClaimSubmission.SUBMITTED) \
        .select_related('approved_by', 'paid_by', 'handler').defer('pdf')
    submitted = current.filter(paid__isnull=True).order_by('-confirmed')
    # Ausgezahlt: die letzten zuerst, nur zum Nachsehen.
    paid = current.filter(paid__isnull=False).order_by('-paid')[:PAID_LISTED]
    return dict(pending=pending, submitted=SubmissionSerializer(submitted, many=True).data,
                paid=SubmissionSerializer(paid, many=True).data)


# --- Liste, PDF, Vermerke ---------------------------------------------------------

def user_name(user):
    return (user.get_full_name() or user.get_username()) if user else ''


class SubmissionSerializer(serializers.ModelSerializer):
    eventId = serializers.SerializerMethodField()
    trainerId = serializers.IntegerField(source='guide_id', read_only=True)
    trainerName = serializers.CharField(source='trainer_name', read_only=True)
    approvedBy = serializers.SerializerMethodField()
    paidBy = serializers.SerializerMethodField()
    # Der Trainer sieht Stand und offene Rückfrage, nicht aber die internen Notizen.
    handlerName = serializers.SerializerMethodField()

    class Meta:
        model = ClaimSubmission
        fields = (
            'id', 'kind', 'blank', 'eventId', 'reference', 'title', 'trainerId', 'trainerName',
            'version', 'status', 'total', 'confirmed', 'sha256',
            'approved', 'approvedBy', 'paid', 'paidBy', 'stage', 'query', 'handlerName',
        )

    def get_handlerName(self, obj):
        return user_name(obj.handler)

    def get_eventId(self, obj):
        return claims.event_id(obj)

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
    die Geschäftsstelle alle. Filter: ``?tour=<id>``, ``?instruction=<id>``, ``?session=<id>``,
    ``?open=1`` (eingereicht und noch nicht ausgezahlt), ``?blank=1`` (Blanko-Formulare ohne
    Kletterschule), ``?climbing=1`` (Kletterschule),
    ``?mine=1`` (nur die eigenen, auch für die Geschäftsstelle -- für "Abgerechnet" in den Listen).
    """

    permission_classes = (permissions.IsAuthenticated, )
    serializer_class = SubmissionSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        refuse_while_switched_off()

    def get_queryset(self):
        queryset = ClaimSubmission.objects.select_related('approved_by', 'paid_by', 'handler').defer('pdf')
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
        if params.get('session'):
            queryset = queryset.filter(session_id=params['session'])
        if params.get('blank'):
            queryset = own_blank(queryset.filter(blank=True), 'blank')
        if params.get('climbing'):
            queryset = queryset.filter(kind=climbing.KIND)
        if params.get('open'):
            queryset = queryset.filter(status=ClaimSubmission.SUBMITTED, paid__isnull=True)
        if params.get('mine'):
            queryset = queryset.filter(guide__user=self.request.user)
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

    @action(detail=False, methods=['get', 'post'], url_path='blank', renderer_classes=printouts.RENDERERS)
    def blank(self, request):
        """Das Blanko-Formular: Vorbelegung, Vorschau, PDF (blank_respond)."""
        return blank_respond(request)

    @action(detail=False, methods=['post'], url_path='receipts')
    def upload_receipt(self, request):
        """Einen Beleg hochladen (multipart: file, label); er gehört dem, der ihn hochlädt."""
        return Response(receipts.upload(request), status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['delete', 'patch'], url_path=r'receipts/(?P<receipt>\d+)')
    def change_receipt(self, request, receipt=None):
        """Beschreibung ändern oder löschen; was schon eingereicht ist, bleibt."""
        found = ClaimReceipt.objects.filter(pk=receipt, user=request.user).first()
        if found is None:
            raise NotFound('Diesen Beleg gibt es nicht.')
        if request.method == 'PATCH':
            if found.submissions.exists():
                raise ValidationError({'label': 'Der Beleg ist schon eingereicht.'})
            found.label = str(request.data.get('label') or '').strip()[:80]
            found.save(update_fields=['label'])
            return Response(receipts.as_json(found))
        if not found.submissions.exists():
            found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['post'], url_path='blank/submit')
    def blank_submit(self, request):
        return request_blank_code(request)

    @action(detail=False, methods=['get', 'post'], url_path='climbing', renderer_classes=printouts.RENDERERS)
    def climbing(self, request):
        """Die Abrechnung der Kletterschule: wie das Blanko-Formular, mit der Preisliste (server/climbing.py)."""
        return blank_respond(request, climbing.KIND)

    @action(detail=False, methods=['post'], url_path='climbing/submit')
    def climbing_submit(self, request):
        return request_blank_code(request, climbing.KIND)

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

        approved = marks.get('approved', submission.approved is not None)
        paid = marks.get('paid', submission.paid is not None)
        if paid and not approved:
            raise ValidationError({'detail': 'Ausgezahlt werden kann nur, was geprüft ist.'})
        if paid and submission.status == ClaimSubmission.SUPERSEDED and submission.paid is None:
            raise ValidationError({'detail': 'Diese Fassung ist ersetzt; ausgezahlt wird die neueste.'})

        with transaction.atomic():
            claim_office.sync_marks(submission, request.user, marks.get('approved'), marks.get('paid'))
        return Response(SubmissionSerializer(submission).data)

    # --- Reiter "Abrechnungen" der Geschäftsstelle (server/claim_office.py) ---

    @action(detail=False, methods=['get'])
    def mine(self, request):
        """Für die Karte "Meine Abrechnungen": noch abzurechnen und eingereicht, noch nicht ausgezahlt."""
        response = Response(trainer_overview(request.user))
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=False, methods=['get'])
    def processes(self, request):
        """Ein Vorgang je Zeile: die neueste Fassung jeder Abrechnung."""
        claim_office.require_office(request.user)
        response = Response(claim_office.ProcessSerializer(claim_office.processes(), many=True).data)
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=False, methods=['get'])
    def count(self, request):
        """Für den Zähler am Reiter: noch nicht angefasste Abrechnungen."""
        claim_office.require_office(request.user)
        response = Response({'submitted': claim_office.pending_count()})
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=True, methods=['get'])
    def history(self, request, pk=None):
        claim_office.require_office(request.user)
        response = Response(claim_office.history(self.get_object()))
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=True, methods=['post'])
    def act(self, request, pk=None):
        """Ein Schritt: take, release, query, unquery, approve, unapprove, pay, unpay, note."""
        claim_office.require_office(request.user)
        with transaction.atomic():
            submission = ClaimSubmission.objects.select_for_update().defer('pdf').get(pk=self.get_object().pk)
            claim_office.act(submission, request.data.get('action'), request.user, request.data.get('text', ''))
        submission = claim_office.processes().get(pk=submission.pk)
        return Response(claim_office.ProcessSerializer(submission).data)

    @action(detail=False, methods=['post'], url_path='bulk-paid')
    def bulk_paid(self, request):
        claim_office.require_office(request.user)
        return Response(claim_office.bulk_paid(request))

    @action(detail=False, methods=['get'])
    def emissions(self, request):
        """Die Emissionsbilanz einer Saison als Excel-Datei (``?season=2026``); ohne Saison die Auswahl."""
        claim_office.require_office(request.user)
        response = emissions.export(request)
        if response is None:
            response = Response({'seasons': emissions.seasons()})
            response['Cache-Control'] = 'no-store'
        return response

    @action(detail=False, methods=['post'])
    def export(self, request):
        claim_office.require_office(request.user)
        return claim_office.export(request)
