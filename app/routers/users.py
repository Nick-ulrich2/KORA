"""Routes d'administration des comptes utilisateurs (réservées au `group_admin`).

CONTEXTE DANS LE PROJET :
- Qui appelle ces routes ? L'écran « Utilisateurs » de la Mini-UI Web Kora V3
  (affiché uniquement lorsque le compte connecté possède le rôle `group_admin`).
- Sécurité :
  1. Toutes les routes vérifient le jeton de session ET imposent `role == 'group_admin'` (403 sinon).
  2. Le champ `password_hash` n'est JAMAIS renvoyé dans les réponses JSON.
  3. L'administrateur connecté ne peut ni désactiver ni supprimer son propre compte.
- Tables SQL lues / écrites : `users`, `tenants`.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Cookie, Header, status
from pydantic import BaseModel, Field, field_validator

from app.core.security import hash_password
from app.db.database import get_connection
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime, resolve_auth_header
from app.schemas.auth import UserOut
from app.services.auth_service import AuthError, get_current_user_from_header


class AdminUserCreate(BaseModel):
    """Données attendues pour créer un nouveau compte utilisateur depuis l'interface admin."""

    email: str = Field(..., min_length=5, max_length=160)
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["brand_manager", "crm_operator", "group_admin"] = "brand_manager"
    tenant_slug: str | None = None

    @field_validator("email")
    @classmethod
    def _validate_email(cls, raw_email: str) -> str:
        cleaned_email = raw_email.strip().lower()
        if "@" not in cleaned_email:
            raise ValueError("Adresse e-mail invalide.")
        local_part, domain_part = cleaned_email.split("@", 1)
        if not local_part or "." not in domain_part:
            raise ValueError("Adresse e-mail invalide.")
        return cleaned_email

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, raw_name: str) -> str:
        cleaned_name = raw_name.strip()
        if len(cleaned_name) < 2:
            raise ValueError("Le nom complet doit contenir au moins 2 caractères.")
        return cleaned_name

    @field_validator("tenant_slug")
    @classmethod
    def _normalize_tenant_slug(cls, raw_slug: str | None) -> str | None:
        if raw_slug is None:
            return None
        cleaned_slug = raw_slug.strip().lower()
        return cleaned_slug or None


class AdminUserStatusUpdate(BaseModel):
    """Permet d'activer ou de désactiver un compte utilisateur sans le supprimer."""

    is_active: bool


class AdminUserPasswordReset(BaseModel):
    """Permet à l'administrateur de réinitialiser le mot de passe d'un utilisateur."""

    new_password: str = Field(..., min_length=8, max_length=128)


def _require_group_admin(
    app_runtime: AppRuntime,
    authorization: str | None,
    cookie_token: str | None,
) -> UserOut:
    """Valide la session active et bloque tout utilisateur non `group_admin` (403)."""
    effective_auth_header = resolve_auth_header(authorization, cookie_token)
    connected_user, _token_data = get_current_user_from_header(
        app_runtime.active_db_url,
        effective_auth_header,
        app_runtime.settings,
    )
    if connected_user.role != "group_admin":
        raise AuthError("Accès réservé à l'administrateur.", status_code=403)
    return connected_user


def _row_to_admin_user_dict(user_row: Any) -> dict[str, Any]:
    """Convertit une ligne SQL jointe (`users` + `tenants`) en dictionnaire JSON sûr."""
    return {
        "id": user_row["id"],
        "email": user_row["email"],
        "full_name": user_row["full_name"],
        "role": user_row["role"],
        "is_active": bool(user_row["is_active"]),
        "tenant_id": user_row["tenant_id"],
        "tenant_slug": user_row["tenant_slug"],
        "tenant_name": user_row["tenant_name"],
        "created_at_utc": user_row["created_at_utc"],
    }


