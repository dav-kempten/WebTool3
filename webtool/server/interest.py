# -*- coding: utf-8 -*-
"""
Öffentliche Fragebögen für Interessierte (siehe models/interest.py).

GET  /api/frontend/interest/<Schlüssel>/        Auswahllisten und ein Ticket fürs Abschicken
POST /api/frontend/interest/<Schlüssel>/reply/  Antwort speichern, an den Empfänger mailen,
                                                Termin zurückgeben
POST /api/frontend/interest/<Schlüssel>/support/ Problem mit dem Formular an SUPPORT_RECIPIENTS mailen

Kein Login, kein Captcha-Dienst von außen. Gegen Bots, so gut es ohne geht:

* Das Ticket ist signiert, gilt für genau diesen Fragebogen, frühestens nach
  MIN_SECONDS und höchstens MAX_AGE lang und nur einmal.
* "website" ist ein Feld, das Menschen nicht sehen (Honeypot). Ist es gefüllt,
  sieht der Absender Erfolg, gespeichert und gemailt wird nichts.
* Eine Frage, die Kletternde sofort beantworten, ein Bot nicht.
* Höchstens PER_SENDER Antworten je Absender und PER_FORM je Fragebogen in der Stunde.

Antworten werden KEEP_MONTHS nach Eingang gelöscht (purge_interest_replies, täglich per Cron).
"""
import difflib
import hashlib
import logging
import re
import secrets
import time

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.mail import EmailMessage
from dateutil.relativedelta import relativedelta
from django.utils import timezone

from rest_framework import permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from server.models import InterestForm, InterestReply

logger = logging.getLogger(__name__)

SALT = 'server.interest'
MIN_SECONDS = 15
MAX_AGE = 3 * 60 * 60
PER_SENDER = 10
PER_FORM = 20
HOUR = 60 * 60
#: Hilfe bei Problemen: höchstens so viele Nachrichten je Stunde; das Ticket gilt dafür einen Tag lang
#: und mehrfach, auch nach dem Abschicken -- wer Probleme hat, hatte die Seite oft lange offen.
SUPPORT_PER_SENDER = 3
SUPPORT_PER_FORM = 10
SUPPORT_MAX_AGE = 24 * HOUR
#: So lange bleiben Antworten gespeichert; der Text am Formular nennt dieselbe Frist.
KEEP_MONTHS = 6


def expired_replies(now=None):
    """Antworten, die älter als KEEP_MONTHS sind."""
    limit = (now or timezone.now()) - relativedelta(months=KEEP_MONTHS)
    return InterestReply.objects.filter(created__lt=limit)

#: Auswahllisten je Fragebogen: (Wert, Text). Das Frontend zeigt die Texte, die Mail auch.
OPTIONS = {
    'climbing-group': {
        'since': [
            ('lt1', 'weniger als 1 Jahr'), ('1-3', '1–3 Jahre'), ('3-5', '3–5 Jahre'), ('gt5', 'mehr als 5 Jahre'),
        ],
        'frequency': [
            ('rare', 'seltener als einmal pro Woche'), ('1', 'etwa einmal pro Woche'),
            ('2', 'zwei- bis dreimal pro Woche'), ('4', 'öfter'),
        ],
        'grade': [
            ('below6', 'leichter als 6'), ('6', '6'), ('6+', '6+'), ('7-', '7-'), ('7', '7'), ('7+', '7+'),
            ('8-', '8-'), ('8', '8'), ('8+', '8+'), ('9-', '9- und schwerer'),
        ],
        'rock': [
            ('often', 'Ich klettere regelmäßig am Fels'), ('some', 'Ein paar Mal am Fels'),
            ('keen', 'Noch nicht, hätte aber Lust'), ('hall', 'Eher nur in der Halle'),
        ],
        'device': [
            ('tube', 'Tube (ATC, Reverso …)'), ('assisted', 'Auto-Tuber (Jul², Smart, Click Up …)'),
            ('cam', 'Halbautomat mit Klemmnocke (GriGri, Neox, Pinch …)'), ('other', 'Anderes'),
        ],
        'belay': [
            ('basic', 'Toprope sicher, im Vorstieg noch wenig Erfahrung'),
            ('solid', 'Sicher im Vorstieg, auch bei Stürzen'),
            ('expert', 'Sehr sicher: weich sichern, Seilschaften mit großem Gewichtsunterschied'),
        ],
        'motivation': [
            ('harder', 'Besser werden, schwerer klettern'), ('rock', 'Raus an den Fels'),
            ('partners', 'Feste Kletterpartner*innen finden'), ('group', 'Teil einer Gruppe sein'),
            ('contribute', 'Mich einbringen und mitgestalten'),
        ],
        'previous': [
            ('group', 'Ja, ich war in der bisherigen Gruppe'), ('waitlist', 'Ich stand auf der Warteliste'),
            ('no', 'Keins von beidem'),
        ],
        'member': [
            ('kempten', 'Ja, Sektion Allgäu-Kempten'), ('other', 'Ja, andere Sektion'), ('no', 'Nein, noch nicht'),
        ],
    },
}

