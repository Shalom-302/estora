from fastapi import Depends, Request

from backend.common.enums import Role
from backend.common.exception.errors import AuthorizationError, TokenError
from backend.common.security.jwt import DependsJwtAuth

# Rôles autorisés à publier des biens et à suivre des dossiers.
COLLABORATOR_ROLES = (Role.COLLABORATEUR.value, Role.AGENT_TERRAIN.value, Role.ADMIN.value)


def role_names(user) -> set[str]:
    """Noms des rôles actifs d'un utilisateur (objet du JWT ou modèle)."""
    names = set()
    for role in getattr(user, 'roles', None) or []:
        if getattr(role, 'status', 1):
            names.add(getattr(role, 'name', role))
    return names


def is_admin(user) -> bool:
    return Role.ADMIN.value in role_names(user)


def is_collaborator(user) -> bool:
    return bool(role_names(user) & set(COLLABORATOR_ROLES))


async def admin_verify(request: Request, _token: str = DependsJwtAuth) -> None:
    """Back-office : un utilisateur connecté qui porte le rôle ``admin``."""
    if not request.auth.scopes:
        raise TokenError
    if not is_admin(request.user):
        raise AuthorizationError(msg='Accès réservé à l’administration EstoraCI.')


async def collaborator_verify(request: Request, _token: str = DependsJwtAuth) -> None:
    """Espace pro : collaborateur, agent terrain ou administrateur."""
    if not request.auth.scopes:
        raise TokenError
    if not is_collaborator(request.user):
        raise AuthorizationError(msg='Accès réservé aux collaborateurs EstoraCI.')


DependsAdmin = Depends(admin_verify)
DependsCollaborator = Depends(collaborator_verify)
