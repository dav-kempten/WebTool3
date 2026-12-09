# -*- coding: utf-8 -*-
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class ClaimSubmission(models.Model):
    """Eine eingereichte Abrechnung (server/submissions.py).

    Der Trainer reicht seine Abrechnung im WebTool ein und bestätigt sie mit
    einem Einmalcode, der an seine in der Mitgliederverwaltung hinterlegte
    E-Mail-Adresse geht. Erst dann gilt sie als eingereicht; das PDF und seine
    Prüfsumme werden in diesem Moment festgeschrieben.

    Nichts wird überschrieben oder gelöscht: Eine Korrektur ist eine neue
    Fassung, die vorige bleibt als "ersetzt" stehen, mit ihren Vermerken
    "geprüft" und "ausgezahlt". Tour, Kurs und Trainer stehen zusätzlich als
    Text darin, damit der Beleg auch ohne sie noch lesbar ist.
    """

    PENDING = 'pending'
    SUBMITTED = 'submitted'
    SUPERSEDED = 'superseded'
    STATUS_CHOICES = (
        (PENDING, 'Wartet auf Bestätigung'),
        (SUBMITTED, 'Eingereicht'),
        (SUPERSEDED, 'Ersetzt'),
    )

    tour = models.ForeignKey(
        'Tour', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='claim_submissions', verbose_name='Tour',
    )
    instruction = models.ForeignKey(
        'Instruction', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='claim_submissions', verbose_name='Kurs',
    )
    session = models.ForeignKey(
        'Session', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='claim_submissions', verbose_name='Gruppentermin',
    )
    KIND_CHOICES = (('tour', 'Tour'), ('course', 'Kurs'), ('session', 'Gruppentermin'), ('climbing', 'Kletterschule'))
    kind = models.CharField('Art', max_length=8, choices=KIND_CHOICES)
    # Blanko-Formular: keine Veranstaltung im WebTool, die Angaben stehen in `data`.
    # Ihre Fassungen hängen über `series` zusammen (die Id der ersten Fassung),
    # weil es keine Tour und keinen Kurs gibt, an dem sie sich erkennen ließen.
    blank = models.BooleanField('Blanko', default=False)
    series = models.PositiveIntegerField('Reihe', null=True, blank=True)
    reference = models.CharField('Buchungscode', max_length=20)
    title = models.CharField('Veranstaltung', max_length=200)

    guide = models.ForeignKey(
        'Guide', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='claim_submissions', verbose_name='Trainer',
    )
    trainer_name = models.CharField('Name', max_length=100)

    status = models.CharField('Status', max_length=12, choices=STATUS_CHOICES, default=PENDING)

    # Wie weit die Geschäftsstelle ist (server/claim_office.py). Maßgeblich bei der
    # neuesten Fassung eines Vorgangs; eine Korrektur fängt wieder bei "eingereicht" an.
    STAGE_SUBMITTED = 'submitted'
    STAGE_WORKING = 'working'
    STAGE_QUERY = 'query'
    STAGE_APPROVED = 'approved'
    STAGE_PAID = 'paid'
    STAGE_CHOICES = (
        (STAGE_SUBMITTED, 'Eingereicht'),
        (STAGE_WORKING, 'In Bearbeitung'),
        (STAGE_QUERY, 'Rückfrage'),
        (STAGE_APPROVED, 'Geprüft'),
        (STAGE_PAID, 'Ausgezahlt'),
    )
    stage = models.CharField('Bearbeitungsstand', max_length=10, choices=STAGE_CHOICES, default=STAGE_SUBMITTED)
    handler = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='In Bearbeitung von',
    )
    # Die offene Rückfrage an den Trainer; er sieht sie im Abrechnungsdialog.
    query = models.TextField('Rückfrage', blank=True, default='')
    # Beginn der Veranstaltung, für den Saisonfilter -- auch wenn Tour oder Kurs verschwinden.
    event_date = models.DateField('Veranstaltung am', null=True, blank=True)
    version = models.PositiveSmallIntegerField('Fassung', null=True, blank=True)
    data = models.JSONField('Angaben')
    # Die Emissionsbilanz der Veranstaltung (server/emissions.py), Pflicht beim
    # Einreichen außer für die Kletterschule; leer bei Abrechnungen von davor.
    emission = models.JSONField('Emissionsbilanz', null=True, blank=True)
    total = models.DecimalField('Ergebnis', max_digits=9, decimal_places=2)
    created = models.DateTimeField('Angelegt', auto_now_add=True)

    code_hash = models.CharField('Code (Hash)', max_length=128)
    code_email = models.EmailField('Code gesendet an')
    code_expires = models.DateTimeField('Code gültig bis')
    attempts = models.PositiveSmallIntegerField('Fehlversuche', default=0)

    confirmed = models.DateTimeField('Eingereicht', null=True, blank=True)
    confirmed_from = models.CharField('Eingereicht von (IP)', max_length=100, blank=True, default='')
    pdf = models.BinaryField('PDF', null=True, blank=True, editable=False)
    sha256 = models.CharField('SHA-256 des PDFs', max_length=64, blank=True, default='')
    # Die hochgeladenen Belege dieser Fassung; sie stehen auch im PDF. Eine
    # Korrektur kann sie übernehmen, daher viele zu viele.
    receipts = models.ManyToManyField('ClaimReceipt', blank=True, related_name='submissions', verbose_name='Belege')

    approved = models.DateTimeField('Geprüft', null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Geprüft von',
    )
    paid = models.DateTimeField('Ausgezahlt', null=True, blank=True)
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Ausgezahlt von',
    )

    def __str__(self):
        return '{} {} Fassung {}'.format(self.reference, self.trainer_name, self.version or '-')

    class Meta:
        verbose_name = 'Eingereichte Abrechnung'
        verbose_name_plural = 'Eingereichte Abrechnungen'
        ordering = ('-confirmed', '-created')


