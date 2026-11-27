# -*- coding: utf-8 -*-
from rest_framework import permissions, serializers, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from server import features


class IsAdministrator(permissions.BasePermission):
    """Lesen darf jeder Angemeldete -- das Frontend blendet danach aus --, umlegen nur der Administrator."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return request.method in permissions.SAFE_METHODS or request.user.is_superuser


class SwitchSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class FeatureViewSet(viewsets.ViewSet):
    """Die Schalter der Funktionen im Beta-Test, siehe server/features.py."""

    permission_classes = (IsAdministrator, )
    lookup_value_regex = '[-a-z0-9_]+'

    def list(self, request):
        response = Response(features.overview())
        response['Cache-Control'] = 'no-store'
        return response

    def partial_update(self, request, pk=None):
        if pk not in features.KEYS:
            raise NotFound('Diese Funktion gibt es nicht.')
        serializer = SwitchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        features.switch(pk, serializer.validated_data['enabled'], request.user)
        return Response(next(f for f in features.overview() if f['key'] == pk))
