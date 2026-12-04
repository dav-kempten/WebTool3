# -*- coding: utf-8 -*-
from django.http import Http404
from django.template.defaultfilters import date
from rest_framework import viewsets, permissions, status, mixins
from rest_framework.decorators import action
from rest_framework.response import Response

from server.models import Session, Collective, Season
from server import claims, printouts, submissions
from server.views.frontend import locks
from server.serializers.client.activity import ActivitySerializer
from server.serializers.frontend.sessions import SessionListSerializer, SessionSerializer

# Die Gruppe der Events, im Frontend ein eigener Abschnitt (/events).
EVENTS_COLLECTIVE_CODE = 'EVT'


class IsOwnerOrReadOnly(permissions.BasePermission):
    """
    Object-level permission to only allow manager of a collective and member of staff to edit it.
    Managers may only edit while the session is "In Arbeit", see locks.py.
    """
    message = locks.LOCKED_MESSAGE

    @staticmethod
    def manages(user, collective_id):
        try:
            collective_id = int(collective_id)
        except (TypeError, ValueError):
            return False
        # Events (Gruppe EVT) legt nur die Geschäftsstelle an und bearbeitet sie,
        # auch wenn jemand als Gruppenleiter eingetragen wäre.
        return Collective.objects.filter(pk=collective_id, managers__user=user) \
            .exclude(category__code=EVENTS_COLLECTIVE_CODE).exists()

    def has_permission(self, request, view):
        locks.refuse_upsert(request)
        if request.user.is_authenticated and not request.user.is_staff and request.method == 'POST':
            if self.manages(request.user, request.data.get('collectiveId')) \
                    and locks.guide_may_create_with_state(request):
                return True
        authenticated_request = request.method == 'PUT' and request.user.is_authenticated
        return request.method in permissions.SAFE_METHODS or authenticated_request or request.user.is_staff

    def has_object_permission(self, request, view, obj):
        # Read permissions are allowed to any request,
        # so we'll always allow GET, HEAD or OPTIONS requests
        # or requests from staff.
        if request.method in permissions.SAFE_METHODS or request.user and request.user.is_staff:
            return True
        # User is only allowed to perform actions on own objects expect DELETE-Requests.
        if request.method == 'PUT':
            # Only managers of the session's own collective -- the collectiveId of
            # the request alone would let any manager edit every session. A
            # session may only move to another collective the user manages too.
            if not self.manages(request.user, obj.collective_id):
                return False
            if 'collectiveId' in request.data and not self.manages(request.user, request.data['collectiveId']):
                return False
            # Only while the session is "In Arbeit"; it may stay there or be handed in ("Fertig").
            return locks.in_progress(obj.state) and locks.guide_may_set_state(request)
        return False


class SessionViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):

    permission_classes = (IsOwnerOrReadOnly, )

    # Placeholder for the router; the real queryset is built per request.
    queryset = Session.objects.none()

    def get_queryset(self):
        # Last, this and next season (Season.visible).
        return (
            Session.objects
            .filter(deprecated=False, session__season__in=Season.visible('frontend'))
            .exclude(state__done=True)
            .exclude(state__canceled=True)
        )

    def get_serializer_class(self):
        if self.action == 'list':
            return SessionListSerializer
        return SessionSerializer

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
        """Fertig → In Arbeit, damit die Gruppenleitung den Termin wieder bearbeiten kann (locks.reopen)."""
        instance = self.get_object()
        locks.reopen(request, instance, IsOwnerOrReadOnly.manages(request.user, instance.collective_id))
        return Response(SessionSerializer(instance, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def preview(self, request, pk=None):
        """
        What the homepage receives for this group date (the client API's detail
        view), also while it is unpublished and thus missing from the client API.
        """
        instance = self.get_object()
        response = Response(ActivitySerializer(instance.session, context=dict(request=request)).data)
        response['Cache-Control'] = 'no-store'
        return response

    def claimed_session(self):
        """
        Der Gruppentermin für die Abrechnung. Anders als Liste und Detail auch
        durchgeführte Termine -- gerade die werden abgerechnet. Events (EVT)
        werden nicht abgerechnet. Wer abrechnen darf, prüfen claims.respond
        und submissions.request_code.
        """
        try:
            return claims.claimable_sessions(Session.objects).filter(
                deprecated=False, session__season__in=Season.visible('frontend'),
            ).select_related('session', 'state', 'guide').get(pk=int(self.kwargs['pk']))
        except (Session.DoesNotExist, ValueError):
            raise Http404

    @action(detail=True, methods=['get', 'post'], permission_classes=[permissions.IsAuthenticated],
            renderer_classes=printouts.RENDERERS)
    def claim(self, request, pk=None):
        """Abrechnung: GET Vorbelegung, POST Vorschau (JSON) oder PDF, see server/claims.py."""
        return claims.respond(request, self.claimed_session(), 'session')

    @action(detail=True, methods=['post'], url_path='claim/submit', permission_classes=[permissions.IsAuthenticated])
    def claim_submit(self, request, pk=None):
        """Abrechnung einreichen: schickt den Bestätigungscode, see server/submissions.py."""
        return submissions.request_code(request, self.claimed_session(), 'session')

    def destroy(self, request, pk=None, *args, **kwargs):

        try:
            pk = int(pk)
        except ValueError:
            raise Http404

        instance = self.get_object()

        session = instance.session
        if session:
            reference = session.reference
            if reference:
                reference.deprecated = True
                reference.save()

            session.deprecated = True
            session.save()

        instance.deprecated = True
        instance.save()

        return Response(status=status.HTTP_204_NO_CONTENT)