#: Die Menschenfrage je Fragebogen: Frage, Wortanfänge richtiger Antworten, Hinweis bei falscher.
HUMAN = {
    'climbing-group': (
        'Mit welchem Knoten bindest du dich zum Klettern ins Seil ein?',
        ('achter', '8er', 'bulin', 'palstek', 'bowline'),
        'Das stimmt so nicht. Gemeint ist der Knoten, mit dem du dich in den Gurt einbindest.',
    ),
}


def knows(answer, stems):
    """
    Ob eine Antwort einen der Wortanfänge trifft, egal wie sie drumherum lautet:
    "Gesteckter Achter", "Achterknoten", "8er", "Bulinknoten". Kleine Tippfehler
    ("Gestecker Achtr", "Bullin") gehen durch, eine Zahl allein ("8") auch.
    """
    words = re.findall(r'[a-zäöüß0-9]+', answer.lower())
    for word in words:
        if word in ('8', 'acht') or any(word.startswith(stem) for stem in stems):
            return True
        if any(difflib.SequenceMatcher(None, word[:len(stem) + 1], stem).ratio() >= 0.8 for stem in stems):
            return True
    return False

LABELS = (
    ('member', 'DAV-Mitglied'), ('previous', 'Bisherige Erwachsenen-Klettergruppe'),
    ('since', 'Klettert seit'), ('frequency', 'Wie oft'), ('grade', 'Wohlfühlgrad im Vorstieg'),
    ('rock', 'Fels'), ('device', 'Sicherungsgerät'), ('deviceOther', 'Anderes Gerät'),
    ('belay', 'Sicherungskompetenz'), ('motivation', 'Motivation'), ('expectations', 'Erwartungen an die Gruppe'),
)


def ticket(key, issued=None):
    """Ein Ticket für das Abschicken; `issued` nur für Tests."""
    return signing.dumps({'k': key, 't': issued if issued is not None else time.time(),
                          'n': secrets.token_urlsafe(8)}, salt=SALT)


RELOAD = 'Bitte lade die Seite neu und schick den Bogen noch einmal ab.'
SUPPORT_RELOAD = 'Bitte lade die Seite neu und schick die Nachricht noch einmal.'


