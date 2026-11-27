# -*- coding: utf-8 -*-
from django.conf import settings
from django.db import models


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
    kind = models.CharField('Art', max_length=6, choices=(('tour', 'Tour'), ('course', 'Kurs')))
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
    version = models.PositiveSmallIntegerField('Fassung', null=True, blank=True)
    data = models.JSONField('Angaben')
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
