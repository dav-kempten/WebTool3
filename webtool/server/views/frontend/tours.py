
from django.http import Http404
from rest_framework import permissions, mixins, viewsets, status
from django.template.defaultfilters import date
from rest_framework.decorators import action
from rest_framework.response import Response

from server import claims, printouts, submissions
from server.views.frontend import locks
from server.models import Tour, Season
from server.serializers.client.activity import ActivitySerializer
from server.serializers.frontend.tours import TourListSerializer, TourSerializer


class IsOwnerOrReadOnly(permissions.BasePermission):
    """
    Object-level permission to only allow owners of an object and member of staff to edit it.
    Owners may only edit while the tour is "In Arbeit", see locks.py.
    """
    message = locks.LOCKED_MESSAGE

    @staticmethod
    def owns(user, obj):
        """Leitung oder Team: beide bearbeiten die Tour, solange sie "In Arbeit" ist."""
        return (obj.guide is not None and obj.guide.user == user) or obj.team.filter(user=user).exists()

    def has_permission(self, request, view):
        locks.refuse_upsert(request)
        if request.user.is_authenticated and not request.user.is_staff and request.method == 'POST':
            if request.data.get('guideId') == request.user.id and locks.guide_may_create_with_state(request):
                return True
        authenticated_request = request.method == 'PUT' and request.user.is_authenticated
        return request.method in permissions.SAFE_METHODS or authenticated_request or request.user.is_staff

    def has_object_permission(self, request, view, obj):
        # Read permissions are allowed to any request,
        # so we'll always allow GET, HEAD or OPTIONS requests
        # or requests from staff.
        if request.method in permissions.SAFE_METHODS or request.user and request.user.is_staff:
            return True
        # User is only allowed to perform actions on own objects,
        # expect DELETE-Requests.
        if self.owns(request.user, obj) and request.method == 'PUT':
            # Only while the tour is "In Arbeit"; it may stay there or be handed in ("Fertig").
            if locks.in_progress(obj.state) and 'stateId' in request.data and locks.guide_may_set_state(request):
                # Users are not allowed to change guideId
                if 'guideId' in request.data and obj.guide.pk == request.data['guideId']:
                    return True
        return False


class TourViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):

    permission_classes = (IsOwnerOrReadOnly, )

    # Placeholder for the router; the real queryset is built per request.
    queryset = Tour.objects.none()

    def get_queryset(self):
        # Last, this and next season. The former start-date filter was computed
        # once at import time and went stale at the turn of the year.
        return Tour.objects.filter(
            deprecated=False, tour__season__in=Season.visible('frontend'),
        ).prefetch_related('team')

    def get_serializer_class(self):
        if self.action == 'list':
            return TourListSerializer
        return TourSerializer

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

    @action(detail=True, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def preview(self, request, pk=None):
        """
        What the homepage receives for this tour (the client API's detail view),
        also while the tour is unpublished and thus missing from the client API.
        """
        instance = self.get_object()
        response = Response(ActivitySerializer(instance.tour, context=dict(request=request)).data)
        response['Cache-Control'] = 'no-store'
        return response

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def reopen(self, request, pk=None):
        """Fertig → In Arbeit, damit die Leitung die Tour wieder bearbeiten kann (locks.reopen)."""
        instance = self.get_object()
        locks.reopen(request, instance, IsOwnerOrReadOnly.owns(request.user, instance))
        return Response(TourSerializer(instance, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get'], permission_classes=[permissions.IsAuthenticated],
            renderer_classes=printouts.RENDERERS)
    def printout(self, request, pk=None):
        """The trainer printout of this tour as an A5 PDF, see server/printouts.py."""
        instance = self.get_object()
        return printouts.download(printouts.tour_pdf(instance), instance.tour)

    @action(detail=True, methods=['get', 'post'], permission_classes=[permissions.IsAuthenticated],
            renderer_classes=printouts.RENDERERS)
    def claim(self, request, pk=None):
        """Abrechnung: GET Vorbelegung, POST Vorschau (JSON) oder PDF, see server/claims.py."""
        return claims.respond(request, self.get_object(), 'tour')

    @action(detail=True, methods=['post'], url_path='claim/submit', permission_classes=[permissions.IsAuthenticated])
    def claim_submit(self, request, pk=None):
        """Abrechnung einreichen: schickt den Bestätigungscode, see server/submissions.py."""
        return submissions.request_code(request, self.get_object(), 'tour')

    def destroy(self, request, pk=None, *args, **kwargs):

        try:
            pk = int(pk)
        except ValueError:
            raise Http404

        instance = self.get_object()

        tour = instance.tour
        if tour:
            reference = tour.reference
            if reference:
                reference.deprecated = True
                reference.save()

            tour.deprecated = True
            tour.save()

        deadline = instance.deadline
        if deadline:
            reference = deadline.reference
            if reference:
                reference.deprecated = True
                reference.save()

            deadline.deprecated = True
            deadline.save()

        preliminary = instance.preliminary
        if preliminary:
            reference = preliminary.reference
            if reference:
                reference.deprecated = True
                reference.save()

            preliminary.deprecated = True
            preliminary.save()

        instance.deprecated = True
        instance.save()

        return Response(status=status.HTTP_204_NO_CONTENT)
