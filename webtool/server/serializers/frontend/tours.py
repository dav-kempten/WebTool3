from rest_framework import serializers
from rest_framework.reverse import reverse
from django.core.mail import send_mail

from server.models import (
    Tour, Guide, Category, Equipment, State, get_default_state, Event,
    Skill, Fitness, Topic)
from server.serializers.frontend.core import EventSerializer, InternalFieldsMixin, MoneyField, create_event, update_event, move_to_year_season

#: Obergrenze für Zusatzkategorien einer Tour, siehe validate_categoryIds.
MAX_EXTRA_CATEGORIES = 3


def is_youth_category(category):
    """Jugendtour (Sommer/Winter), Jugend-Erlebnisfreizeit … -- am Namen erkannt."""
    return category is not None and 'Jugend' in getattr(category, 'name', '')


def youth_by_category(category, categories):
    """Ob Haupt- oder eine Zusatzkategorie die Tour als "Jugend on Tour" ausweist."""
    return is_youth_category(category) or any(is_youth_category(c) for c in categories or ())


class TourListSerializer(serializers.ModelSerializer):

    id = serializers.PrimaryKeyRelatedField(source='pk', read_only=True)  # ? #
    reference = serializers.CharField(source='tour.reference.__str__', read_only=True)  # ? #
    title = serializers.SerializerMethodField()
    startDate = serializers.DateField(source='tour.start_date', read_only=True)
    endDate = serializers.DateField(source='tour.end_date', read_only=True)
    guideId = serializers.PrimaryKeyRelatedField(source='guide_id', read_only=True)
    # Das Team zählt beim Bearbeiten und Abrechnen wie die Leitung.
    teamIds = serializers.PrimaryKeyRelatedField(source='team', many=True, read_only=True)
    ladiesOnly = serializers.BooleanField(source='ladies_only', read_only=True)
    winter = serializers.BooleanField(source='tour.reference.category.winter', read_only=True)
    summer = serializers.BooleanField(source='tour.reference.category.summer', read_only=True)
    youthOnTour = serializers.BooleanField(source='youth_on_tour', default=False)
    minQuantity = serializers.IntegerField(source='min_quantity', read_only=True)
    maxQuantity = serializers.IntegerField(source='max_quantity', read_only=True)
    curQuantity = serializers.IntegerField(source='cur_quantity', read_only=True)
    stateId = serializers.PrimaryKeyRelatedField(source='state_id', read_only=True)  # ? #
    url = serializers.SerializerMethodField()

    class Meta:
        model = Tour
        fields = (
            'id',
            'reference',
            'title',
            'startDate',
            'endDate',
            'guideId',
            'teamIds',
            'ladiesOnly',
            'winter',
            'summer',
            'youthOnTour',
            'minQuantity', 'maxQuantity', 'curQuantity',
            'stateId',
            'url'
        )

    def get_url(self, obj):
        request = self.context['request']
        return reverse('tours-detail', args=[obj.pk], request=request)

    def get_title(self, obj):
        return obj.tour.title


