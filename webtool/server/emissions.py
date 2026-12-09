# -*- coding: utf-8 -*-
"""
Emissionsbilanz der Veranstaltungen: Vor dem Einreichen einer Abrechnung gibt
der Trainer an, wie die Gruppe angereist ist, wie oft übernachtet und was
gegessen wurde. Ohne diese Angaben lässt sich nicht einreichen; nur die
Kletterschule ist ausgenommen (Hallenkurse ohne Anreise).

Die Angaben gehören zur eingereichten Fassung (``ClaimSubmission.emission``),
werden aber je Veranstaltung ausgewertet: Wer als Zweiter aus dem Team
abrechnet, bekommt die Werte des Ersten vorgeschlagen, und der Export nimmt je
Veranstaltung die zuletzt eingereichten.

Die Geschäftsstelle lädt die Bilanz einer Saison als Excel-Datei im Aufbau der
"Übersicht TuK Emissionsbilanz": sechs Blätter (Tagestouren, mehrtägig mit
Übernachtung auf einer Alpenvereinshütte, mehrtägig sonst; jeweils noch einmal
für die Anreise nur mit öffentlichen Verkehrsmitteln) mit denselben Spalten.

Mahlzeiten werden als Anzahl je Art abgefragt, nicht als Prozent: Die Summe ist
die Zahl der gekauften Mahlzeiten, die Anteile ergeben so immer genau 100 %
und werden erst im Export ausgerechnet.
"""
import datetime
import io

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from server import claims, climbing
from server.models import ClaimSubmission
from server.models.defaults import SEASON_START_MONTH, season_year

MAX_COUNT = 9999
MAX_KM = 100000

#: Die Eingaben: Schlüssel im JSON, Text in Meldungen.
LABELS = {
    'persons': 'Anzahl Personen',
    'place': 'Veranstaltungsort',
    'busKm': 'Kilometer Sektionsbus',
    'carsFossil': 'Anzahl PKW fossil',
    'kmFossil': 'Kilometer PKW fossil',
    'carsElectric': 'Anzahl PKW elektrisch',
    'kmElectric': 'Kilometer PKW elektrisch',
    'publicPersons': 'Anzahl Personen ÖPNV',
    'publicKm': 'Gesamtkilometer ÖPNV',
    'otherCount': 'Verkehrsmittel Sonstiges',
    'otherKm': 'Kilometer Sonstiges',
    'nights': 'Anzahl Übernachtungen',
    'alpineHut': 'Übernachtung auf einer Alpenvereinshütte',
    'mealsVegan': 'Mahlzeiten vegan',
    'mealsVegetarian': 'Mahlzeiten vegetarisch',
    'mealsMeat': 'Mahlzeiten mit Fleisch',
}

#: Anzahl und Kilometer gehören zusammen: das eine nicht ohne das andere.
PAIRS = (
    ('carsFossil', 'kmFossil'),
    ('carsElectric', 'kmElectric'),
    ('publicPersons', 'publicKm'),
    ('otherCount', 'otherKm'),
)

#: Was der Server selbst einträgt, nicht der Trainer.
DERIVED = ('start', 'end', 'group')


#: Die Kilometer der Anreise; zusammen müssen es mehr als 0 sein.
KM_FIELDS = ('busKm', 'kmFossil', 'kmElectric', 'publicKm', 'otherKm')

NO_PERSONS = 'Bitte die Anzahl der Personen angeben (mindestens 1).'
NO_KM = 'Bitte die Kilometer der Anreise angeben (zusammen mehr als 0).'


def count(**kwargs):
    return serializers.IntegerField(min_value=0, max_value=MAX_COUNT, required=False, allow_null=True, default=0,
                                    **kwargs)


def km():
    return serializers.IntegerField(min_value=0, max_value=MAX_KM, required=False, allow_null=True, default=0)


