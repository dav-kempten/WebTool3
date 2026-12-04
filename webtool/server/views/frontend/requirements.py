# -*- coding: utf-8 -*-
from rest_framework import permissions, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from server import features
from server.models import Requirement
from server.serializers.frontend.requirements import RequirementOverviewSerializer


class RequirementViewSet(viewsets.ViewSet):
    """Bedarf und Ist-Stand des laufenden Programmjahrs für das Dashboard.

    Nur lesend -- gepflegt werden die Bedarfe im Django-Admin.

    `?scope=youth` liefert statt Kursen und Touren den Bedarf "Jugend on Tour"
    für den Abschnitt Jugend. Beides hängt am Schalter "Jugend": ist er aus,
    fehlt die Jugend auch im Dashboard.
    """

    permission_classes = (permissions.IsAuthenticated, )

    def list(self, request, *args, **kwargs):
        scope = request.query_params.get('scope', 'all')
        if scope not in ('all', 'youth'):
            raise ValidationError({'scope': 'Unbekannter Bereich.'})
        season = Requirement.planning_season()
        youth = features.is_enabled(features.YOUTH)
        if season is None or (scope == 'youth' and not youth):
            # Ohne Saison -- oder ohne Schalter "Jugend" -- gibt es nichts zu zeigen.
            data = Requirement.empty_overview(Requirement.program_year())
        else:
            if scope == 'all' and not youth:
                scope = 'classic'
            data = Requirement.overview(season, scope)
        serializer = RequirementOverviewSerializer(data)
        response = Response(serializer.data)
        # Eine Liveansicht: jede Antwort zählt neu, nichts aus dem Cache.
        response['Cache-Control'] = 'no-store'
        return response
