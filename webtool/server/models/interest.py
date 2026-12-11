# -*- coding: utf-8 -*-
"""
Fragebögen für Interessierte, z. B. für eine neue Gruppe: eine öffentliche
Seite ohne Anmeldung, erreichbar nur über ihren Link (/mitmachen/<Schlüssel>)
und sonst nirgends verlinkt. Fragen und Texte stehen im Frontend
(features/interest); hier stehen nur der Schlüssel, wohin die Antworten gehen
und der Termin, den erst sieht, wer den Bogen abgeschickt hat.
"""
import secrets

from django.conf import settings
from django.db import models


def new_key():
    """22 Zeichen aus dem URL-Alphabet: nicht zu erraten, aber kurz genug für einen Link."""
    return secrets.token_urlsafe(16)


def default_recipient():
    return settings.SUPPORT_RECIPIENTS[0]


class InterestForm(models.Model):
    key = models.CharField(
        'Schlüssel', max_length=40, unique=True, default=new_key,
        help_text='Teil des Links. Wer ihn ändert, macht den alten Link ungültig.',
    )
    kind = models.SlugField(
        'Fragebogen', max_length=40,
        help_text='Welcher Fragebogen im WebTool gezeigt wird, z. B. "climbing-group".',
    )
    name = models.CharField('Bezeichnung', max_length=100)
    recipient = models.EmailField(
        'Antworten an', default=default_recipient,
        help_text='Jede Antwort geht von django@dav-kempten.de an diese Adresse.',
    )
    first_meeting = models.DateTimeField(
        'Erster Termin', null=True, blank=True,
        help_text='Erscheint erst nach dem Abschicken.',
    )
    schedule = models.CharField(
        'Regeltermin', max_length=100, blank=True,
        help_text='Erscheint erst nach dem Abschicken, z. B. "Immer donnerstags, 19–21 Uhr".',
    )
    active = models.BooleanField('Offen', default=True, help_text='Geschlossen zeigt der Link nur einen Hinweis.')
    created = models.DateTimeField('Angelegt', auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def link(self):
        return 'https://webtool.dav-kempten.de/mitmachen/{}'.format(self.key)

    class Meta:
        verbose_name = 'Fragebogen für Interessierte'
        verbose_name_plural = 'Fragebögen für Interessierte'
        ordering = ('-created',)


class InterestReply(models.Model):
    form = models.ForeignKey(InterestForm, on_delete=models.CASCADE, related_name='replies', verbose_name='Fragebogen')
    created = models.DateTimeField('Eingegangen', auto_now_add=True)
    first_name = models.CharField('Vorname', max_length=60)
    last_name = models.CharField('Nachname', max_length=60)
    email = models.EmailField('E-Mail')
    phone = models.CharField('Telefon', max_length=40, blank=True)
    answers = models.JSONField('Antworten', default=dict)
    mailed = models.BooleanField('Gemailt', default=False, help_text='Aus, wenn die Mail nicht rausging.')

    def __str__(self):
        return '{} {}'.format(self.first_name, self.last_name)

    class Meta:
        verbose_name = 'Antwort auf einen Fragebogen'
        verbose_name_plural = 'Antworten auf Fragebögen'
        ordering = ('-created',)
