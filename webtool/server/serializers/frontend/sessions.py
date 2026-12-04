# -*- coding: utf-8 -*-
from rest_framework import serializers
from rest_framework.reverse import reverse

from server.models import (
    Guide, Session, Collective, Category, Equipment, State, Event, get_default_state
)
from server.serializers.frontend.core import EventSerializer, InternalFieldsMixin, create_event, update_event, move_to_year_season


class SessionListSerializer(serializers.ModelSerializer):

    id = serializers.PrimaryKeyRelatedField(source='pk', read_only=True)
    reference = serializers.CharField(source='session.reference.__str__', read_only=True)
    title = serializers.SerializerMethodField()
    startDate = serializers.DateField(source='session.start_date', read_only=True)
    guideId = serializers.PrimaryKeyRelatedField(source='guide_id', read_only=True)
    speaker = serializers.CharField(default=None, read_only=True)
    collectiveId = serializers.PrimaryKeyRelatedField(source='collective_id', read_only=True)
    ladiesOnly = serializers.BooleanField(source='ladies_only', read_only=True)
    youth = serializers.BooleanField(read_only=True)
    stateId = serializers.PrimaryKeyRelatedField(source='state_id', read_only=True)
    url = serializers.SerializerMethodField()

    class Meta:
        model = Session
        fields = (
            'id',
            'reference',
            'title',
            'startDate',
            'guideId',
            'speaker',
            'collectiveId',
            'ladiesOnly',
            'youth',
            'stateId',
            'url'
        )

    def get_url(self, obj):
        request = self.context['request']
        return reverse('sessions-detail', args=[obj.pk], request=request)

    def get_title(self, obj):
        return obj.session.title

class SessionSerializer(InternalFieldsMixin, serializers.ModelSerializer):

    id = serializers.PrimaryKeyRelatedField(source='pk', queryset=Session.objects.all(), default=None, allow_null=True)
    reference = serializers.CharField(source='session.reference.__str__', read_only=True)

    guideId = serializers.PrimaryKeyRelatedField(
        source='guide', default=None, allow_null=True, queryset=Guide.objects.all()
    )
    teamIds = serializers.PrimaryKeyRelatedField(
        source='team', many=True, default=[], queryset=Guide.objects.all()
    )

    speaker = serializers.CharField(default=None, allow_blank=True, allow_null=True)

    collectiveId = serializers.PrimaryKeyRelatedField(source='collective', queryset=Collective.objects.all())
    session = EventSerializer(default={})
    ladiesOnly = serializers.BooleanField(source='ladies_only', default=False)
    # Bei Terminen einer Jugendgruppe setzt Session.save die Markierung ohnehin.
    # Ohne Default: fehlt das Feld (älteres Frontend), bleibt der Wert stehen.
    youth = serializers.BooleanField(required=False)
    groupOnTour = serializers.BooleanField(source='group_on_tour', required=False)
    openFrom = serializers.DateField(source='open_from', required=False, allow_null=True)
    categoryIds = serializers.PrimaryKeyRelatedField(
        source='categories', many=True, default=[], queryset=Category.objects.all()
    )
    miscCategory = serializers.CharField(source='misc_category', default=None, allow_null=True, allow_blank=True)

    equipmentIds = serializers.PrimaryKeyRelatedField(
        source='equipments', many=True, default=[], queryset=Equipment.objects.all()
    )
    miscEquipment = serializers.CharField(source='misc_equipment', max_length=75, default='', allow_blank=True,
                                          allow_null=True)

    message = serializers.CharField(default='', required=False, allow_null=True, allow_blank=True)
    comment = serializers.CharField(default='', required=False, allow_null=True, allow_blank=True)

    deprecated = serializers.BooleanField(default=False, required=False)
    stateId = serializers.PrimaryKeyRelatedField(source='state', required=False, queryset=State.objects.all())

    class Meta:
        model = Session
        fields = (
            'id', 'reference',
            'guideId', 'teamIds',
            'speaker',
            'collectiveId',
            'session',
            'ladiesOnly',
            'youth', 'groupOnTour', 'openFrom',
            'categoryIds', 'miscCategory',
            'equipmentIds', 'miscEquipment',
            'message', 'comment',
            'deprecated',
            'stateId',
        )

    def validate(self, data):
        if self.instance is not None:
            # This is the Update case

            session = self.instance

            instance_data = data.get('pk')
            if instance_data is None:
                raise serializers.ValidationError("instance Id is missing")
            elif instance_data.pk != session.pk:
                raise serializers.ValidationError("Wrong instance Id")

            session_data = data.get('session')
            if session_data is not None:
                session_instance = session_data.get('pk')
                if session_instance is None:
                    raise serializers.ValidationError("session Id is missing")
                elif session_instance.pk != session.session_id:
                    raise serializers.ValidationError("Wrong meeting Id")

        return data

    def create(self, validated_data):
        instance = validated_data.pop('pk')
        if instance:
            # Kein Upsert: ein POST mit der Id eines bestehenden Termins lief
            # sonst an der Objektprüfung der View (Eigentümer, Status) vorbei.
            raise serializers.ValidationError({'id': 'Bestehende Termine werden per PUT geändert.'})
        else:
            speaker_data = validated_data.pop('speaker')
            session_data = validated_data.pop('session')
            equipments = validated_data.pop('equipments')
            state = validated_data.pop('state', get_default_state())
            collective = validated_data.get('collective')
            misc_category = validated_data.pop('misc_category')
            categories = validated_data.pop('categories')
            team = validated_data.pop('team')
            category = collective.category
            event = create_event(session_data, dict(category=category, type=dict(collective=True)))

            if not speaker_data:
                # speaker = collective.managers
                speaker = ""
            else:
                speaker = speaker_data

            if not misc_category:
                misc_category = ""

            session = Session.objects.create(session=event, state=state, speaker=speaker, misc_category=misc_category,
                                             **validated_data)
            session.team.set(team)
            session.categories.set(categories)
            session.equipments.set(equipments)
            return session

    def update(self, instance, validated_data):
        instance.guide = validated_data.get('guide', instance.guide)
        team = validated_data.get('team')
        if team is not None:
            instance.team.set(team)
        instance.speaker = validated_data.get('speaker', instance.speaker)
        session_data = validated_data.get('session')
        if session_data is not None:
            session = Event.objects.get(pk=session_data.get('pk'))
            update_event(session, session_data, self.context)
        instance.ladies_only = validated_data.get('ladies_only', instance.ladies_only)
        instance.youth = validated_data.get('youth', instance.youth)
        instance.group_on_tour = validated_data.get('group_on_tour', instance.group_on_tour)
        instance.open_from = validated_data.get('open_from', instance.open_from)
        categories = validated_data.get('categories')
        if categories is not None:
            instance.categories.set(categories)
        instance.misc_category = validated_data.get('misc_category', instance.misc_category)
        equipments = validated_data.get('equipments')
        if equipments is not None:
            instance.equipments.set(equipments)
        instance.misc_equipment = validated_data.get('misc_equipment', instance.misc_equipment)
        instance.message = validated_data.get('message', instance.message)
        instance.comment = validated_data.get('comment', instance.comment)
        instance.deprecated = validated_data.get('deprecated', instance.deprecated)
        instance.state = validated_data.get('state', instance.state)
        # D1: a start date moved into another year takes the session along.
        move_to_year_season(Event.objects.get(pk=instance.session_id), [], instance.state)
        instance.save()
        return instance