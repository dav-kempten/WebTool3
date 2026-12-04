# -*- coding: utf-8 -*-
"""
Funktionen im Beta-Test, an- und abschaltbar vom Administrator im Dashboard.

Ein Schalter gilt für alle Nutzer: ist er aus, zeigt das Frontend die Funktion
nicht und das Backend lehnt sie ab. Ein neuer Schalter braucht nur einen
Eintrag in FEATURES; die Zeile in der Datenbank entsteht beim ersten Umlegen.
Ist eine Funktion fertig erprobt, fliegt ihr Eintrag hier wieder heraus und
mit ihm die Abfrage an der Stelle, die er schützt.
"""
from collections import namedtuple

FeatureInfo = namedtuple('FeatureInfo', 'key name description')

CLAIM = 'claim'
YOUTH = 'youth'
GROUP_ON_TOUR = 'group-on-tour'

FEATURES = (
    FeatureInfo(
        CLAIM,
        'Abrechnung',
        'Trainer erstellen in Tour und Kurs ihre Abrechnung und reichen sie per E-Mail-Code ein.',
    ),
    FeatureInfo(
        YOUTH,
        'Jugend',
        'Reiter „Jugend“ mit Jugend on Tour, Jugendgruppen und Events mit Jugendbezug, das Häkchen '
        '„Jugend“ am Gruppentermin und der Bedarf „Jugend on Tour“ im Dashboard.',
    ),
    FeatureInfo(
        GROUP_ON_TOUR,
        'Gruppe on Tour',
        'Gruppentermine öffnen sich ab einem Datum auch für andere; die Homepage zeigt dazu einen Hinweis.',
    ),
)

KEYS = {f.key for f in FEATURES}


def is_enabled(key):
    """An nur, wenn die Zeile existiert und eingeschaltet ist."""
    from server.models import Feature

    if key not in KEYS:
        raise KeyError(key)
    return Feature.objects.filter(key=key, enabled=True).exists()


def overview():
    """Alle bekannten Schalter mit ihrem Zustand, in der Reihenfolge von FEATURES."""
    from server.models import Feature

    stored = {f.key: f for f in Feature.objects.filter(key__in=KEYS)}
    return [
        dict(key=f.key, name=f.name, description=f.description,
             enabled=bool(stored.get(f.key) and stored[f.key].enabled))
        for f in FEATURES
    ]


def switch(key, enabled, user):
    from server.models import Feature

    if key not in KEYS:
        raise KeyError(key)
    Feature.objects.update_or_create(key=key, defaults=dict(enabled=enabled, updated_by=user))
