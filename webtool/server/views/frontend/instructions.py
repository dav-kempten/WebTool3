# -*- coding: utf-8 -*-
from django.http import Http404
from django.template.defaultfilters import date
from rest_framework import viewsets, permissions, status, mixins
from rest_framework.decorators import action
from rest_framework.response import Response

from server import claims, printouts, submissions
from server.views.frontend import locks
from server.models import Instruction, Season
from server.serializers.client.activity import ActivitySerializer
from server.serializers.frontend.instructions import InstructionListSerializer, InstructionSerializer


class IsOwnerOrReadOnly(permissions.BasePermission):
    climbing_instructions = [18, 26, 31, 33, 35, 97, 41, 43, 44, 45, 46, 47, 110, 92, 112, 109, 52, 32, 91, 57]
    """
    Object-level permission to only allow owners of an object to edit it.
    """
    message = locks.LOCKED_MESSAGE

    @staticmethod
    def owns(user, obj):
        # Trainer leiten nur Sommer- und Winterkurse selbst; das Team zählt wie die Leitung.
        lead = (obj.guide is not None and obj.guide.user == user) or obj.team.filter(user=user).exists()
        return (lead
                and bool(obj.topic.category.winter or obj.topic.category.summer))

    def has_permission(self, request, view):
        locks.refuse_upsert(request)
        # Allow POST-request from authenticated users
        if request.user.is_authenticated and not request.user.is_staff and request.method == 'POST':
            # but only if they don't want to create a climing instruction
            if request.data.get('guideId') == request.user.id and locks.guide_may_create_with_state(request):
                if 'topicId' in request.data and request.data['topicId'] not in self.climbing_instructions:
                    return True
        authenticated_request = request.method == 'PUT' and request.user.is_authenticated
        return request.method in permissions.SAFE_METHODS or authenticated_request or request.user.is_staff

    def has_object_permission(self, request, view, obj):
        # Read permissions are allowed to any request,
        # so we'll always allow GET, HEAD or OPTIONS requests
        # or requests from staff
        # if request.method in permissions.SAFE_METHODS or (request.user and request.user.is_staff):
        if request.method is not None and request.method in permissions.SAFE_METHODS or request.user and request.user.is_staff:
            return True
        # User is only allowed to perform actions on own objects,
        # expect DELETE-Requests.
        if self.owns(request.user, obj) and request.method == 'PUT':
            # Only while the course is "In Arbeit"; it may stay there or be handed in ("Fertig").
            if locks.in_progress(obj.state) and 'stateId' in request.data and locks.guide_may_set_state(request):
                # Users are not allowed to change guideId
                if 'guideId' in request.data and obj.guide.pk == request.data['guideId']:
                    return True
        return False


class InstructionViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):

    permission_classes = (IsOwnerOrReadOnly, )

    # Placeholder for the router; the real queryset is built per request.
    queryset = Instruction.objects.none()

    def get_queryset(self):
        # Last, this and next season. The former start-date filter was computed
        # once at import time and went stale at the turn of the year.
        return Instruction.objects.filter(
            deprecated=False, instruction__season__in=Season.visible('frontend'),
        ).prefetch_related('team')

    def get_serializer_class(self):
        if self.action == 'list':
            return InstructionListSerializer
        return InstructionSerializer

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        serializer = self.get_serializer(queryset, many=True, context=dict(request=request))

        response = Response(serializer.data)
        response['Cache-Control'] = "public, max-age=86400"
        if queryset.exists():
            latest = queryset.latest()
            # response['ETag'] = '"{}"'.format(latest.get_etag())
            # response['Last-Modified'] = "{} GMT".format(date(latest.updated, "D, d M Y H:i:s"))
        return response

    def retrieve(self, request, pk=None, *args, **kwargs):

        try:
            pk = int(pk)
        except ValueError:
            raise Http404

        queryset = self.get_queryset()
        instance = self.get_object()
        self.check_object_permissions(self.request, obj=instance)

        serializer = self.get_serializer(instance)
        response = Response(serializer.data)
        response['Cache-Control'] = "public, max-age=86400"
        if queryset.exists():
            response['ETag'] = '"{}"'.format(instance.get_etag())
            response['Last-Modified'] = "{} GMT".format(date(instance.updated, "D, d M Y H:i:s"))
        return response

    def update(self, request, pk=None, *args, **kwargs):

        try:
            pk = int(pk)
        except ValueError:
            raise Http404

        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        if getattr(instance, '_prefetched_objects_cache', None):
            # If 'prefetch_related' has been applied to a queryset, we need to
            # forcibly invalidate the prefetch cache on the instance.
            instance._prefetched_objects_cache = {}

        return Response(serializer.data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def reopen(self, request, pk=None):
        """Fertig → In Arbeit, damit die Leitung den Kurs wieder bearbeiten kann (locks.reopen)."""
        instance = self.get_object()
        locks.reopen(request, instance, IsOwnerOrReadOnly.owns(request.user, instance))
        return Response(InstructionSerializer(instance, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def preview(self, request, pk=None):
        """
        What the homepage receives for this course (the client API's detail view),
        also while the course is unpublished and thus missing from the client API.
        """
        instance = self.get_object()
        response = Response(ActivitySerializer(instance.instruction, context=dict(request=request)).data)
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=True, methods=['get'], permission_classes=[permissions.IsAuthenticated],
            renderer_classes=printouts.RENDERERS)
    def printout(self, request, pk=None):
        """The trainer printout of this course as an A5 PDF, see server/printouts.py."""
        instance = self.get_object()
        return printouts.download(printouts.instruction_pdf(instance), instance.instruction)

    @action(detail=True, methods=['get', 'post'], permission_classes=[permissions.IsAuthenticated],
            renderer_classes=printouts.RENDERERS)
    def claim(self, request, pk=None):
        """Abrechnung: GET Vorbelegung, POST Vorschau (JSON) oder PDF, see server/claims.py."""
        return claims.respond(request, self.get_object(), 'course')

    @action(detail=True, methods=['post'], url_path='claim/submit', permission_classes=[permissions.IsAuthenticated])
    def claim_submit(self, request, pk=None):
        """Abrechnung einreichen: schickt den Bestätigungscode, see server/submissions.py."""
        return submissions.request_code(request, self.get_object(), 'course')

    def destroy(self, request, pk=None, *args, **kwargs):

        try:
            pk = int(pk)
        except ValueError:
            raise Http404

        instance = self.get_object()

        instruction = instance.instruction
        if instruction:
            reference = instruction.reference
            if reference:
                reference.deprecated = True
                reference.save()

            instruction.deprecated = True
            instruction.save()

        meetings = instance.meeting_list.all()
        for meeting in meetings:
            reference = meeting.reference
            if reference:
                reference.deprecated = True
                reference.save()
            meeting.deprecated = True
            meeting.save()

        instance.deprecated = True
        instance.save()

        return Response(status=status.HTTP_204_NO_CONTENT)