def build_users_router(app_runtime: AppRuntime) -> APIRouter:
    """Construit les routes CRUD d'administration des comptes utilisateurs."""
    router = APIRouter(prefix="/api/v1/admin", tags=["Admin Users"])

    @router.get("/users")
    def list_admin_users(
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Liste tous les comptes utilisateurs (sans hash) et les plateformes actives."""
        _require_group_admin(app_runtime, authorization, cookie_token)

        with get_connection(app_runtime.active_db_url) as conn:
            user_rows = conn.execute(
                """
                SELECT
                    u.id,
                    u.email,
                    u.full_name,
                    u.role,
                    u.is_active,
                    u.tenant_id,
                    t.slug AS tenant_slug,
                    t.name AS tenant_name,
                    u.created_at_utc
                FROM users u
                LEFT JOIN tenants t ON t.id = u.tenant_id
                ORDER BY
                    CASE WHEN u.role = 'group_admin' THEN 0 ELSE 1 END,
                    u.created_at_utc DESC
                """
            ).fetchall()

            tenant_rows = conn.execute(
                """
                SELECT id, slug, name
                FROM tenants
                WHERE is_active = 1
                ORDER BY name ASC
                """
            ).fetchall()

        return {
            "users": [_row_to_admin_user_dict(row) for row in user_rows],
            "tenants": [
                {"id": row["id"], "slug": row["slug"], "name": row["name"]}
                for row in tenant_rows
            ],
        }

    @router.post("/users", status_code=status.HTTP_201_CREATED)
    def create_admin_user(
        payload: AdminUserCreate,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Crée un compte utilisateur avec mot de passe haché PBKDF2-SHA256."""
        _require_group_admin(app_runtime, authorization, cookie_token)

        with get_connection(app_runtime.active_db_url) as conn:
            existing_user = conn.execute(
                "SELECT id FROM users WHERE lower(email) = ?",
                (payload.email,),
            ).fetchone()
            if existing_user is not None:
                raise AuthError(
                    f"Un compte existe déjà avec l'e-mail {payload.email}.",
                    status_code=409,
                )

            tenant_id: str | None = None
            tenant_slug: str | None = None
            tenant_name: str | None = None

            if payload.role != "group_admin":
                if not payload.tenant_slug:
                    raise AuthError(
                        "Veuillez sélectionner une plateforme pour ce rôle.",
                        status_code=400,
                    )
                tenant_row = conn.execute(
                    "SELECT id, slug, name FROM tenants WHERE slug = ? AND is_active = 1",
                    (payload.tenant_slug,),
                ).fetchone()
                if tenant_row is None:
                    raise AuthError(
                        f"Plateforme introuvable : {payload.tenant_slug}",
                        status_code=404,
                    )
                tenant_id = tenant_row["id"]
                tenant_slug = tenant_row["slug"]
                tenant_name = tenant_row["name"]

            new_user_id = f"usr_{uuid.uuid4().hex[:12]}"
            password_hash = hash_password(payload.password)

            conn.execute(
                """
                INSERT INTO users (id, tenant_id, email, full_name, password_hash, role, is_active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    new_user_id,
                    tenant_id,
                    payload.email,
                    payload.full_name,
                    password_hash,
                    payload.role,
                ),
            )
            conn.commit()

            created_row = conn.execute(
                """
                SELECT
                    u.id,
                    u.email,
                    u.full_name,
                    u.role,
                    u.is_active,
                    u.tenant_id,
                    t.slug AS tenant_slug,
                    t.name AS tenant_name,
                    u.created_at_utc
                FROM users u
                LEFT JOIN tenants t ON t.id = u.tenant_id
                WHERE u.id = ?
                """,
                (new_user_id,),
            ).fetchone()

        return _row_to_admin_user_dict(created_row)

    @router.patch("/users/{user_id}/status")
    def update_admin_user_status(
        user_id: str,
        payload: AdminUserStatusUpdate,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Active ou désactive un compte existant (interdit de se désactiver soi-même)."""
        connected_user = _require_group_admin(app_runtime, authorization, cookie_token)

        if user_id == connected_user.id and not payload.is_active:
            raise AuthError(
                "Vous ne pouvez pas désactiver votre propre compte administrateur.",
                status_code=400,
            )

        with get_connection(app_runtime.active_db_url) as conn:
            target_row = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if target_row is None:
                raise AuthError("Utilisateur introuvable.", status_code=404)

            conn.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (1 if payload.is_active else 0, user_id),
            )
            conn.commit()

        return {"id": user_id, "is_active": payload.is_active}

    @router.patch("/users/{user_id}/password")
    def reset_admin_user_password(
        user_id: str,
        payload: AdminUserPasswordReset,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, str]:
        """Réinitialise le mot de passe d'un compte existant (PBKDF2-SHA256)."""
        _require_group_admin(app_runtime, authorization, cookie_token)

        with get_connection(app_runtime.active_db_url) as conn:
            target_row = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if target_row is None:
                raise AuthError("Utilisateur introuvable.", status_code=404)

            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (hash_password(payload.new_password), user_id),
            )
            conn.commit()

        return {"status": "password_reset", "id": user_id}

    @router.delete("/users/{user_id}")
    def delete_admin_user(
        user_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, str]:
        """Supprime un compte utilisateur (interdit de supprimer son propre compte)."""
        connected_user = _require_group_admin(app_runtime, authorization, cookie_token)

        if user_id == connected_user.id:
            raise AuthError(
                "Vous ne pouvez pas supprimer votre propre compte administrateur.",
                status_code=400,
            )

        with get_connection(app_runtime.active_db_url) as conn:
            target_row = conn.execute(
                "SELECT id FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if target_row is None:
                raise AuthError("Utilisateur introuvable.", status_code=404)

            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            conn.commit()

        return {"status": "deleted", "id": user_id}

    return router