def check_ticket(value, key):
    """Prüft das Ticket und gibt seine Nummer zurück; verbraucht wird es erst mit use_ticket."""
    try:
        data = signing.loads(value or '', salt=SALT, max_age=MAX_AGE)
    except signing.SignatureExpired:
        raise ValidationError({'detail': 'Die Seite war zu lange offen. ' + RELOAD})
    except signing.BadSignature:
        raise ValidationError({'detail': RELOAD})
    if data.get('k') != key or not data.get('n'):
        raise ValidationError({'detail': RELOAD})
    if time.time() - data.get('t', 0) < MIN_SECONDS:
        raise ValidationError({'detail': 'Das ging sehr schnell. Bitte nimm dir einen Moment und schick den Bogen dann ab.'})
    if cache.get(ticket_slot(data['n'])):
        raise ValidationError({'detail': 'Dieser Bogen ist schon abgeschickt. Lade die Seite neu, wenn du noch einmal schreiben willst.'})
    return data['n']


def check_support_ticket(value, key):
    """Wie check_ticket, aber länger gültig und nicht verbraucht: nur ein Beleg, dass die Seite geladen war."""
    try:
        data = signing.loads(value or '', salt=SALT, max_age=SUPPORT_MAX_AGE)
    except signing.BadSignature:
        raise ValidationError({'detail': SUPPORT_RELOAD})
    if data.get('k') != key or time.time() - data.get('t', 0) > SUPPORT_MAX_AGE:
        raise ValidationError({'detail': SUPPORT_RELOAD})
    if time.time() - data.get('t', 0) < MIN_SECONDS:
        raise ValidationError({'detail': 'Das ging sehr schnell. Bitte schick die Nachricht in ein paar Sekunden noch einmal.'})


def ticket_slot(number):
    return 'interest:ticket:' + number


def use_ticket(number):
    """False, wenn dasselbe Ticket gerade schon verbraucht wurde (zwei Anfragen zugleich)."""
    return cache.add(ticket_slot(number), 1, MAX_AGE + HOUR)


