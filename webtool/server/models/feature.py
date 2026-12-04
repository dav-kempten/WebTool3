# -*- coding: utf-8 -*-
from django.conf import settings
from django.db import models


class Feature(models.Model):
    """Ein Schalter für eine Funktion im Beta-Test.

    Welche Schalter es gibt, steht im Code (`server/features.py`); hier steht
    nur, ob einer gerade an ist und wer ihn zuletzt umgelegt hat. Fehlt die
    Zeile, gilt die Funktion als aus.
    """

    key = models.SlugField(
        'Schlüssel', primary_key=True, max_length=40,
    )
    enabled = models.BooleanField('Aktiv', default=False)
    updated = models.DateTimeField('Geändert', auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Geändert von',
    )

    def __str__(self):
        return '{} ({})'.format(self.key, 'an' if self.enabled else 'aus')

    class Meta:
        verbose_name = 'Beta-Funktion'
        verbose_name_plural = 'Beta-Funktionen'
        ordering = ('key',)