class ClaimEvent(models.Model):
    """Ein Eintrag in der Historie einer Abrechnung: wer wann was getan hat.

    Gehört zu der Fassung, an der es geschah; die Historie eines Vorgangs sind
    die Einträge all seiner Fassungen. Interne Notizen sieht der Trainer nie.
    """

    SUBMITTED = 'submitted'
    TAKE = 'take'
    RELEASE = 'release'
    QUERY = 'query'
    UNQUERY = 'unquery'
    APPROVE = 'approve'
    UNAPPROVE = 'unapprove'
    PAY = 'pay'
    UNPAY = 'unpay'
    NOTE = 'note'
    ACTION_CHOICES = (
        (SUBMITTED, 'Eingereicht'),
        (TAKE, 'Übernommen'),
        (RELEASE, 'Freigegeben'),
        (QUERY, 'Rückfrage'),
        (UNQUERY, 'Rückfrage zurückgenommen'),
        (APPROVE, 'Geprüft'),
        (UNAPPROVE, 'Geprüft zurückgenommen'),
        (PAY, 'Ausgezahlt'),
        (UNPAY, 'Ausgezahlt zurückgenommen'),
        (NOTE, 'Notiz'),
    )

    submission = models.ForeignKey(
        ClaimSubmission, on_delete=models.CASCADE, related_name='events', verbose_name='Fassung',
    )
    action = models.CharField('Aktion', max_length=10, choices=ACTION_CHOICES)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Von',
    )
    created = models.DateTimeField('Zeitpunkt', default=timezone.now)
    text = models.TextField('Text', blank=True, default='')
    internal = models.BooleanField('Intern', default=False)

    def __str__(self):
        return '{} {}'.format(self.submission_id, self.action)

    class Meta:
        verbose_name = 'Historie einer Abrechnung'
        verbose_name_plural = 'Historie der Abrechnungen'
        ordering = ('created', 'pk')


