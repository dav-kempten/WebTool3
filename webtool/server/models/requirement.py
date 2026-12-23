# -*- coding: utf-8 -*-
import datetime

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Count

from . import defaults, fields
from .mixins import SeasonMixin
from .time_base import TimeMixin


class RequirementManager(models.Manager):

    def get_by_natural_key(self, season, kind, category):
        return self.get(season__name=season, kind=kind, category__code=category)


class Requirement(SeasonMixin, TimeMixin, models.Model):
    """Wie viele Veranstaltungen einer Art in einer Saison gebraucht werden.

    Touren hängen an ihrer Kategorie (Skitour, Schneeschuhtour …), Kurse an der
    Kategorie ihres Kursinhalts -- ein Topic hat seine Kategorie als
    Primärschlüssel. Events sind die Termine der Gruppen in `EVENT_CODES`, auch
    eine Gruppe hat ihre Kategorie als Primärschlüssel. Eine Kategorie plus
    `kind` bildet darum alle Seiten ab; welche Kategorien zu welcher Art passen,
    steht in `category_filter`.

    Der Bedarf darf eine Spanne sein ("Grundkurs LVS: 10-12"); dann steht die
    Untergrenze in `minimum` und die Obergrenze in `maximum`.
    """

    TOUR = 'tour'
    INSTRUCTION = 'instruction'
    EVENT = 'event'
    # Touren "Jugend on Tour": gezählt nach Tourenkategorie, aber nur Touren
    # mit gesetzter Markierung. Eigene Anzeige im Abschnitt Jugend.
    YOUTH = 'youth'
    KIND_CHOICES = (
        (INSTRUCTION, 'Kurs'),
        (TOUR, 'Tour'),
        (EVENT, 'Event'),
        (YOUTH, 'Jugend on Tour'),
    )
    KIND_LABELS = {INSTRUCTION: 'Kurse', TOUR: 'Touren', EVENT: 'Events', YOUTH: 'Jugend on Tour'}

    # Die Gruppen, deren Termine als Events zählen: Event und Jugend Event.
    # Termine anderer Gruppen haben keinen Bedarf.
    EVENT_CODES = ('EVT', 'JEV')

    # Welche Arten eine Anzeige führt: das Dashboard alle -- "Jugend on Tour"
    # zählt dort zusätzlich, die Touren bleiben auch unter Touren --, der
    # Abschnitt Jugend vorerst nur "Jugend on Tour".
    SCOPES = {
        'all': (INSTRUCTION, TOUR, EVENT, YOUTH),
        'youth': (YOUTH,),
        # Das Dashboard, solange der Schalter "Jugend" aus ist (server/features.py).
        'classic': (INSTRUCTION, TOUR, EVENT),
    }

    # Winter- und Sommerprogramm werden getrennt geplant und auch getrennt
    # angezeigt. Die Jahreszeit steht an der Kategorie (`Category.winter` /
    # `Category.summer`) und nicht am Bedarf -- dort ist sie seit jeher
    # gepflegt, und eine Kategorie wechselt sie nicht. Was keines von beiden
    # trägt, läuft ganzjährig: Hallenklettern, Kinderkurse, Yoga.
    WINTER = 'winter'
    SUMMER = 'summer'
    ALL_YEAR = 'other'
    PART_CHOICES = (
        (WINTER, 'Winter'),
        (SUMMER, 'Sommer'),
        (ALL_YEAR, 'Ganzjährig'),
    )

    # Das Programmjahr ist die Saison: beide laufen vom 1. Dezember bis zum
    # 30. November, siehe `defaults.season_year`.
    PROGRAM_START_MONTH = defaults.SEASON_START_MONTH

    # Ab September zeigt die Anzeige auf das Programm, das im Dezember beginnt:
    # drei Monate Vorlauf, weil im Spätsommer der kommende Winter geplant wird.
    # Darum folgt sie nicht einfach `Season.current` -- die schaltet erst am
    # 1. Dezember um, wenn die Planung längst läuft.
    PLANNING_LEAD_MONTH = 9

    objects = RequirementManager()

    kind = models.CharField(
        'Art',
        max_length=11,
        db_index=True,
        choices=KIND_CHOICES,
        default=TOUR,
        help_text="Zählt der Bedarf Kurse, Touren oder Events?",
    )

    # noinspection PyUnresolvedReferences
    category = models.ForeignKey(
        'Category',
        db_index=True,
        verbose_name='Kategorie',
        related_name='requirement_list',
        on_delete=models.PROTECT,
        help_text="Bei Kursen die Kategorie des Kursinhalts, bei Touren die Tourenkategorie, "
                  "bei Events Event (EVT) oder Jugend Event (JEV)",
    )

    minimum = models.PositiveSmallIntegerField(
        'Bedarf',
        blank=True, default=0,
        help_text="Wie viele Veranstaltungen mindestens gebraucht werden. 0 = kein Bedarf hinterlegt",
    )

    maximum = models.PositiveSmallIntegerField(
        'Bedarf (Obergrenze)',
        blank=True, null=True,
        help_text="Nur ausfüllen, wenn der Bedarf eine Spanne ist, z.B. 10-12",
    )

    order = fields.OrderField(help_text="Reihenfolge in der Bedarfsanzeige")

    comment = models.TextField(
        'Kommentar',
        blank=True, default='',
        help_text="Hinweis zu diesem Bedarf. Steht in der Bedarfsanzeige darunter, sichtbar für alle Angemeldeten",
    )

    def natural_key(self):
        return self.season.name, self.kind, self.category.code

    natural_key.dependencies = ['server.season', 'server.category']

    @property
    def topic(self):
        """Der Kursinhalt dieser Kategorie, falls es einen gibt."""
        Topic = apps.get_model('server', 'Topic')
        try:
            return self.category.category_topic
        except Topic.DoesNotExist:
            return None

    @property
    def label(self):
        """Die Bezeichnung, unter der die Anzeige den Bedarf führt."""
        if self.kind == self.INSTRUCTION:
            topic = self.topic
            if topic is not None:
                return topic.title
        return self.category.name

    @classmethod
    def part_of(cls, category):
        """Winter, Sommer oder ganzjährig -- abgelesen an der Kategorie."""
        if category.winter:
            return cls.WINTER
        if category.summer:
            return cls.SUMMER
        return cls.ALL_YEAR

    @classmethod
    def part_label(cls, part, year):
        """Die Überschrift des Abschnitts im Programmjahr `year`.

        Der Winter einer Saison liegt über den Jahreswechsel, der Sommer nicht:
        Saison 2027 heißt Winter 2026/27 und Sommer 2027.
        """
        if part == cls.WINTER:
            return 'Winter {}/{}'.format(year - 1, str(year)[-2:])
        if part == cls.SUMMER:
            return 'Sommer {}'.format(year)
        return 'Ganzjährig'

    @property
    def part(self):
        return self.part_of(self.category)

    @property
    def upper(self):
        """Die Obergrenze -- ohne Spanne ist sie der Bedarf selbst."""
        return self.maximum if self.maximum is not None else self.minimum

    @classmethod
    def category_filter(cls, kind):
        """Die Kategorien, für die es einen Bedarf der Art `kind` geben kann, als Q."""
        if kind == cls.INSTRUCTION:
            return models.Q(category_topic__isnull=False)
        if kind == cls.EVENT:
            return models.Q(collective=True, code__in=cls.EVENT_CODES)
        return models.Q(tour=True)

    def clean(self):
        if self.category_id:
            Category = apps.get_model('server', 'Category')
            if not Category.objects.filter(self.category_filter(self.kind), pk=self.category_id).exists():
                # Ohne Feldnamen: die Admin-Liste prüft mit, führt das Feld aber nicht.
                raise ValidationError('Die Kategorie {} passt nicht zur Art „{}“.'.format(
                    self.category, self.get_kind_display()))
        if self.maximum is not None and self.maximum < self.minimum:
            raise ValidationError({'maximum': 'Die Obergrenze darf nicht kleiner als der Bedarf sein.'})

    def __str__(self):
        span = str(self.minimum) if self.upper == self.minimum else '{}-{}'.format(self.minimum, self.maximum)
        return "{}: {} [{}]".format(self.label, span, self.season)

    class Meta:
        get_latest_by = "updated"
        verbose_name = "Bedarf"
        verbose_name_plural = "Bedarfe"
        unique_together = ('season', 'kind', 'category')
        ordering = ('kind', 'order', 'category__order', 'category__name')

    # -- Auswertung -------------------------------------------------------

    @classmethod
    def window_for_year(cls, year):
        """Der Zeitraum des Programmjahrs `year`, als [von, bis).

        Programmjahr 2027 heißt 1.12.2026 bis 30.11.2027: eine Skitour im
        Januar 2026 gehört zum vorigen Programm, eine im Januar 2027 zu diesem.
        """
        return (
            datetime.date(year - 1, cls.PROGRAM_START_MONTH, 1),
            datetime.date(year, cls.PROGRAM_START_MONTH, 1),
        )

    @classmethod
    def program_window(cls, season):
        """Der Zeitraum, den der Bedarf dieser Saison abdeckt."""
        return cls.window_for_year(int(season.name))

    @classmethod
    def program_year(cls, today=None):
        """Das Programmjahr, das gerade läuft oder als nächstes geplant wird.

        Bewusst nicht aus `Season.current` abgeleitet: der Saisonwechsel liegt
        auf dem 1. Januar und spränge damit mitten im Winter weiter -- im
        Januar zeigte die Anzeige plötzlich das übernächste Programm.
        """
        today = today or datetime.date.today()
        return today.year + 1 if today.month >= cls.PLANNING_LEAD_MONTH else today.year

    @classmethod
    def planning_season(cls, today=None):
        """Die Saison, deren Bedarf die Anzeige führt, oder None.

        Legt nichts an: `Season.for_year` würde die Saison erzeugen, und das
        gehört nicht in eine lesende Anfrage. Fehlt sie, ist schlicht noch kein
        Bedarf gepflegt.
        """
        Season = apps.get_model('server', 'Season')
        return Season.objects.filter(name=str(cls.program_year(today))).first()

    @classmethod
    def actual_counts(cls, season, kind):
        """Zahl der eingestellten Veranstaltungen je Kategorie, als {id: n}.

        Maßgeblich ist das Startdatum im Programmjahr, nicht `Event.season`:
        die Saison folgt dem Startjahr und teilt damit jeden Winter. Nebenbei
        zählt so auch eine Veranstaltung richtig mit, deren Saisonzuordnung
        noch nicht nachgezogen ist (siehe `realign_seasons`).

        Gezählt wird alles, was angelegt ist -- unabhängig vom Bearbeitungs-
        stand, denn der Bedarf fragt nach dem Planungsstand. Draußen bleiben
        gelöschte (deprecated), ausgefallene und interne Veranstaltungen.
        """
        start, end = cls.program_window(season)

        if kind in (cls.TOUR, cls.YOUTH):
            model = apps.get_model('server', 'Tour')
            tours = model.objects.filter(
                tour__start_date__gte=start, tour__start_date__lt=end,
                deprecated=False, tour__internal=False,
            )
            if kind == cls.YOUTH:
                tours = tours.filter(youth_on_tour=True)
            rows = (
                tours
                .exclude(state__canceled=True)
                .values('tour__reference__category')
                .annotate(total=Count('pk'))
            )
            return {row['tour__reference__category']: row['total'] for row in rows}

        if kind == cls.EVENT:
            model = apps.get_model('server', 'Session')
            rows = (
                model.objects
                .filter(
                    collective__category__code__in=cls.EVENT_CODES,
                    session__start_date__gte=start, session__start_date__lt=end,
                    deprecated=False, session__internal=False,
                )
                .exclude(state__canceled=True)
                .values('collective')
                .annotate(total=Count('pk'))
            )
            # Wie beim Topic: collective_id == category_id.
            return {row['collective']: row['total'] for row in rows}

        model = apps.get_model('server', 'Instruction')
        rows = (
            model.objects
            .filter(
                instruction__start_date__gte=start, instruction__start_date__lt=end,
                deprecated=False, instruction__internal=False,
            )
            .exclude(state__canceled=True)
            .values('topic')
            .annotate(total=Count('pk'))
        )
        # Ein Topic hat seine Kategorie als Primärschlüssel, topic_id == category_id.
        return {row['topic']: row['total'] for row in rows}

    @classmethod
    def overview(cls, season, scope='all'):
        """Bedarf und Ist-Stand der Saison, nach Jahreszeit und Art gegliedert.

        Die Antwort führt je Abschnitt (Winter, Sommer, ganzjährig) eine Gruppe
        je Art des Bereichs `scope` (siehe `SCOPES`): fürs Dashboard Kurse, Touren,
        Events und "Jugend on Tour", für die Jugend nur Letzteres. `entries` führt jede Art mit hinterlegtem
        Bedarf, `unplanned` jede Art ohne Vorgabe, in der trotzdem etwas
        eingestellt ist -- so fällt auf, was neben der Planung läuft, ohne die
        Summen zu verfälschen. Der Bedarfsstand rechnet allein über `entries`.

        Leere Gruppen und Abschnitte fallen weg: im Sommer gibt es bislang nur
        Kursbedarfe, dann soll dort keine leere Tourenliste stehen.

        Der gezählte Zeitraum steht mit in der Antwort, damit die Anzeige ihn
        benennen kann -- die Saisonbezeichnung allein wäre irreführend, weil das
        Programmjahr nicht das Kalenderjahr ist (siehe `program_window`).
        """
        start, end = cls.program_window(season)
        year = int(season.name)
        kinds = cls.SCOPES[scope]
        requirements = (
            cls.objects
            .filter(season=season, deprecated=False, kind__in=kinds)
            .select_related('category', 'category__category_topic')
        )

        entries = {}
        unplanned = {}
        for part, _ in cls.PART_CHOICES:
            for kind in kinds:
                entries[(part, kind)] = []
                unplanned[(part, kind)] = []

        for kind in kinds:
            counts = cls.actual_counts(season, kind)
            planned = set()
            for requirement in requirements:
                if requirement.kind != kind or requirement.minimum == 0:
                    continue
                planned.add(requirement.category_id)
                entries[(requirement.part, kind)].append(dict(
                    id=requirement.pk,
                    categoryId=requirement.category_id,
                    code=requirement.category.code,
                    name=requirement.label,
                    minimum=requirement.minimum,
                    maximum=requirement.upper,
                    actual=counts.get(requirement.category_id, 0),
                    order=requirement.order,
                    comment=requirement.comment.strip(),
                ))
            for entry in cls._unplanned(kind, counts, planned):
                unplanned[(entry.pop('part'), kind)].append(entry)

        sections = []
        for part, _ in cls.PART_CHOICES:
            groups = []
            for kind in kinds:
                rows = sorted(entries[(part, kind)], key=lambda e: (e['order'], e['name']))
                extra = sorted(unplanned[(part, kind)], key=lambda e: (-e['actual'], e['name']))
                if not rows and not extra:
                    continue
                groups.append(dict(
                    kind=kind,
                    label=cls.KIND_LABELS[kind],
                    entries=rows,
                    unplanned=extra,
                    minimum=sum(row['minimum'] for row in rows),
                    maximum=sum(row['maximum'] for row in rows),
                    actual=sum(row['actual'] for row in rows),
                ))
            if not groups:
                continue
            sections.append(dict(
                part=part,
                label=cls.part_label(part, year),
                groups=groups,
                minimum=sum(group['minimum'] for group in groups),
                maximum=sum(group['maximum'] for group in groups),
                actual=sum(group['actual'] for group in groups),
            ))
        return cls._payload(season.name, start, end, sections)

    @classmethod
    def empty_overview(cls, year):
        """Die Antwort für ein Programmjahr, dessen Saison es noch nicht gibt."""
        start, end = cls.window_for_year(year)
        return cls._payload(str(year), start, end, [])

    @staticmethod
    def _payload(season_name, start, end, sections):
        return dict(
            season=season_name,
            periodStart=start,
            periodEnd=end - datetime.timedelta(days=1),  # einschließlich, für die Anzeige
            sections=sections,
        )

    @classmethod
    def _unplanned(cls, kind, counts, planned):
        """Arten mit Veranstaltungen, für die kein Bedarf hinterlegt ist.

        Ein Bedarf von 0 zählt dabei als nicht hinterlegt: die Zeilen entstehen
        massenhaft aus `init_requirements` und sollen die Anzeige nicht als
        erfüllte Vorgabe verlassen.
        """
        missing = [category_id for category_id, total in counts.items()
                   if total and category_id not in planned]
        if not missing:
            return []
        Category = apps.get_model('server', 'Category')
        Topic = apps.get_model('server', 'Topic')
        categories = Category.objects.filter(pk__in=missing).select_related('category_topic')
        entries = []
        for category in categories:
            name = category.name
            if kind == cls.INSTRUCTION:
                try:
                    name = category.category_topic.title
                except Topic.DoesNotExist:
                    pass
            entries.append(dict(
                part=cls.part_of(category),
                id=None,
                categoryId=category.pk,
                code=category.code,
                name=name,
                minimum=0,
                maximum=0,
                actual=counts[category.pk],
                order=category.order,
                comment='',
            ))
        return entries
