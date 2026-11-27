# -*- coding: utf-8 -*-

from django.contrib.auth.backends import ModelBackend

from server.models import Profile, Tour, Instruction, Session, Talk


class Backend(ModelBackend):

    def authenticate(self, request, username=None, password=None, **kwargs):
        """
        Trainer melden sich nur mit ihrer Mitgliedsnummer an, ohne Passwort.
        Das gilt ausdrücklich nicht für Personal und Administration: die
        Nummer steht auf dem DAV-Ausweis und ist kein Geheimnis, wer sie
        kennt, wäre sonst Geschäftsstelle. Die melden sich mit Benutzername
        und Passwort an (ModelBackend).
        """
        member_id = (kwargs.get('member_id') or '').strip()
        if not member_id:
            return None
        try:
            profile = Profile.objects.select_related('user').get(member_id=member_id)
        except (Profile.DoesNotExist, Profile.MultipleObjectsReturned):
            return None

        user = profile.user
        if not user.is_active or user.is_staff or user.is_superuser:
            return None
        return user

    def get_all_permissions(self, user_obj, obj=None):

        if not user_obj.is_active or user_obj.is_anonymous:
            return set()

        if not hasattr(user_obj, '_perm_cache'):
            user_obj._perm_cache = self.get_user_permissions(user_obj)
            user_obj._perm_cache.update(self.get_group_permissions(user_obj))

        if obj:
            if isinstance(obj, Tour):
                # Das Team zählt wie die Leitung (views/frontend/tours.py, instructions.py).
                user_is_owner = (obj.guide.user_id == user_obj.id
                                 or obj.team.filter(user_id=user_obj.id).exists())
                if not user_is_owner:
                    return user_obj._perm_cache - {'server.change_tour'}
            elif isinstance(obj, Instruction):
                # Das Team zählt wie die Leitung (views/frontend/tours.py, instructions.py).
                user_is_owner = (obj.guide.user_id == user_obj.id
                                 or obj.team.filter(user_id=user_obj.id).exists())
                if not user_is_owner:
                    return user_obj._perm_cache - {'server.change_instruction'}
            elif isinstance(obj, Session):
                user_is_owner = (
                    obj.guide.user_id == user_obj.id or
                    obj.collective.managers.filter(user_id=user_obj.id).exists()
                )
                if not user_is_owner:
                    return user_obj._perm_cache - {'server.change_session'}
            else:
                return set()

        return user_obj._perm_cache

    def has_perm(self, user_obj, perm, obj=None):

        if user_obj.is_superuser:
            return True

        if user_obj.is_staff and (
            isinstance(obj, Tour) or
            isinstance(obj, Instruction) or
            isinstance(obj, Session) or
            isinstance(obj, Talk)
        ):
            return True

        return super(Backend, self).has_perm(user_obj, perm, obj)