class ClaimReceipt(models.Model):
    """Ein hochgeladener Beleg zu einer Abrechnung (server/receipts.py).

    Gespeichert wird nicht die Originaldatei, sondern ihre Seiten als
    Graustufenbild in Druckauflösung (ClaimReceiptPage); daraus entsteht beim
    Erzeugen des PDFs die passend verkleinerte Fassung. Ein Beleg, den keine
    Abrechnung verwendet, wird nach ein paar Tagen gelöscht.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+', verbose_name='Hochgeladen von',
    )
    label = models.CharField('Beschreibung', max_length=80, blank=True, default='')
    filename = models.CharField('Dateiname', max_length=120, blank=True, default='')
    created = models.DateTimeField('Hochgeladen', default=timezone.now)
    # Geschätzte Größe im PDF bei bester Qualität, für die Anzeige im Dialog.
    size = models.PositiveIntegerField('Größe im PDF (geschätzt)', default=0)
    thumb = models.BinaryField('Vorschau', editable=False)

    def __str__(self):
        return self.label or self.filename or str(self.pk)

    class Meta:
        verbose_name = 'Beleg'
        verbose_name_plural = 'Belege'
        ordering = ('pk',)


class ClaimReceiptPage(models.Model):
    """Eine Seite eines Belegs, als Graustufen-JPEG in Druckauflösung."""

    receipt = models.ForeignKey(ClaimReceipt, on_delete=models.CASCADE, related_name='pages', verbose_name='Beleg')
    number = models.PositiveSmallIntegerField('Seite')
    image = models.BinaryField('Bild', editable=False)
    width = models.PositiveIntegerField('Breite (px)')
    height = models.PositiveIntegerField('Höhe (px)')

    class Meta:
        verbose_name = 'Belegseite'
        verbose_name_plural = 'Belegseiten'
        ordering = ('receipt', 'number')


def rate(name, default, decimals=2, **kwargs):
    return models.DecimalField(name, max_digits=7, decimal_places=decimals, default=Decimal(default), **kwargs)


class ClaimRates(models.Model):
    """Ein Stand der Abrechnungssätze (server/claims.py), gepflegt im Django-Admin.

    Jede Abrechnung rechnet mit dem Stand, der am Tag der Veranstaltung galt
    (der jüngste mit "gültig ab" an oder vor diesem Tag; liegt die Veranstaltung
    vor dem ersten Stand, gilt der erste). Eine Erhöhung legt man als neuen
    Stand an, statt den alten zu ändern: So bleibt nachvollziehbar, womit
    frühere Abrechnungen gerechnet wurden. Gruppentermine rechnen mit den
    Sätzen der Touren.
    """

    valid_from = models.DateField('Gültig ab', unique=True,
                                  help_text='Gilt für Veranstaltungen ab diesem Tag')
    name = models.CharField(
        'Grundlage', max_length=200,
        help_text='Steht in der Fußzeile des PDFs, z. B. "Abrechnungsleitfaden der Sektion, Stand August 2025; '
                  'Formular Version 1/2026"',
    )

    tour_short = rate('Tour/Gruppentermin bis 6 Std.', '25')
    tour_long = rate('Tour/Gruppentermin ab 6 Std.', '40')

    course_1_hourly = rate('Kat. I: je Std. bis 3 Std.', '7')
    course_1_short = rate('Kat. I: bis 6 Std.', '20')
    course_1_long = rate('Kat. I: ab 6 Std.', '35')
    course_2_hourly = rate('Kat. II: je Std. bis 3 Std.', '9')
    course_2_short = rate('Kat. II: bis 6 Std.', '30')
    course_2_long = rate('Kat. II: ab 6 Std.', '55')
    course_3_hourly = rate('Kat. III: je Std. bis 3 Std.', '11')
    course_3_short = rate('Kat. III: bis 6 Std.', '40')
    course_3_long = rate('Kat. III: ab 6 Std.', '70')
    course_4_hourly = rate('Kat. IV: je Std. bis 3 Std.', '13')
    course_4_short = rate('Kat. IV: bis 6 Std.', '50')
    course_4_long = rate('Kat. IV: ab 6 Std.', '85')
    preliminary = rate('Vorbesprechung (Kurs)', '10')

    night_flat = rate('Übernachtung pauschal', '25')
    night_max = rate('Übernachtung mit Beleg höchstens', '50')

    km_car = rate('PKW je km', '0.20')
    km_bike = rate('Fahrrad je km', '0.15')
    km_passenger = rate('Leiter als Mitfahrer je km', '0.07')
    bahncard25 = rate('Bahn mit BahnCard 25 (Faktor)', '1.05', decimals=3)
    bahncard50 = rate('Bahn mit BahnCard 50 (Faktor)', '1.10', decimals=3)

    def __str__(self):
        return 'Sätze ab {:%d.%m.%Y}'.format(self.valid_from)

    class Meta:
        verbose_name = 'Abrechnungssätze'
        verbose_name_plural = 'Abrechnungssätze'
        ordering = ('-valid_from',)


class ClimbingPrices(models.Model):
    """Ein Stand der Preisliste "Abrechnung Kletterschule" (server/climbing.py).

    Wie bei den Abrechnungssätzen gilt der Stand vom Tag des Kurses; für neue
    Preise legt man einen neuen Stand an ("Sichern als neu" übernimmt die Posten).
    """

    valid_from = models.DateField('Gültig ab', unique=True, help_text='Gilt für Kurse ab diesem Tag')
    name = models.CharField(
        'Grundlage', max_length=200,
        help_text='Steht in der Fußzeile des PDFs, z. B. "Abrechnung Kletterschule, Version 11/2026"',
    )

    def __str__(self):
        return 'Kletterschule ab {:%d.%m.%Y}'.format(self.valid_from)

    class Meta:
        verbose_name = 'Preisliste Kletterschule'
        verbose_name_plural = 'Preislisten Kletterschule'
        ordering = ('-valid_from',)


class ClimbingPrice(models.Model):
    """Ein Posten der Preisliste: Kurs zum Ankreuzen, je Stunde oder je Tag."""

    FLAT, HOUR, DAY = 'flat', 'hour', 'day'
    UNIT_CHOICES = ((FLAT, 'je Kurs (ankreuzen)'), (HOUR, 'je Stunde'), (DAY, 'je Tag'))

    prices = models.ForeignKey(ClimbingPrices, on_delete=models.CASCADE, related_name='items',
                               verbose_name='Preisliste')
    label = models.CharField('Posten', max_length=100,
                             help_text='Bleibt der Name über die Stände gleich, finden Korrekturen ihn wieder.')
    amount = rate('Betrag', '0')
    unit = models.CharField('Einheit', max_length=4, choices=UNIT_CHOICES, default=FLAT)
    requirement = models.CharField('Voraussetzung', max_length=120, blank=True, default='',
                                   help_text='z. B. "mind. JL + Aufbaumodul oder TC oder Kletterbetreuer*in"')
    order = models.PositiveSmallIntegerField('Reihenfolge', default=0)

    def __str__(self):
        return self.label

    class Meta:
        verbose_name = 'Posten'
        verbose_name_plural = 'Posten'
        ordering = ('order', 'pk')
        unique_together = (('prices', 'label'),)
