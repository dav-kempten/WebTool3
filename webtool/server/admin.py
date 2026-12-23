from django import forms
from django.contrib import admin
from django.contrib.auth.admin import User
from django.db.models import Q
from django.utils.text import Truncator
from server.models.collective import Collective, Session, Role
from server.models.qualification import Qualification, QualificationGroup
from server.models.instruction import Instruction, Topic
from server.models.category import Category, CategoryGroup
from server.models.tour import Tour
from server.models.requirement import Requirement
from server.models.equipment import Equipment
from server.models.calendar import Calendar, Anniversary, Vacation
from server.models.claim import ClaimRates, ClimbingPrice, ClimbingPrices
from server.user_admin import UserAdmin
from server.event_admin import InstructionAdmin, TourAdmin
from server.inlines import RoleInline


class RoleAdmin(admin.ModelAdmin):
    """Roles (Aufgaben) of guides in groups, formerly only editable in the shell."""
    list_display = ('manager', 'collective', 'order', 'description')
    list_display_links = ('manager', 'collective')
    list_filter = ('collective',)
    search_fields = (
        'manager__user__last_name', 'manager__user__first_name', 'collective__title', 'collective__name',
    )
    list_select_related = ('manager__user', 'collective__category')
    fields = ('collective', 'manager', 'order', 'description')

    def lookup_allowed(self, lookup, value, request=None):
        # A group's primary key is its OneToOne link to Category, so the group
        # filter's own lookup reads as a second relation hop to Django, which
        # then rejects it ("Filtering by collective__category__exact not allowed").
        if lookup == 'collective__category__exact':
            return True
        return super().lookup_allowed(lookup, value, request)


class CollectiveAdmin(admin.ModelAdmin):
    # The roles of a group can be edited right on the group as well.
    inlines = (RoleInline,)
    list_display = ('__str__', 'youth')
    list_filter = ('youth',)