def sender(request):
    """Absender für das Limit: die erste Adresse aus X-Forwarded-For (nginx), nur als Hash gemerkt."""
    address = (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip() or request.META.get('REMOTE_ADDR', '')
    return hashlib.sha256((settings.SECRET_KEY + address).encode()).hexdigest()[:32]


def limit_slot(name):
    return 'interest:limit:{}:{}'.format(name, int(time.time() // HOUR))


def below_limit(name, limit):
    """Ob in der laufenden Stunde noch eine Antwort geht; gezählt wird erst mit count_reply."""
    return (cache.get(limit_slot(name)) or 0) < limit


def count_reply(name):
    slot = limit_slot(name)
    if not cache.add(slot, 1, HOUR * 2):
        try:
            cache.incr(slot)
        except ValueError:
            cache.set(slot, 1, HOUR * 2)


def choice(kind, name):
    return serializers.ChoiceField(choices=OPTIONS[kind][name])


class ClimbingGroupSerializer(serializers.Serializer):
    firstName = serializers.CharField(max_length=60)
    lastName = serializers.CharField(max_length=60)
    email = serializers.EmailField(max_length=254)
    phone = serializers.CharField(max_length=40, required=False, allow_blank=True, default='')
    member = choice('climbing-group', 'member')
    previous = choice('climbing-group', 'previous')
    since = choice('climbing-group', 'since')
    frequency = choice('climbing-group', 'frequency')
    grade = choice('climbing-group', 'grade')
    rock = choice('climbing-group', 'rock')
    device = serializers.MultipleChoiceField(choices=OPTIONS['climbing-group']['device'], allow_empty=False)
    deviceOther = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    belay = choice('climbing-group', 'belay')
    motivation = serializers.MultipleChoiceField(choices=OPTIONS['climbing-group']['motivation'], allow_empty=False)
    expectations = serializers.CharField(min_length=10, max_length=2000)
    consent = serializers.BooleanField()
    human = serializers.CharField(max_length=60)

    def validate_consent(self, value):
        if not value:
            raise ValidationError('Bitte stimm zu, dass wir deine Angaben dafür verwenden dürfen.')
        return value

    def validate_human(self, value):
        _, stems, hint = HUMAN['climbing-group']
        if not knows(value, stems):
            raise ValidationError(hint)
        return value

    def validate(self, attrs):
        if 'other' in attrs['device'] and not attrs.get('deviceOther', '').strip():
            raise ValidationError({'deviceOther': 'Welches Gerät benutzt du?'})
        return attrs


SERIALIZERS = {'climbing-group': ClimbingGroupSerializer}


class SupportSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    message = serializers.CharField(min_length=10, max_length=2000)


def support_body(form, data, request):
    return '\n'.join([
        'Problem mit dem Fragebogen „{}“ ({}).'.format(form.name, form.link),
        '',
        'Von: {}'.format(data['email']),
        'Gesendet: {:%d.%m.%Y, %H:%M} Uhr'.format(timezone.localtime()),
        'Browser: {}'.format(request.META.get('HTTP_USER_AGENT', '–')[:300]),
        '',
        data['message'].strip(),
        '',
        'Eine Antwort auf diese Mail geht direkt an {}.'.format(data['email']),
    ])

CONTACT = ('firstName', 'lastName', 'email', 'phone', 'consent', 'human')


def in_order(kind, name, value):
    """Mehrfachauswahl (eine Menge) als Liste in der Reihenfolge der Auswahlliste."""
    if isinstance(value, (set, frozenset)):
        return [v for v, _ in OPTIONS[kind][name] if v in value]
    return value


def text_of(kind, name, value):
    """Die Texte zu den Werten, bei Mehrfachauswahl in der Reihenfolge der Liste."""
    options = OPTIONS[kind].get(name, ())
    if isinstance(value, (list, set, tuple)):
        return ', '.join(label for v, label in options if v in value)
    return dict(options).get(value, value)


def mail_body(form, reply):
    a = reply.answers
    lines = [
        'Neue Antwort auf „{}“ vom {:%d.%m.%Y, %H:%M} Uhr.'.format(form.name, timezone.localtime(reply.created)),
        '',
        'Name: {} {}'.format(reply.first_name, reply.last_name),
        'E-Mail: {}'.format(reply.email),
        'Telefon: {}'.format(reply.phone or '–'),
        '',
    ]
    for name, label in LABELS:
        if a.get(name):
            lines.append('{}: {}'.format(label, text_of(form.kind, name, a[name])))
    lines += [
        '',
        'Eine Antwort auf diese Mail geht direkt an {}.'.format(reply.email),
        'Im WebTool wird diese Antwort am {:%d.%m.%Y} gelöscht.'.format(
            timezone.localtime(reply.created) + relativedelta(months=KEEP_MONTHS)),
    ]
    return '\n'.join(lines)


class InterestViewSet(viewsets.ViewSet):
    """Fragebogen laden und abschicken, ohne Login (siehe oben)."""

    permission_classes = (permissions.AllowAny, )
    # Ohne Authentifizierung prüft DRF kein CSRF-Token: auch Angemeldete schicken den Bogen ab.
    authentication_classes = ()
    lookup_field = 'key'
    lookup_value_regex = r'[A-Za-z0-9_-]{10,40}'

    @staticmethod
    def form_of(key):
        form = InterestForm.objects.filter(key=key).first()
        if form is None or form.kind not in SERIALIZERS:
            raise NotFound('Diesen Fragebogen gibt es nicht.')
        return form

    def retrieve(self, request, key=None):
        form = self.form_of(key)
        body = {'name': form.name, 'kind': form.kind, 'active': form.active}
        if form.active:
            body.update(
                options={name: [{'value': v, 'label': l} for v, l in items] for name, items in OPTIONS[form.kind].items()},
                human=HUMAN[form.kind][0],
                ticket=ticket(form.key),
            )
        return Response(body, headers={'Cache-Control': 'no-store'})

    @action(detail=True, methods=['post'])
    def reply(self, request, key=None):
        form = self.form_of(key)
        if not form.active:
            raise ValidationError({'detail': 'Dieser Fragebogen ist geschlossen.'})
        number = check_ticket(request.data.get('ticket'), form.key)
        limits = ('sender:' + sender(request), PER_SENDER), ('form:{}'.format(form.pk), PER_FORM)
        if not all(below_limit(name, limit) for name, limit in limits):
            return Response({'detail': 'Gerade kommen zu viele Antworten an. Bitte versuch es in einer Stunde noch einmal.'},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        done = {
            'firstMeeting': timezone.localtime(form.first_meeting).isoformat() if form.first_meeting else None,
            'schedule': form.schedule,
        }
        if (request.data.get('website') or '').strip():
            logger.info('Fragebogen %s: Honeypot gefüllt, verworfen', form.pk)
            use_ticket(number)
            return Response(done, status=status.HTTP_201_CREATED)

        # Erst prüfen, dann Ticket und Limit verbrauchen: ein Tippfehler kostet nichts.
        serializer = SERIALIZERS[form.kind](data=request.data)
        serializer.is_valid(raise_exception=True)
        if not use_ticket(number):
            raise ValidationError({'detail': 'Dieser Bogen ist schon abgeschickt.'})
        for name, _ in limits:
            count_reply(name)
        data = serializer.validated_data
        reply = InterestReply.objects.create(
            form=form, first_name=data['firstName'].strip(), last_name=data['lastName'].strip(),
            email=data['email'], phone=data['phone'].strip(),
            answers={k: in_order(form.kind, k, v) for k, v in data.items() if k not in CONTACT},
        )
        message = EmailMessage(
            subject='{}: {} {}'.format(form.name, reply.first_name, reply.last_name),
            body=mail_body(form, reply),
            from_email=settings.SUPPORT_FROM_EMAIL,
            to=[form.recipient],
            reply_to=[reply.email],
        )
        try:
            message.send(fail_silently=False)
            reply.mailed = True
            reply.save(update_fields=['mailed'])
        except Exception:
            # Gespeichert ist die Antwort; im Admin steht sie mit "Gemailt: nein".
            logger.exception('Fragebogen %s: Mail für Antwort %s ging nicht raus', form.pk, reply.pk)
        return Response(done, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def support(self, request, key=None):
        """Kurze Nachricht bei Problemen mit dem Formular, an den Support statt an die Gruppenleitung."""
        form = self.form_of(key)
        check_support_ticket(request.data.get('ticket'), form.key)
        limits = (('support:sender:' + sender(request), SUPPORT_PER_SENDER),
                  ('support:form:{}'.format(form.pk), SUPPORT_PER_FORM))
        if not all(below_limit(name, limit) for name, limit in limits):
            return Response({'detail': 'Gerade kommen zu viele Nachrichten an. Bitte versuch es in einer Stunde noch einmal.'},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        sent = Response({'detail': 'Deine Nachricht ist unterwegs. Wir melden uns per E-Mail.'},
                        status=status.HTTP_201_CREATED)
        if (request.data.get('website') or '').strip():
            logger.info('Fragebogen %s: Honeypot im Support gefüllt, verworfen', form.pk)
            return sent

        serializer = SupportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        for name, _ in limits:
            count_reply(name)
        data = serializer.validated_data
        message = EmailMessage(
            subject='{} Fragebogen „{}“'.format(settings.SUPPORT_SUBJECT_PREFIX, form.name),
            body=support_body(form, data, request),
            from_email=settings.SUPPORT_FROM_EMAIL,
            to=list(settings.SUPPORT_RECIPIENTS),
            reply_to=[data['email']],
        )
        try:
            message.send(fail_silently=False)
        except Exception:
            logger.exception('Fragebogen %s: Supportnachricht ging nicht raus', form.pk)
            return Response({'detail': 'Die Nachricht konnte nicht versendet werden. Bitte versuch es später noch einmal.'},
                            status=status.HTTP_502_BAD_GATEWAY)
        return sent