class EmissionSerializer(serializers.Serializer):
    """
    Leere Zahlen zählen als 0. Es braucht aber den Ort, mindestens eine Person
    und zusammen mehr als 0 km Anreise.
    """

    persons = count()
    place = serializers.CharField(max_length=100)
    busKm = km()
    carsFossil = count()
    kmFossil = km()
    carsElectric = count()
    kmElectric = km()
    publicPersons = count()
    publicKm = km()
    otherCount = count()
    otherKm = km()
    nights = count()
    alpineHut = serializers.BooleanField(default=False)
    mealsVegan = count()
    mealsVegetarian = count()
    mealsMeat = count()


    def validate_place(self, value):
        if not value.strip():
            raise serializers.ValidationError('Bitte angeben.')
        return value.strip()

    def validate(self, data):
        for key, value in list(data.items()):
            if value is None:
                data[key] = 0
        if data['persons'] < 1:
            raise serializers.ValidationError({'persons': NO_PERSONS})
        if sum(data[key] for key in KM_FIELDS) <= 0:
            raise serializers.ValidationError(NO_KM)
        errors = {}
        for number, distance in PAIRS:
            if data[number] and not data[distance]:
                errors[distance] = 'Bitte die Kilometer angeben.'
            elif data[distance] and not data[number]:
                errors[number] = 'Bitte die Anzahl angeben.'
        if errors:
            raise serializers.ValidationError(errors)
        if not data['nights']:
            data['alpineHut'] = False
        return data


MISSING = 'Bitte zuerst die Emissionsbilanz ausfüllen.'


def readable(errors):
    """Die Fehler des Serializers als Sätze, mit dem Namen des Felds davor."""
    if not isinstance(errors, dict):
        return [MISSING]
    lines = []
    for key, messages in errors.items():
        text = ' '.join(str(m) for m in (messages if isinstance(messages, list) else [messages]))
        label = LABELS.get(key)
        lines.append('Emissionsbilanz, {}: {}'.format(label, text) if label else 'Emissionsbilanz: ' + text)
    return lines


def required(kind):
    """Die Kletterschule rechnet Hallenkurse ab: dort gibt es keine Emissionsbilanz."""
    return kind != climbing.KIND


def validated(payload, kind):
    """Die Emissionsbilanz aus dem Einreichen, geprüft; ``None`` für die Kletterschule."""
    if not required(kind):
        return None
    value = payload.get('emission') if hasattr(payload, 'get') else None
    if not isinstance(value, dict):
        raise ValidationError({'emission': [MISSING]})
    serializer = EmissionSerializer(data=value)
    if not serializer.is_valid():
        raise ValidationError({'emission': readable(serializer.errors)})
    return dict(serializer.validated_data)


#: Kurstermine in der Sektion, keine Tage draußen: Sie zählen nicht zum Zeitraum.
INDOOR_TITLES = ('vorbesprechung', 'theorie', 'theorieabend', 'anmeldeschluss')


def outdoor(event, preliminary_dates):
    """Ein Tag draußen: weder Vorbesprechung noch Theorie, auch nicht vom Trainer als Vorbesprechung markiert."""
    category = getattr(getattr(event, 'reference', None), 'category', None)
    if category is not None and category.preliminary:
        return False
    if (event.title or '').strip().lower() in INDOOR_TITLES:
        return False
    return event.start_date not in preliminary_dates


def span_of(activity, kind, data=None):
    """
    Erster und letzter Tag draußen (Kurse: über alle Kurstermine, ohne
    Vorbesprechung und Theorie). Bleibt nichts übrig, zählen alle Termine.
    """
    events = claims.claim_events(activity, kind)
    preliminary_dates = {day['date'] for day in (data or {}).get('days', ()) if day.get('kind') == 'preliminary'}
    events = [e for e in events if outdoor(e, preliminary_dates)] or events
    start = min(e.start_date for e in events)
    end = max(e.end_date or e.start_date for e in events)
    return start, end


def for_activity(values, activity, kind, data=None):
    """Speicherfertig: dazu Zeitraum (Tage draußen) und, bei Gruppenterminen, der Name der Gruppe."""
    start, end = span_of(activity, kind, data)
    stored = dict(values, start=start.isoformat(), end=end.isoformat())
    if kind == 'session' and getattr(activity, 'collective', None) is not None:
        stored['group'] = activity.collective.title
    return stored


def for_blank(values, data):
    begin = data.get('eventBegin')
    end = data.get('eventEnd') or begin
    return dict(values, start=begin.isoformat() if begin else None, end=end.isoformat() if end else None)


def inputs(stored):
    """Die Eingaben einer gespeicherten Bilanz, ohne das, was der Server ergänzt hat."""
    return {key: value for key, value in (stored or {}).items() if key not in DERIVED}


def empty(place='', persons=None, nights=None):
    values = {key: None for key in LABELS}
    values.update(place=place, persons=persons, nights=nights, alpineHut=False)
    return values


