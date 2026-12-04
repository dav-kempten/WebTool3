# -*- coding: utf-8 -*-
import io
from django.db import models
from django.template.defaultfilters import date

from .event import Event
from .guide import Guide
from .mixins import (
    SectionMixin, DescriptionMixin, GuidedEventMixin,
    RequirementMixin, EquipmentMixin, StateMixin, ChapterMixin, SeasonsMixin)
from .time_base import TimeMixin
from . import fields, homepage


class CollectiveManager(models.Manager):

    def get_by_natural_key(self, category):
        return self.get(category__code=category)


class Collective(SeasonsMixin, SectionMixin, TimeMixin, DescriptionMixin, models.Model):

    objects = CollectiveManager()

    # noinspection PyUnresolvedReferences
    category = models.OneToOneField(
        'Category',
        primary_key=True,
        verbose_name='Kategorie',
        related_name='category_collective',
        on_delete=models.PROTECT,
    )

    managers = models.ManyToManyField(
        Guide, through="Role",
        db_index=True,
        verbose_name='Manager',
        related_name='collectives',
        blank=True,
        help_text="Ansprechpartner für die Gruppe",
    )

    youth = models.BooleanField(
        'Jugend',
        db_index=True,
        default=False,
        help_text="Gruppe der Jugend: ihre Termine sind immer als Jugend markiert "
                  "und erscheinen im WebTool im Abschnitt „Jugend“",
    )

    order = fields.OrderField()

    def natural_key(self):
        return self.category.code,

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Wird eine Gruppe zur Jugendgruppe, ziehen ihre Termine nach. Das
        # Abwählen lässt die Markierung der Termine stehen -- sie lässt sich
        # dann am einzelnen Termin zurücknehmen.
        if self.youth:
            self.session_list.filter(youth=False).update(youth=True)

    natural_key.dependencies = ['server.season', 'server.category']

    def __str__(self):
        return "{} ({}){}".format(self.title, self.category.code, "- internal" if self.internal else "")

    class Meta:
        get_latest_by = "updated"
        verbose_name = "Gruppe"
        verbose_name_plural = "Gruppen"
        unique_together = ('title', 'internal')
        ordering = ('order', 'name')


class SessionManager(models.Manager):

    def get_by_natural_key(self, season, reference):
        session = Event.objects.get_by_natural_key(season, reference)
        return session.session