class RequirementForm(forms.ModelForm):
    """Bietet nur Kategorien an, für die es einen Bedarf geben kann, nach Art gruppiert.

    Kurse und Touren sind dazu nach Jahreszeit geteilt, wie in der Bedarfsanzeige;
    Events haben keine.

    Ob Art und Kategorie zusammenpassen, prüft `Requirement.clean`.
    """
    GROUPS = (
        ('Kurse', Requirement.INSTRUCTION),
        ('Touren und Jugend on Tour', Requirement.TOUR),
        ('Events', Requirement.EVENT),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields.get('category')
        if field is None:  # ohne Änderungsrecht zeigt der Admin das Feld nur an
            return
        # Abgelöste Kategorien und Kursinhalte fallen weg -- außer der schon
        # gewählten, sonst ließe sich ein alter Bedarf nicht mehr sichern.
        active = Q(deprecated=False) & (Q(category_topic__isnull=True) | Q(category_topic__deprecated=False))
        selectable = active | Q(pk=self.instance.category_id)
        allowed = Q()
        choices = [('', field.empty_label)]
        for label, kind in self.GROUPS:
            fits = Requirement.category_filter(kind)
            allowed |= fits
            categories = list(Category.objects.filter(fits & selectable).order_by('name'))
            if kind == Requirement.EVENT:
                parts = [(label, categories)]
            else:
                parts = [
                    ('{} – {}'.format(label, part_label),
                     [category for category in categories if Requirement.part_of(category) == part])
                    for part, part_label in Requirement.PART_CHOICES
                ]
            choices += [
                (name, [(category.pk, str(category)) for category in rows])
                for name, rows in parts if rows
            ]
        field.queryset = Category.objects.filter(allowed & selectable)
        field.choices = choices


class RequirementAdmin(admin.ModelAdmin):
    """Bedarf je Kurs-, Touren- und Eventart -- Quelle der Bedarfsanzeige im Dashboard.

    Die Zahlen stehen direkt in der Liste, damit eine ganze Saison in einem
    Durchgang gepflegt werden kann.
    """
    form = RequirementForm
    list_display = ('bedarf', 'season', 'kind', 'jahreszeit', 'minimum', 'maximum', 'order', 'deprecated', 'notiz')
    list_display_links = ('bedarf',)
    list_editable = ('minimum', 'maximum', 'order', 'deprecated')
    # Nach Jahreszeit filtert man über die Kategorie -- dort steht sie.
    list_filter = ('season', 'kind', 'category__winter', 'category__summer', 'deprecated')
    search_fields = ('category__code', 'category__name', 'category__category_topic__title', 'comment')
    list_select_related = ('season', 'category', 'category__category_topic')
    fields = ('season', 'kind', 'category', 'minimum', 'maximum', 'order', 'comment', 'deprecated')

    @admin.display(description='Kurs-/Touren-/Eventart', ordering='category__name')
    def bedarf(self, obj):
        return obj.label

    @admin.display(description='Jahreszeit', ordering='category__winter')
    def jahreszeit(self, obj):
        return dict(Requirement.PART_CHOICES)[obj.part]

    @admin.display(description='Kommentar', ordering='comment')
    def notiz(self, obj):
        return Truncator(obj.comment).chars(60)

# Register your models here.

# Auth.User
admin.site.unregister(User)
admin.site.register(User, UserAdmin)

# Calendar
admin.site.register(Calendar)
admin.site.register(Anniversary)
admin.site.register(Vacation)

# Collective
admin.site.register(Collective, CollectiveAdmin)
admin.site.register(Session)
admin.site.register(Role, RoleAdmin)

# Qualifications
admin.site.register(Qualification)
admin.site.register(QualificationGroup)

# Mixins
admin.site.register(Category)
admin.site.register(CategoryGroup)
admin.site.register(Tour, TourAdmin)
admin.site.register(Equipment)

# Instructions
admin.site.register(Instruction, InstructionAdmin)
admin.site.register(Topic)

# Saisonplanung
admin.site.register(Requirement, RequirementAdmin)


# Abrechnung: die Sätze, ein Stand je "gültig ab" (server/claims.py).
class ClaimRatesAdmin(admin.ModelAdmin):
    list_display = ('valid_from', 'name', 'tour_short', 'tour_long', 'night_flat', 'km_car')
    fieldsets = (
        (None, {
            'fields': ('valid_from', 'name'),
            'description': 'Jede Abrechnung rechnet mit dem Stand, der am Tag der Veranstaltung galt. '
                           'Für eine Änderung der Sätze bitte einen neuen Stand mit neuem „Gültig ab“ anlegen '
                           '(„Sichern als neu“) statt diesen zu ändern – so bleiben frühere Abrechnungen '
                           'nachvollziehbar. Gruppentermine rechnen mit den Sätzen der Touren.',
        }),
        ('Tourenbetrieb und Gruppentermine', {'fields': (('tour_short', 'tour_long'),)}),
        ('Ausbildung (Kurse) nach Kategorie', {'fields': (
            ('course_1_hourly', 'course_1_short', 'course_1_long'),
            ('course_2_hourly', 'course_2_short', 'course_2_long'),
            ('course_3_hourly', 'course_3_short', 'course_3_long'),
            ('course_4_hourly', 'course_4_short', 'course_4_long'),
            'preliminary',
        )}),
        ('Übernachtung', {'fields': (('night_flat', 'night_max'),)}),
        ('Fahrtkosten', {'fields': (('km_car', 'km_bike', 'km_passenger'), ('bahncard25', 'bahncard50'))}),
    )
    save_as = True


admin.site.register(ClaimRates, ClaimRatesAdmin)


# Abrechnung Kletterschule: die Preisliste, ein Stand je "gültig ab" (server/climbing.py).
class ClimbingPriceInline(admin.TabularInline):
    model = ClimbingPrice
    fields = ('order', 'label', 'amount', 'unit', 'requirement')
    extra = 1


class ClimbingPricesAdmin(admin.ModelAdmin):
    list_display = ('valid_from', 'name')
    fields = ('valid_from', 'name')
    inlines = (ClimbingPriceInline, )
    save_as = True

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields['valid_from'].help_text = (
            'Gilt für Kurse ab diesem Tag. Für neue Preise bitte einen neuen Stand anlegen („Sichern als neu“ '
            'übernimmt die Posten) statt diesen zu ändern – so bleiben frühere Abrechnungen nachvollziehbar.')
        return form


admin.site.register(ClimbingPrices, ClimbingPricesAdmin)


# Fragebögen für Interessierte (server/interest.py): öffentlich, nur über ihren Link erreichbar.
from django.utils.html import format_html  # noqa: E402
from server.models.interest import InterestForm, InterestReply  # noqa: E402
from server.interest import mail_body  # noqa: E402


class InterestFormAdmin(admin.ModelAdmin):
    list_display = ('name', 'kind', 'active', 'first_meeting', 'replies_count', 'link_html')
    fields = ('name', 'kind', 'active', 'recipient', 'first_meeting', 'schedule', 'key', 'link_html')
    readonly_fields = ('link_html',)

    @admin.display(description='Antworten')
    def replies_count(self, obj):
        return obj.replies.count()

    @admin.display(description='Link')
    def link_html(self, obj):
        if not obj or not obj.pk:
            return 'Erscheint nach dem Sichern.'
        return format_html('<a href="{0}" target="_blank" rel="noopener">{0}</a>', obj.link)


class InterestReplyAdmin(admin.ModelAdmin):
    list_display = ('created', 'first_name', 'last_name', 'email', 'phone', 'form', 'mailed')
    list_filter = ('form', 'mailed')
    search_fields = ('first_name', 'last_name', 'email')
    readonly_fields = ('form', 'created', 'first_name', 'last_name', 'email', 'phone', 'mailed', 'summary')
    fields = readonly_fields
    list_select_related = ('form',)

    @admin.display(description='Antworten')
    def summary(self, obj):
        return format_html('<pre style="white-space: pre-wrap">{}</pre>', mail_body(obj.form, obj))

    def has_add_permission(self, request):
        return False


admin.site.register(InterestForm, InterestFormAdmin)
admin.site.register(InterestReply, InterestReplyAdmin)