def latest_for(activity, kind):
    """Die zuletzt eingereichte Bilanz zu dieser Veranstaltung, von wem aus dem Team auch immer."""
    return ClaimSubmission.objects.filter(
        status=ClaimSubmission.SUBMITTED, blank=False, emission__isnull=False,
        **{claims.EVENT_FIELD[kind]: activity},
    ).defer('pdf').order_by('-confirmed').first()


def defaults(activity, kind, user, leaders, participants, place, nights):
    """
    Die Vorbelegung im Dialog: die zuletzt eingereichte Bilanz der Veranstaltung,
    sonst ein Vorschlag aus ihren Daten (Personen = Teilnehmer + Leitung,
    Übernachtungen = Personen × Nächte).
    """
    latest = latest_for(activity, kind)
    if latest is not None:
        own = latest.guide is not None and latest.guide.user_id == user.pk
        return dict(emission=inputs(latest.emission), emissionFrom=None if own else latest.trainer_name)
    persons = (participants + leaders) if participants else None
    return dict(
        emission=empty(place=place or '', persons=persons, nights=(persons * nights) if persons else None),
        emissionFrom=None,
    )


# --- Export für die Geschäftsstelle -------------------------------------------------

COLUMNS = (
    ('Startdatum', 11), ('Enddatum', 10.14), ('Veranstaltungsname', 35.57), ('Buchungscode/Gruppenname', 20.86),
    ('Anzahl Personen', 15.86), ('Veranstaltungsort', 21.86), ('Kilometer Sektionsbus', 21.71),
    ('Anzahl PKW fossil', 17), ('Kilometer PKW fossil', 20), ('Anzahl PKW elek.', 16.43),
    ('Kilometer PKW elek.', 19.43), ('Anzahl Personen ÖPNV', 21.71), ('Gesamtkilometer ÖPNV', 22.57),
    ('Verkehrsmittel Sonstiges', 24), ('Kilometer Sonstiges', 19.29), ('Anzahl Übernachtungen', 22.43),
    ('Anzahl gekaufter Mahlzeiten', 26.57), ('% Vegan', 8.43), ('% Vegetarisch', 13.57), ('% Fleisch', 9.43),
)

#: Die Zahlen in der Reihenfolge der Spalten E (Personen) bis O (km Sonstiges), F ist der Ort.
NUMBERS = ('busKm', 'carsFossil', 'kmFossil', 'carsElectric', 'kmElectric',
           'publicPersons', 'publicKm', 'otherCount', 'otherKm', 'nights')

SHEETS = ('TT', 'TT-Ö', 'MT_DAV', 'MT-Ö_DAV', 'MT', 'MT-Ö')

#: 0 und 100 ohne Nachkommastellen, sonst zwei: 33,33.
PERCENT_FORMAT = '[=0]0;[=100]0;0.00'
DATE_FORMAT = 'DD.MM.YYYY'


def season_bounds(season):
    """Die Saison läuft vom 1. Dezember des Vorjahrs bis Ende November."""
    return datetime.date(season - 1, SEASON_START_MONTH, 1), datetime.date(season, SEASON_START_MONTH, 1)


def process_key(submission):
    """Eine Zeile je Veranstaltung (bzw. Blanko-Reihe), egal wie viele Trainer abrechnen."""
    if submission.blank:
        return 'blank', submission.series or submission.pk
    return submission.kind, claims.event_id(submission)


def current(season):
    """Die zuletzt eingereichte Bilanz je Veranstaltung der Saison, nach Beginn sortiert."""
    first, after = season_bounds(season)
    submissions = ClaimSubmission.objects.filter(
        status=ClaimSubmission.SUBMITTED, emission__isnull=False,
        event_date__gte=first, event_date__lt=after,
    ).exclude(kind=climbing.KIND).defer('pdf').order_by('-confirmed', '-pk')
    seen, rows = set(), []
    for submission in submissions:
        key = process_key(submission)
        if key in seen:
            continue
        seen.add(key)
        rows.append(submission)
    rows.sort(key=lambda s: (start_of(s) or datetime.date.max, s.reference, s.pk))
    return rows


def as_date(value):
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def start_of(submission):
    return as_date((submission.emission or {}).get('start')) or submission.event_date


def end_of(submission):
    return as_date((submission.emission or {}).get('end')) or start_of(submission)


def number(values, key):
    return int(values.get(key) or 0)