class Session(TimeMixin, GuidedEventMixin, RequirementMixin, EquipmentMixin, StateMixin, ChapterMixin, models.Model):

    objects = SessionManager()

    collective = models.ForeignKey(
        Collective,
        db_index=True,
        verbose_name='Gruppe',
        related_name='session_list',
        on_delete=models.PROTECT,
    )

    # noinspection PyUnresolvedReferences
    categories = models.ManyToManyField(
        'Category',
        db_index=True,
        verbose_name='Weitere Kategorien',
        related_name='session_list',
        blank=True,
    )

    misc_category = models.CharField(
        'Sonstiges',
        max_length=75,
        blank=True, default='',
        help_text="Kategoriebezeichnung, wenn unter Kategorie „Sonstiges“ gewählt wurde",
    )

    ladies_only = models.BooleanField(
        'Von Frauen für Frauen',
        default=False,
    )

    # "Gruppe on Tour": der Termin öffnet sich ab `open_from` auch für
    # Teilnehmende außerhalb der Gruppe. Die Homepage nennt das nur, wenn
    # beides gesetzt ist, siehe `open_notice`.
    group_on_tour = models.BooleanField(
        'Gruppe on Tour',
        default=False,
        help_text="Der Termin steht auch Teilnehmenden außerhalb der Gruppe offen",
    )

    open_from = models.DateField(
        'Offen ab',
        blank=True, null=True,
        help_text="Ab wann sich auch andere Teilnehmende anschließen können (nur mit „Gruppe on Tour“)",
    )

    youth = models.BooleanField(
        'Jugend',
        db_index=True,
        default=False,
        help_text="Termin mit Jugendbezug, erscheint im Abschnitt „Jugend“. "
                  "Bei Terminen einer Jugendgruppe immer gesetzt",
    )

    session = models.OneToOneField(
        Event,
        primary_key=True,
        verbose_name='Veranstaltung',
        related_name='session',
        on_delete=models.PROTECT,
    )

    speaker = models.CharField(
        verbose_name='Referent',
        max_length=125,
        blank=True, default='',
        help_text="Name der/des Referenten",
        null=True,
    )

    portal = models.URLField(
        'Tourenportal',
        blank=True, default='',
        help_text="Eine URL zum Tourenportal der Alpenvereine",
    )

    message = models.TextField(blank=True, default='')  # Info vom Guide an Referat
    comment = models.TextField(blank=True, default='')  # Interna!

    @property
    def season(self):
        return self.session.season

    def save(self, *args, **kwargs):
        # Termine einer Jugendgruppe sind immer Jugendtermine.
        if self.collective_id and self.collective.youth:
            self.youth = True
        super().save(*args, **kwargs)

    def natural_key(self):
        return self.season.name, str(self.session.reference)

    natural_key.dependencies = ['server.season', 'server.event', 'server.collective']

    def __str__(self):
        return '{} - {}, {} [{}]'.format(
            self.session.title, self.collective.title, self.session.long_date(with_year=True), self.season
        )

    def category_list(self):
        categories = [self.session.reference.category.code]
        categories += list(self.categories.exclude(code='?').values_list('code', flat=True))
        if self.categories.filter(code='?').exists() and self.misc_category:
            categories.append(self.misc_category)
        return ', '.join(categories)

    def subject(self):
        return ""

    def details(self):
        output = io.StringIO()

        output.write('<h3>{}</h3>'.format(homepage.text(self.session.name)))
        output.write('<p>{}</p>'.format(homepage.rich(self.session.description)))

        #output.write('<p><strong>Termin:</strong>')
        #output.write(self.session.appointment())
        #output.write('</p>')

        guides = self.guides()
        if guides:
            output.write('<p><strong>Organisation:</strong> {}</p>'.format(homepage.text(guides)))

        notice = self.open_notice()
        if notice:
            output.write('<p><strong>Gruppe on Tour:</strong> {}</p>'.format(homepage.text(notice)))

        return output.getvalue()

    def open_notice(self):
        """Der Hinweis "Gruppe on Tour" für die Homepage -- leer, solange Haken oder Datum
        fehlen oder der Schalter "Gruppe on Tour" (server/features.py) aus ist."""
        from server import features

        if not (self.group_on_tour and self.open_from):
            return ''
        if not features.is_enabled(features.GROUP_ON_TOUR):
            return ''
        return 'Ab dem {} steht dieser Termin auch Teilnehmenden außerhalb der Gruppe offen.'.format(
            date(self.open_from, 'j. F Y'))

    class Meta:
        get_latest_by = "updated"
        verbose_name = "Gruppentermin"
        verbose_name_plural = "Gruppentermine"
        ordering = ('session__season__name', 'collective__name', 'session__start_date', )


class Role(TimeMixin, models.Model):

    collective = models.ForeignKey(
        Collective,
        db_index=True,
        verbose_name='Gruppe',
        related_name='role_list',
        on_delete=models.CASCADE,
    )

    manager = models.ForeignKey(
        Guide,
        db_index=True,
        verbose_name='Manager',
        related_name='role_list',
        on_delete=models.CASCADE,
    )

    def __str__(self):
        return "{} - {}".format(self.manager.user.get_full_name(), self.collective.name)

    order = fields.OrderField()
    description = fields.DescriptionField(blank=True, default='')

    class Meta:
        get_latest_by = "updated"
        verbose_name = "Aufgabe"
        verbose_name_plural = "Aufgaben"
        ordering = ('order', 'manager__user__last_name', 'manager__user__first_name')