class TourSerializer(InternalFieldsMixin, serializers.ModelSerializer):
    id = serializers.PrimaryKeyRelatedField(source='pk', queryset=Tour.objects.all(), default=None, allow_null=True)
    reference = serializers.CharField(source='tour.reference.__str__', read_only=True)

    guideId = serializers.PrimaryKeyRelatedField(
        source='guide', default=None, allow_null=True, queryset=Guide.objects.all()
    )
    teamIds = serializers.PrimaryKeyRelatedField(
        source='team', many=True, default=[], queryset=Guide.objects.all()
    )

    category = serializers.PrimaryKeyRelatedField(
        default=None, allow_null=True, write_only=True, queryset=Category.objects.all()
    )

    categoryId = serializers.PrimaryKeyRelatedField(
        default=None, allow_null=True, source='tour.reference.category', queryset=Category.objects.all()
    )

    categoryIds = serializers.PrimaryKeyRelatedField(
        source='categories', many=True, default=[], queryset=Category.objects.all()
    )
    tour = EventSerializer(default={})
    deadline = EventSerializer(default={})
    preliminary = EventSerializer(default={}, allow_null=True)
    info = serializers.CharField(default='', allow_blank=True)
    ladiesOnly = serializers.BooleanField(source='ladies_only', default=False)
    youthOnTour = serializers.BooleanField(source='youth_on_tour', default=False)
    relaxed = serializers.BooleanField(default=False)
    mountainBus = serializers.BooleanField(source='mountain_bus', default=False)
    kvLink = serializers.URLField(source='kv_link', max_length=200, default='', allow_blank=True)
    miscCategory = serializers.CharField(source='misc_category', max_length=75, default='', allow_blank=True)
    qualificationIds = serializers.PrimaryKeyRelatedField(
        source='qualifications', many=True, default=[], queryset=Topic.objects.all()
    )
    preconditions = serializers.CharField(default='', allow_blank=True)

    equipmentIds = serializers.PrimaryKeyRelatedField(
        source='equipments', many=True, default=[], queryset=Equipment.objects.all()
    )
    miscEquipment = serializers.CharField(source='misc_equipment', max_length=75, default='', allow_blank=True)
    equipmentService = serializers.BooleanField(source='equipment_service', default=False)

    skillId = serializers.PrimaryKeyRelatedField(
        source='skill', default=None, allow_null=True, required=False, queryset=Skill.objects.all()
    )
    fitnessId = serializers.PrimaryKeyRelatedField(
        source='fitness', default=None, allow_null=True, required=False, queryset=Fitness.objects.all()
    )

    admission = MoneyField()
    advances = MoneyField()
    advancesInfo = serializers.CharField(source='advances_info', default='', allow_blank=True)
    extraCharges = MoneyField(source='extra_charges')
    extraChargesInfo = serializers.CharField(source='extra_charges_info', max_length=75, default='', allow_blank=True)
    minQuantity = serializers.IntegerField(source='min_quantity', default=0)
    maxQuantity = serializers.IntegerField(source='max_quantity', default=0)
    curQuantity = serializers.IntegerField(source='cur_quantity', default=0)

    portal = serializers.URLField(default='', allow_blank=True)
    deprecated = serializers.BooleanField(default=False, required=False)
    stateId = serializers.PrimaryKeyRelatedField(source='state', required=False, queryset=State.objects.all())

    message = serializers.CharField(default='', required=False, allow_null=True, allow_blank=True)
    comment = serializers.CharField(default='', required=False, allow_null=True, allow_blank=True)

    # Administrative Felder fehlen noch !

    class Meta:
        model = Tour
        fields = (
            'id', 'reference',
            'guideId', 'teamIds',
            'categoryId', 'category', 'categoryIds',
            'tour', 'deadline', 'preliminary',
            'info',
            'ladiesOnly', 'youthOnTour', 'relaxed', 'mountainBus',
            'kvLink',
            'miscCategory',
            'qualificationIds', 'preconditions',
            'equipmentIds', 'miscEquipment', 'equipmentService',
            'skillId', 'fitnessId',
            'admission', 'advances', 'advancesInfo', 'extraCharges', 'extraChargesInfo',
            'minQuantity', 'maxQuantity', 'curQuantity',
            'portal', 'deprecated', 'stateId',
            'message', 'comment'
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # A removed preliminary is kept (and reused on re-add) but hidden from the frontend.
        if instance.preliminary_id and instance.preliminary.deprecated:
            data['preliminary'] = None
        return data

    def validate_categoryIds(self, value):
        # Spiegelt die Obergrenze des Tourenformulars, damit sie auch für
        # Zugriffe gilt, die nicht über das Formular laufen.
        if len(value) > MAX_EXTRA_CATEGORIES:
            raise serializers.ValidationError(
                "Höchstens {} Zusatzkategorien pro Tour.".format(MAX_EXTRA_CATEGORIES)
            )
        return value

    def validate(self, data):
        if self.instance is not None:
            # This is the Update case

            tour = self.instance

            instance_data = data.get('pk')
            if instance_data is None:
                raise serializers.ValidationError("instance Id is missing")
            elif instance_data.pk != tour.pk:
                raise serializers.ValidationError("Wrong instance Id")

            tour_data = data.get('tour')
            if tour_data is not None:
                tour_instance = tour_data.get('pk')
                if tour_instance is None:
                    raise serializers.ValidationError("tour Id is missing")
                elif tour_instance.pk != tour.tour_id:
                    raise serializers.ValidationError("Wrong meeting Id")

            deadline_data = data.get('deadline')
            if deadline_data is not None:
                deadline_instance = deadline_data.get('pk')
                if deadline_instance is None:
                    raise serializers.ValidationError("deadline is not defined")
                elif deadline_instance.pk != tour.deadline_id:
                    raise serializers.ValidationError("Wrong deadline Id")

            preliminary_data = data.get('preliminary')
            if preliminary_data is not None:
                preliminary_instance = preliminary_data.get('pk')
                # No id means "add a preliminary" — valid whether none exists yet,
                # a previous one was removed, or (idempotently) one is already
                # active. Only a mismatched id is rejected.
                if preliminary_instance is not None and preliminary_instance.pk != tour.preliminary_id:
                    raise serializers.ValidationError("Wrong preliminary Id")

        return data

    def create(self, validated_data):
        instance = validated_data.pop('pk')
        if instance:
            # Kein Upsert: ein POST mit der Id eines bestehenden Termins lief
            # sonst an der Objektprüfung der View (Eigentümer, Status) vorbei.
            raise serializers.ValidationError({'id': 'Bestehende Termine werden per PUT geändert.'})
        else:
            tour_data = validated_data.pop('tour')
            tour_data.update({'new': True})
            deadline_data = validated_data.pop('deadline')
            preliminary_data = validated_data.pop('preliminary')
            info = validated_data.pop('info')
            team = validated_data.pop('team')
            qualifications = validated_data.pop('qualifications')
            equipments = validated_data.pop('equipments')
            state = validated_data.pop('state', get_default_state())
            category = validated_data.pop('category')
            categories = validated_data.pop('categories')
            # Eine Jugendkategorie, ob Haupt- oder Zusatzkategorie, macht die
            # Tour zu "Jugend on Tour".
            youth_on_tour = validated_data.pop('youth_on_tour')
            if youth_by_category(category, categories):
                youth_on_tour = True

            if not 'start_date' in tour_data:
                raise serializers.ValidationError("Tour 'start_date' have to be defined")

            if category:
                tour_event = create_event(tour_data, dict(category=category, type=dict(tour=True)))
            else:
                raise serializers.ValidationError("Tour needs a category for creation")

            if not deadline_data:
                raise serializers.ValidationError("Deadline have to be defined")

            deadline_event = create_event(deadline_data, dict(category=None, season=tour_event.season, type=dict(deadline=True)))

            if not preliminary_data:
                tour = Tour.objects.create(tour=tour_event, deadline=deadline_event, preliminary=None,
                                           state=state, youth_on_tour=youth_on_tour, **validated_data)
            else:
                preliminary_event = create_event(preliminary_data, dict(category=None, season=tour_event.season, type=dict(preliminary=True)))
                tour = Tour.objects.create(tour=tour_event, deadline=deadline_event, preliminary=preliminary_event,
                                        state=state, youth_on_tour=youth_on_tour, **validated_data)
                update_event(Event.objects.get(pk=tour.preliminary.pk), dict(title="VB " + str(tour.tour.reference),
                                                                             name="Vorbesprechung "+ str(tour.tour.reference)), self.context)

            update_event(Event.objects.get(pk=tour.deadline.pk), dict(title="AS " + str(tour.tour.reference),
                                                                      name="Anmeldeschluss für " + str(tour.tour.reference)), self.context)
            tour.categories.set(categories)
            tour.info = info
            tour.team.set(team)
            tour.qualifications.set(qualifications)
            tour.equipments.set(equipments)

            return tour

    def update(self, instance, validated_data):
        instance.guide = validated_data.get('guide', instance.guide)
        team = validated_data.get('team')
        if team is not None:
            instance.team.set(team)
        tour_data = validated_data.get('tour')
        if tour_data is not None:
            tour = Event.objects.get(pk=tour_data.get('pk'))
            update_event(tour, tour_data, self.context)
        deadline_data = validated_data.get('deadline')
        if deadline_data is not None:
            deadline = Event.objects.get(pk=deadline_data.get('pk'))
            update_event(deadline, deadline_data, self.context)
        preliminary_data = validated_data.get('preliminary')
        if preliminary_data is not None:
            if preliminary_data.get('pk') is not None:
                preliminary = Event.objects.get(pk=preliminary_data.get('pk'))
                update_event(preliminary, preliminary_data, self.context)
            elif instance.preliminary_id is None or instance.preliminary.deprecated:
                if instance.preliminary_id is None:
                    # First time a preliminary is added after tour creation.
                    preliminary_event = create_event(
                        preliminary_data,
                        dict(category=None, season=instance.tour.season, type=dict(preliminary=True)),
                    )
                    instance.preliminary = preliminary_event
                else:
                    # Re-adding after a removal — reuse the same (deprecated) event
                    # row instead of creating a new one every time it's toggled.
                    preliminary_event = instance.preliminary
                    update_event(preliminary_event, preliminary_data, self.context)
                update_event(
                    preliminary_event,
                    dict(
                        title="VB " + str(instance.tour.reference),
                        name="Vorbesprechung " + str(instance.tour.reference),
                    ),
                    self.context,
                )
        instance.info = validated_data.get('info', instance.info)
        instance.ladies_only = validated_data.get('ladies_only', instance.ladies_only)
        instance.youth_on_tour = validated_data.get('youth_on_tour', instance.youth_on_tour)
        instance.relaxed = validated_data.get('relaxed', instance.relaxed)
        instance.mountain_bus = validated_data.get('mountain_bus', instance.mountain_bus)
        instance.kv_link = validated_data.get('kv_link', instance.kv_link)
        categories = validated_data.get('categories')
        if categories is not None:
            instance.categories.set(categories)
        if youth_by_category(instance.tour.reference.category, instance.categories.all()):
            instance.youth_on_tour = True
        qualifications = validated_data.get('qualifications')
        if qualifications is not None:
            instance.qualifications.set(qualifications)
        instance.preconditions = validated_data.get('preconditions', instance.preconditions)
        equipments = validated_data.get('equipments')
        if equipments is not None:
            instance.equipments.set(equipments)
        instance.misc_equipment = validated_data.get('misc_equipment', instance.misc_equipment)
        instance.equipment_service = validated_data.get('equipment_service', instance.equipment_service)
        instance.skill = validated_data.get('skill', instance.skill)
        instance.fitness = validated_data.get('fitness', instance.fitness)
        instance.admission = validated_data.get('admission', instance.admission)
        instance.advances = validated_data.get('advances', instance.advances)
        instance.advances_info = validated_data.get('advances_info', instance.advances_info)
        instance.extra_charges = validated_data.get('extra_charges', instance.extra_charges)
        instance.extra_charges_info = validated_data.get('extra_charges_info', instance.extra_charges_info)
        instance.min_quantity = validated_data.get('min_quantity', instance.min_quantity)
        instance.max_quantity = validated_data.get('max_quantity', instance.max_quantity)
        instance.cur_quantity = validated_data.get('cur_quantity', instance.cur_quantity)
        instance.deprecated = validated_data.get('deprecated', instance.deprecated)
        if (instance.state == State.objects.get(name='In Arbeit') and
            validated_data.get('state', instance.state) == State.objects.get(name='Fertig')):
            self.send_tour_notification(reference=instance.tour.reference.__str__())
        instance.state = validated_data.get('state', instance.state)
        instance.message = validated_data.get('message', instance.message)
        instance.comment = validated_data.get('comment', instance.comment)
        # D1: a start date moved into another year takes the tour along. Fresh
        # rows -- update_event changed the events through other instances.
        move_to_year_season(
            Event.objects.get(pk=instance.tour_id),
            [Event.objects.filter(pk=pk).first() for pk in (instance.deadline_id, instance.preliminary_id)],
            instance.state,
        )
        instance.save()

        return instance

    @staticmethod
    def send_tour_notification(reference=None):
        send_mail(
            subject='Tour ' + reference,
            message='Die Tour ' + reference + ' wurde auf Fertig gestellt und kann geprüft werden.',
            from_email='django@dav-kempten.de',
            recipient_list=['johannes.buettner@dav-kempten.de', 'matthias.keller@dav-kempten.de', 'kurse@dav-kempten.de']
        )

    @staticmethod
    def guide_format(guide=None):
        if guide:
            return guide.__str__()
        else:
            return 'N.a.'

    def preliminary_format(self, instance=None):
        preliminary = instance.active_preliminary
        if preliminary:
            return preliminary.short_date(with_year=True) + ' ' + self.time_format(event=preliminary)
        else:
            return instance.info

    def approximation_time_format(self, event=None):
        if event.start_time:
            return self.time_format(event=event)
        elif event.approximate:
            return event.approximate.name
        else:
            return 'N.a.'

    @staticmethod
    def time_format(event=None):
        if event.end_time:
            return str(event.start_time) + ' - ' + str(event.end_time)
        else:
            return str(event.start_time)