def sheet_of(values):
    """
    Mehrtägig heißt: mit Übernachtung. "-Ö": angereist ohne Sektionsbus und PKW,
    mit öffentlichen Verkehrsmitteln. "_DAV": übernachtet auf einer Alpenvereinshütte.
    """
    multi = number(values, 'nights') > 0
    public = (not number(values, 'busKm') and not number(values, 'carsFossil')
              and not number(values, 'carsElectric') and number(values, 'publicPersons') > 0)
    if not multi:
        return 'TT-Ö' if public else 'TT'
    if values.get('alpineHut'):
        return 'MT-Ö_DAV' if public else 'MT_DAV'
    return 'MT-Ö' if public else 'MT'


def meals_of(values):
    return number(values, 'mealsVegan') + number(values, 'mealsVegetarian') + number(values, 'mealsMeat')


def share(part, total):
    return part * 100 / total if total else 0


def row_of(submission):
    values = submission.emission or {}
    meals = meals_of(values)
    return [
        start_of(submission), end_of(submission), submission.title,
        values.get('group') or submission.reference,
        number(values, 'persons'), values.get('place') or '',
        *(number(values, key) for key in NUMBERS),
        meals,
        share(number(values, 'mealsVegan'), meals),
        share(number(values, 'mealsVegetarian'), meals),
        share(number(values, 'mealsMeat'), meals),
    ]


def workbook(season):
    from openpyxl import Workbook
    from openpyxl.styles import Border, Font, Side
    from openpyxl.utils import get_column_letter

    bold = Font(bold=True)
    top = Border(top=Side(style='thin', color='000000'))

    rows = {name: [] for name in SHEETS}
    for submission in current(season):
        rows[sheet_of(submission.emission or {})].append(row_of(submission))

    book = Workbook()
    book.remove(book.active)
    for name in SHEETS:
        sheet = book.create_sheet(name)
        for index, (title, width) in enumerate(COLUMNS, start=1):
            cell = sheet.cell(row=1, column=index, value=title)
            cell.font = bold
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = 'A2'

        for offset, values in enumerate(rows[name], start=2):
            for index, value in enumerate(values, start=1):
                cell = sheet.cell(row=offset, column=index, value=value)
                if index <= 2:
                    cell.number_format = DATE_FORMAT
                elif index >= 18:
                    cell.number_format = PERCENT_FORMAT

        if not rows[name]:
            continue
        last = len(rows[name]) + 1
        total = last + 1
        # Summen wie in der Vorlage: Personen und alle Zahlen ab dem Sektionsbus.
        for index in [5] + list(range(7, 18)):
            letter = get_column_letter(index)
            sheet.cell(row=total, column=index, value='=SUM({0}2:{0}{1})'.format(letter, last))
        # Die Anteile über alle Mahlzeiten des Blatts, nicht der Durchschnitt der Zeilen.
        for index in (18, 19, 20):
            letter = get_column_letter(index)
            cell = sheet.cell(row=total, column=index, value=(
                '=IF(SUM(Q2:Q{1})>0,SUMPRODUCT({0}2:{0}{1},Q2:Q{1})/SUM(Q2:Q{1}),0)'.format(letter, last)))
            cell.number_format = PERCENT_FORMAT
        for index in range(1, len(COLUMNS) + 1):
            cell = sheet.cell(row=total, column=index)
            cell.font = bold
            cell.border = top

    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def seasons():
    """Saisons, für die es eingereichte Bilanzen gibt, und die laufende; neueste zuerst."""
    found = {season_year(day) for day in ClaimSubmission.objects.filter(
        status=ClaimSubmission.SUBMITTED, emission__isnull=False, event_date__isnull=False,
    ).values_list('event_date', flat=True)}
    found.add(season_year(timezone.localdate()))
    return sorted(found, reverse=True)


def export(request):
    """GET /api/frontend/claims/emissions/?season=2026: die Excel-Datei; ohne ``season`` die Liste der Saisons."""
    raw = request.query_params.get('season')
    if raw in (None, ''):
        return None
    try:
        season = int(raw)
    except ValueError:
        raise ValidationError({'season': 'Bitte eine Saison (Jahr) angeben.'})
    if not 2000 <= season <= 2100:
        raise ValidationError({'season': 'Bitte eine Saison (Jahr) angeben.'})
    response = HttpResponse(
        workbook(season), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Emissionsbilanz_{}.xlsx"'.format(season)
    response['Cache-Control'] = 'no-store'
    return response
