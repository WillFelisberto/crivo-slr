"""Authentication (bcrypt + PyJWT), bootstrap accounts (Local Owner + Antigravity), and Team RBAC."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Literal

import bcrypt
import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from crivo.config import (
    AGENT_DISPLAY_NAME,
    AGENT_EMAIL,
    AGENT_USER_ID,
    AGENT_USERNAME,
    LOCAL_OWNER_DEFAULT_ID,
    CrivoSettings,
)
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.mailer import (
    EmailService,
    render_password_reset_email,
    render_review_invitation_email,
    render_verification_email,
)
from crivo.models import (
    AuthTokenResponse,
    ChangePasswordRequest,
    InviteMemberResult,
    Permission,
    ReviewInvitationInfo,
    ReviewMemberInfo,
    ReviewRole,
    TokenClaims,
    UserProfileUpdateRequest,
    UserPublic,
    UserRegisterRequest,
)

LOCKED_AGENT_PASSWORD_HASH = "!system-agent-locked!"

ROLE_PERMISSIONS: dict[ReviewRole, frozenset[Permission]] = {
    ReviewRole.OWNER: frozenset(
        {
            Permission.VIEW_REVIEW,
            Permission.SCREEN_AND_EXTRACT,
            Permission.IMPORT_AND_CURATE,
            Permission.EDIT_PROTOCOL,
            Permission.TOGGLE_BLIND_AND_RESOLVE,
            Permission.MANAGE_MEMBERS,
            Permission.MANAGE_REVIEW_LIFECYCLE,
            Permission.DELETE_REVIEW,
            Permission.MANAGE_TEAM_AND_REVIEW,
        }
    ),
    ReviewRole.REVIEW_ADMIN: frozenset(
        {
            Permission.VIEW_REVIEW,
            Permission.SCREEN_AND_EXTRACT,
            Permission.IMPORT_AND_CURATE,
            Permission.EDIT_PROTOCOL,
            Permission.TOGGLE_BLIND_AND_RESOLVE,
            Permission.MANAGE_MEMBERS,
            Permission.MANAGE_REVIEW_LIFECYCLE,
        }
    ),
    ReviewRole.COLLABORATOR: frozenset(
        {
            Permission.VIEW_REVIEW,
            Permission.SCREEN_AND_EXTRACT,
            Permission.IMPORT_AND_CURATE,
            Permission.EDIT_PROTOCOL,
        }
    ),
    ReviewRole.REVIEWER: frozenset(
        {
            Permission.VIEW_REVIEW,
            Permission.SCREEN_AND_EXTRACT,
        }
    ),
    ReviewRole.VIEWER: frozenset(
        {
            Permission.VIEW_REVIEW,
        }
    ),
}

ADMIN_ROLES: frozenset[ReviewRole] = frozenset({ReviewRole.OWNER, ReviewRole.REVIEW_ADMIN})


class CrivoError(Exception):
    """Base domain exception with structured code for HTTP and MCP error mapping."""

    status_code: int = 400
    code: str = "crivo_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class ValidationError(CrivoError):
    status_code = 400
    code = "validation_error"


class AuthenticationError(CrivoError):
    status_code = 401
    code = "authentication_error"


class PermissionDeniedError(CrivoError):
    status_code = 403
    code = "permission_denied"


class NotFoundError(CrivoError):
    status_code = 404
    code = "not_found"


class RateLimitError(CrivoError):
    status_code = 429
    code = "rate_limited"


class RateLimiter:
    """Thread-safe sliding-window in-memory rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = [t for t in self._buckets.get(key, []) if t > cutoff]
            if len(hits) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - hits[0])))
                self._buckets[key] = hits
                return False, retry_after
            hits.append(now)
            self._buckets[key] = hits
            return True, 0


class ConflictError(CrivoError):
    status_code = 409
    code = "conflict"


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt with a random salt."""
    if not plain_password:
        raise ValidationError("Password cannot be empty.")
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Constant-time check of a plaintext password against a stored bcrypt hash."""
    if not plain_password or not password_hash or password_hash == LOCKED_AGENT_PASSWORD_HASH:
        return False
    if not password_hash.startswith("$2"):
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _row_to_user(row: sqlite3.Row) -> UserPublic:
    keys = row.keys()
    return UserPublic(
        id=row["id"],
        username=row["username"],
        email=row["email"],
        display_name=row["display_name"],
        is_system_agent=bool(row["is_system_agent"]),
        is_local_owner=bool(row["is_local_owner"]),
        email_verified=bool(row["email_verified"]) if "email_verified" in keys else False,
        created_at=row["created_at"],
    )


class AuthService:
    """Manages user registration, JWT tokens, system bootstrap principals, and review team RBAC."""

    def __init__(
        self,
        db: Database,
        settings: CrivoSettings,
        mailer: EmailService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.mailer = mailer or EmailService(settings)

    def bootstrap_defaults(self) -> tuple[UserPublic, UserPublic]:
        """Idempotently ensure the local Owner account and `agent:antigravity` reviewer exist."""
        with self.db.connect() as conn:
            owner_row = conn.execute(
                "SELECT * FROM users WHERE is_local_owner = 1 LIMIT 1"
            ).fetchone()
            if owner_row is None:
                owner_row = conn.execute(
                    "SELECT * FROM users WHERE username = ? OR email = ? LIMIT 1",
                    (self.settings.owner_username, self.settings.owner_email),
                ).fetchone()

            if owner_row is None:
                created_at = utc_now_iso()
                password_hash = hash_password(self.settings.owner_password)
                conn.execute(
                    """
                    INSERT INTO users (
                        id, username, email, display_name, password_hash,
                        is_system_agent, is_local_owner, email_verified, created_at
                    ) VALUES (?, ?, ?, ?, ?, 0, 1, 1, ?)
                    """,
                    (
                        LOCAL_OWNER_DEFAULT_ID,
                        self.settings.owner_username,
                        self.settings.owner_email.lower(),
                        self.settings.owner_display_name,
                        password_hash,
                        created_at,
                    ),
                )
                self.db.record_audit(
                    conn,
                    action="user.bootstrapped_local_owner",
                    target_type="user",
                    target_id=LOCAL_OWNER_DEFAULT_ID,
                    user_id=LOCAL_OWNER_DEFAULT_ID,
                    details={"username": self.settings.owner_username},
                )
                owner_row = conn.execute(
                    "SELECT * FROM users WHERE id = ?", (LOCAL_OWNER_DEFAULT_ID,)
                ).fetchone()

            agent_row = conn.execute(
                "SELECT * FROM users WHERE username = ? LIMIT 1",
                (AGENT_USERNAME,),
            ).fetchone()
            if agent_row is None:
                created_at = utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO users (
                        id, username, email, display_name, password_hash,
                        is_system_agent, is_local_owner, email_verified, created_at
                    ) VALUES (?, ?, ?, ?, ?, 1, 0, 1, ?)
                    """,
                    (
                        AGENT_USER_ID,
                        AGENT_USERNAME,
                        AGENT_EMAIL,
                        AGENT_DISPLAY_NAME,
                        LOCKED_AGENT_PASSWORD_HASH,
                        created_at,
                    ),
                )
                self.db.record_audit(
                    conn,
                    action="user.bootstrapped_system_agent",
                    target_type="user",
                    target_id=AGENT_USER_ID,
                    user_id=AGENT_USER_ID,
                    details={"username": AGENT_USERNAME},
                )
                agent_row = conn.execute(
                    "SELECT * FROM users WHERE id = ?", (AGENT_USER_ID,)
                ).fetchone()

            assert owner_row is not None
            assert agent_row is not None
            return _row_to_user(owner_row), _row_to_user(agent_row)

    def get_local_owner(self) -> UserPublic:
        """Return the auto-bootstrapped local Owner account (used by MCP App `ui://crivo/app.html`)."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE is_local_owner = 1 LIMIT 1"
            ).fetchone()
        if row is not None:
            return _row_to_user(row)
        owner, _ = self.bootstrap_defaults()
        return owner

    def get_system_agent(self) -> UserPublic:
        """Return the dedicated `agent:antigravity` reviewer identity."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? AND is_system_agent = 1 LIMIT 1",
                (AGENT_USERNAME,),
            ).fetchone()
        if row is not None:
            return _row_to_user(row)
        _, agent = self.bootstrap_defaults()
        return agent

    def register_user(
        self,
        req: UserRegisterRequest,
        *,
        invite_token: str | None = None,
        locale: Literal["pt-BR", "en"] = "pt-BR",
    ) -> UserPublic:
        """Create a new human user account, auto-accept matching review invitations, and send verification email."""
        user_id = new_id()
        created_at = utc_now_iso()
        password_hash = hash_password(req.password)

        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT username, email FROM users WHERE username = ? OR email = ? LIMIT 1",
                (req.username, req.email),
            ).fetchone()
            if existing is not None:
                if existing["username"].lower() == req.username.lower():
                    raise ConflictError(f"Username '{req.username}' is already registered.")
                raise ConflictError(f"Email '{req.email}' is already registered.")

            conn.execute(
                """
                INSERT INTO users (
                    id, username, email, display_name, password_hash,
                    is_system_agent, is_local_owner, email_verified, created_at
                ) VALUES (?, ?, ?, ?, ?, 0, 0, 0, ?)
                """,
                (
                    user_id,
                    req.username,
                    req.email,
                    req.display_name,
                    password_hash,
                    created_at,
                ),
            )
            self.db.record_audit(
                conn,
                action="user.registered",
                target_type="user",
                target_id=user_id,
                user_id=user_id,
                details={"username": req.username, "email": req.email},
            )

            # Auto-accept any pending review invitations matching this email (or explicit token)
            now_iso = utc_now_iso()
            if invite_token and invite_token.strip():
                pending_rows = conn.execute(
                    """
                    SELECT * FROM review_invitations
                    WHERE status = 'pending' AND expires_at >= ?
                      AND (lower(email) = ? OR token_hash = ?)
                    """,
                    (now_iso, req.email.lower(), _hash_token(invite_token.strip())),
                ).fetchall()
            else:
                pending_rows = conn.execute(
                    """
                    SELECT * FROM review_invitations
                    WHERE status = 'pending' AND expires_at >= ? AND lower(email) = ?
                    """,
                    (now_iso, req.email.lower()),
                ).fetchall()

            for inv in pending_rows:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO review_members (review_id, user_id, role, added_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (inv["review_id"], user_id, inv["role"], now_iso),
                )
                conn.execute(
                    """
                    UPDATE review_invitations
                    SET status = 'accepted', accepted_by = ?
                    WHERE id = ?
                    """,
                    (user_id, inv["id"]),
                )
                self.db.record_audit(
                    conn,
                    action="member.invitation_accepted",
                    target_type="review_invitation",
                    target_id=inv["id"],
                    user_id=user_id,
                    review_id=inv["review_id"],
                    details={"email": req.email, "role": inv["role"]},
                )

            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            assert row is not None
            user = _row_to_user(row)

        # Best-effort verification email dispatch (outbox fallback or configured SMTP)
        try:
            self.send_verification_email(user.id, locale=locale)
        except Exception:
            pass
        return user

    def _get_user_token_version(self, user_id: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT token_version FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return 1
        keys = row.keys()
        return int(row["token_version"] or 1) if "token_version" in keys else 1

    def create_access_token(
        self, user: UserPublic, *, expires_delta: timedelta | None = None
    ) -> tuple[str, int]:
        """Issue a signed HS256 JWT access token with current `token_version`."""
        if user.is_system_agent:
            raise PermissionDeniedError(
                "System agent accounts cannot obtain interactive HTTP JWT tokens."
            )
        delta = (
            expires_delta
            if expires_delta is not None
            else timedelta(minutes=self.settings.jwt_expire_minutes)
        )
        now = datetime.now(UTC)
        exp = now + delta
        iat_ts = int(now.timestamp())
        exp_ts = int(exp.timestamp())
        ver = self._get_user_token_version(user.id)
        payload = {
            "sub": user.id,
            "username": user.username,
            "ver": ver,
            "iat": iat_ts,
            "exp": exp_ts,
        }
        token = jwt.encode(
            payload,
            self.settings.jwt_secret,
            algorithm=self.settings.jwt_algorithm,
        )
        return token, max(0, exp_ts - iat_ts)

    def decode_access_token(self, token: str) -> TokenClaims:
        """Verify JWT signature, expiration, and active `token_version`."""
        if not token or not token.strip():
            raise AuthenticationError("Missing authentication token.")
        try:
            decoded = jwt.decode(
                token.strip(),
                self.settings.jwt_secret,
                algorithms=[self.settings.jwt_algorithm],
                options={"require": ["sub", "username", "iat", "exp"]},
            )
        except ExpiredSignatureError as exc:
            raise AuthenticationError("Authentication token has expired.", code="token_expired") from exc
        except InvalidTokenError as exc:
            raise AuthenticationError("Invalid authentication token.", code="token_invalid") from exc

        sub = str(decoded["sub"])
        token_ver = decoded.get("ver")
        if token_ver is not None:
            current_ver = self._get_user_token_version(sub)
            if int(token_ver) != current_ver:
                raise AuthenticationError(
                    "Authentication session has been invalidated.",
                    code="token_invalidated",
                )

        return TokenClaims(
            sub=sub,
            username=str(decoded["username"]),
            iat=int(decoded["iat"]),
            exp=int(decoded["exp"]),
        )

    def authenticate_user(self, identifier: str, password: str) -> AuthTokenResponse:
        """Verify username/email + password and return a JWT token bundle."""
        cleaned = identifier.strip()
        if not cleaned or not password:
            raise AuthenticationError("Invalid credentials.")

        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? OR email = ? LIMIT 1",
                (cleaned, cleaned.lower()),
            ).fetchone()
            if row is None:
                raise AuthenticationError("Invalid credentials.")
            if bool(row["is_system_agent"]):
                raise AuthenticationError("System agent accounts cannot log in via password.")
            if not verify_password(password, row["password_hash"]):
                raise AuthenticationError("Invalid credentials.")

            user = _row_to_user(row)
            self.db.record_audit(
                conn,
                action="user.logged_in",
                target_type="user",
                target_id=user.id,
                user_id=user.id,
                details={"username": user.username},
            )

        token, expires_in = self.create_access_token(user)
        return AuthTokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            user=user,
        )

    def get_current_user(self, token: str) -> UserPublic:
        """Resolve an active human user from a Bearer JWT token."""
        claims = self.decode_access_token(token)
        user = self.get_user_by_id(claims.sub)
        if user.is_system_agent:
            raise AuthenticationError("System agent tokens are not valid for HTTP sessions.")
        return user

    def get_user_by_id(self, user_id: str) -> UserPublic:
        """Fetch a user by ID or raise NotFoundError."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"User '{user_id}' not found.")
        return _row_to_user(row)

    def find_user_by_identifier(self, identifier: str) -> UserPublic:
        """Find a user by username or email (case-insensitive) or raise NotFoundError."""
        cleaned = identifier.strip()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? OR email = ? LIMIT 1",
                (cleaned, cleaned.lower()),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"User '{cleaned}' not found.")
        return _row_to_user(row)

    # -------------------------------------------------------------------------
    # Review Team Membership & RBAC
    # -------------------------------------------------------------------------

    @staticmethod
    def role_has_permission(role: ReviewRole, permission: Permission) -> bool:
        """Check whether a ReviewRole grants the requested Permission."""
        return permission in ROLE_PERMISSIONS[role]

    @staticmethod
    def _ensure_review_exists(conn: sqlite3.Connection, review_id: str) -> None:
        exists = conn.execute(
            "SELECT 1 FROM reviews WHERE id = ? LIMIT 1", (review_id,)
        ).fetchone()
        if exists is None:
            raise NotFoundError(f"Review '{review_id}' not found.")

    def get_member_role(self, review_id: str, user_id: str) -> ReviewRole | None:
        """Return a user's role in a review, or None if not a member."""
        with self.db.connect() as conn:
            self._ensure_review_exists(conn, review_id)
            row = conn.execute(
                "SELECT role FROM review_members WHERE review_id = ? AND user_id = ? LIMIT 1",
                (review_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return ReviewRole(row["role"])

    def require_permission(
        self, review_id: str, user_id: str, permission: Permission
    ) -> ReviewRole:
        """Verify membership and permission on a review, returning the caller's role or raising 403/404."""
        role = self.get_member_role(review_id, user_id)
        if role is None:
            raise PermissionDeniedError(
                f"User is not a member of review '{review_id}'."
            )
        if not self.role_has_permission(role, permission):
            raise PermissionDeniedError(
                f"Role '{role.value}' does not have permission '{permission.value}'."
            )
        return role

    def list_review_members(
        self, review_id: str, caller_user_id: str
    ) -> list[ReviewMemberInfo]:
        """List all members of a review ordered by role priority and join timestamp."""
        self.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    rm.review_id,
                    rm.role,
                    rm.added_at,
                    u.id,
                    u.username,
                    u.email,
                    u.display_name,
                    u.is_system_agent,
                    u.is_local_owner,
                    u.email_verified,
                    u.created_at
                FROM review_members rm
                JOIN users u ON u.id = rm.user_id
                WHERE rm.review_id = ?
                ORDER BY
                    CASE rm.role
                        WHEN 'owner' THEN 1
                        WHEN 'review_admin' THEN 2
                        WHEN 'collaborator' THEN 3
                        WHEN 'reviewer' THEN 4
                        ELSE 5
                    END,
                    rm.added_at ASC
                """,
                (review_id,),
            ).fetchall()
        return [
            ReviewMemberInfo(
                review_id=row["review_id"],
                user=_row_to_user(row),
                role=ReviewRole(row["role"]),
                added_at=row["added_at"],
            )
            for row in rows
        ]

    def add_review_member(
        self,
        review_id: str,
        caller_user_id: str,
        identifier: str,
        role: ReviewRole = ReviewRole.REVIEWER,
    ) -> ReviewMemberInfo:
        """Add an existing user (by username or email) or `agent:antigravity` to a review team."""
        caller_role = self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_MEMBERS
        )
        if caller_role == ReviewRole.REVIEW_ADMIN and role in ADMIN_ROLES:
            raise PermissionDeniedError(
                "Review Admins cannot assign 'owner' or 'review_admin' roles."
            )
        target_user = self.find_user_by_identifier(identifier)
        if target_user.is_system_agent and role in ADMIN_ROLES:
            raise ValidationError(
                "System AI agents cannot hold 'owner' or 'review_admin' roles."
            )

        added_at = utc_now_iso()
        with self.db.connect() as conn:
            existing = conn.execute(
                "SELECT 1 FROM review_members WHERE review_id = ? AND user_id = ? LIMIT 1",
                (review_id, target_user.id),
            ).fetchone()
            if existing is not None:
                raise ConflictError(
                    f"User '{target_user.username}' is already a member of this review."
                )

            conn.execute(
                """
                INSERT INTO review_members (review_id, user_id, role, added_at)
                VALUES (?, ?, ?, ?)
                """,
                (review_id, target_user.id, role.value, added_at),
            )
            self.db.record_audit(
                conn,
                action="member.added",
                target_type="review_member",
                target_id=target_user.id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"username": target_user.username, "role": role.value},
            )

        return ReviewMemberInfo(
            review_id=review_id,
            user=target_user,
            role=role,
            added_at=added_at,
        )

    def ensure_agent_reviewer(
        self, review_id: str, *, actor_user_id: str | None = None
    ) -> ReviewMemberInfo:
        """Idempotently attach `agent:antigravity` to a review as `reviewer`."""
        agent = self.get_system_agent()
        with self.db.connect() as conn:
            self._ensure_review_exists(conn, review_id)
            row = conn.execute(
                "SELECT role, added_at FROM review_members WHERE review_id = ? AND user_id = ? LIMIT 1",
                (review_id, agent.id),
            ).fetchone()
            if row is not None:
                return ReviewMemberInfo(
                    review_id=review_id,
                    user=agent,
                    role=ReviewRole(row["role"]),
                    added_at=row["added_at"],
                )

            added_at = utc_now_iso()
            conn.execute(
                """
                INSERT INTO review_members (review_id, user_id, role, added_at)
                VALUES (?, ?, ?, ?)
                """,
                (review_id, agent.id, ReviewRole.REVIEWER.value, added_at),
            )
            self.db.record_audit(
                conn,
                action="member.agent_attached",
                target_type="review_member",
                target_id=agent.id,
                user_id=actor_user_id or agent.id,
                review_id=review_id,
                details={"username": agent.username, "role": ReviewRole.REVIEWER.value},
            )
            return ReviewMemberInfo(
                review_id=review_id,
                user=agent,
                role=ReviewRole.REVIEWER,
                added_at=added_at,
            )

    def update_review_member_role(
        self,
        review_id: str,
        caller_user_id: str,
        target_user_id: str,
        new_role: ReviewRole,
    ) -> ReviewMemberInfo:
        """Update a member's role while protecting the last Owner and Review Admin hierarchy invariants."""
        caller_role = self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_MEMBERS
        )
        target_user = self.get_user_by_id(target_user_id)
        if target_user.is_system_agent and new_role in ADMIN_ROLES:
            raise ValidationError(
                "System AI agents cannot hold 'owner' or 'review_admin' roles."
            )
        if caller_role == ReviewRole.REVIEW_ADMIN and new_role in ADMIN_ROLES:
            raise PermissionDeniedError(
                "Review Admins cannot promote members to 'owner' or 'review_admin'."
            )

        with self.db.connect() as conn:
            current = conn.execute(
                "SELECT role, added_at FROM review_members WHERE review_id = ? AND user_id = ? LIMIT 1",
                (review_id, target_user_id),
            ).fetchone()
            if current is None:
                raise NotFoundError(
                    f"User '{target_user.username}' is not a member of review '{review_id}'."
                )

            previous_role = ReviewRole(current["role"])
            if caller_role == ReviewRole.REVIEW_ADMIN and previous_role in ADMIN_ROLES:
                raise PermissionDeniedError(
                    "Review Admins cannot modify the role of an Owner or another Review Admin."
                )
            if previous_role == ReviewRole.OWNER and new_role != ReviewRole.OWNER:
                owner_count = conn.execute(
                    "SELECT COUNT(*) FROM review_members WHERE review_id = ? AND role = 'owner'",
                    (review_id,),
                ).fetchone()[0]
                if int(owner_count) <= 1:
                    raise ValidationError(
                        "Cannot demote the last owner of a review. Assign another owner first."
                    )

            conn.execute(
                "UPDATE review_members SET role = ? WHERE review_id = ? AND user_id = ?",
                (new_role.value, review_id, target_user_id),
            )
            self.db.record_audit(
                conn,
                action="member.role_updated",
                target_type="review_member",
                target_id=target_user_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "username": target_user.username,
                    "previous_role": previous_role.value,
                    "new_role": new_role.value,
                },
            )
            return ReviewMemberInfo(
                review_id=review_id,
                user=target_user,
                role=new_role,
                added_at=current["added_at"],
            )

    def remove_review_member(
        self,
        review_id: str,
        caller_user_id: str,
        target_user_id: str,
    ) -> None:
        """Remove a member from a review while protecting the last Owner and Review Admin hierarchy invariants."""
        caller_role = self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_MEMBERS
        )
        target_user = self.get_user_by_id(target_user_id)

        with self.db.connect() as conn:
            current = conn.execute(
                "SELECT role FROM review_members WHERE review_id = ? AND user_id = ? LIMIT 1",
                (review_id, target_user_id),
            ).fetchone()
            if current is None:
                raise NotFoundError(
                    f"User '{target_user.username}' is not a member of review '{review_id}'."
                )

            current_role = ReviewRole(current["role"])
            if caller_role == ReviewRole.REVIEW_ADMIN and current_role in ADMIN_ROLES:
                raise PermissionDeniedError(
                    "Review Admins cannot remove an Owner or another Review Admin."
                )

            if current_role == ReviewRole.OWNER:
                owner_count = conn.execute(
                    "SELECT COUNT(*) FROM review_members WHERE review_id = ? AND role = 'owner'",
                    (review_id,),
                ).fetchone()[0]
                if int(owner_count) <= 1:
                    raise ValidationError(
                        "Cannot remove the last owner of a review."
                    )

            conn.execute(
                "DELETE FROM review_members WHERE review_id = ? AND user_id = ?",
                (review_id, target_user_id),
            )
            self.db.record_audit(
                conn,
                action="member.removed",
                target_type="review_member",
                target_id=target_user_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "username": target_user.username,
                    "removed_role": current["role"],
                },
            )

    # ------------------------------------------------------------------
    # Account area: profile update, password change & email verification
    # ------------------------------------------------------------------

    def update_user_profile(self, user_id: str, req: UserProfileUpdateRequest) -> UserPublic:
        """Update a user's display_name and/or username (email is immutable here)."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ? LIMIT 1", (user_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"User '{user_id}' not found.")
            if bool(row["is_system_agent"]):
                raise PermissionDeniedError("System agent profile cannot be modified.")

            new_display_name = row["display_name"]
            if req.display_name is not None:
                cleaned_dn = req.display_name.strip()
                if not cleaned_dn:
                    raise ValidationError("Display name cannot be empty.")
                new_display_name = cleaned_dn

            new_username = row["username"]
            if req.username is not None and req.username != row["username"]:
                conflict = conn.execute(
                    "SELECT id FROM users WHERE lower(username) = ? AND id != ? LIMIT 1",
                    (req.username.lower(), user_id),
                ).fetchone()
                if conflict is not None:
                    raise ConflictError(f"Username '{req.username}' is already taken.")
                new_username = req.username

            conn.execute(
                "UPDATE users SET display_name = ?, username = ? WHERE id = ?",
                (new_display_name, new_username, user_id),
            )
            self.db.record_audit(
                conn,
                action="user.profile_updated",
                target_type="user",
                target_id=user_id,
                user_id=user_id,
                details={"display_name": new_display_name, "username": new_username},
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            assert updated is not None
            return _row_to_user(updated)

    def change_user_password(self, user_id: str, req: ChangePasswordRequest) -> None:
        """Change a user's password after verifying the current password."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ? LIMIT 1", (user_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"User '{user_id}' not found.")
            if bool(row["is_system_agent"]):
                raise PermissionDeniedError("System agent password cannot be modified.")
            if not verify_password(req.current_password, row["password_hash"]):
                raise AuthenticationError("Current password is incorrect.")

            new_hash = hash_password(req.new_password)
            conn.execute(
                "UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
                (new_hash, user_id),
            )
            self.db.record_audit(
                conn,
                action="user.password_changed",
                target_type="user",
                target_id=user_id,
                user_id=user_id,
                details={},
            )

    def request_password_reset(
        self,
        email: str,
        *,
        locale: Literal["pt-BR", "en"] = "pt-BR",
    ) -> dict[str, Any]:
        """Issue single-use hashed password reset token (30 min TTL) without email enumeration."""
        cleaned = email.strip().lower()
        generic_response = {
            "accepted": True,
            "message": "If an account with that email exists, password reset instructions have been sent.",
        }
        if not cleaned:
            return generic_response

        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ? AND is_system_agent = 0 LIMIT 1",
                (cleaned,),
            ).fetchone()
            if row is None:
                return generic_response
            user = _row_to_user(row)
            now_dt = datetime.now(UTC)
            now_iso = now_dt.isoformat()
            expires_iso = (now_dt + timedelta(minutes=30)).isoformat()

            conn.execute(
                """
                UPDATE email_tokens
                SET used_at = ?
                WHERE user_id = ? AND purpose = 'password_reset' AND used_at IS NULL
                """,
                (now_iso, user.id),
            )
            raw_token = secrets.token_urlsafe(32)
            token_hash = _hash_token(raw_token)
            conn.execute(
                """
                INSERT INTO email_tokens (id, user_id, token_hash, purpose, expires_at, created_at)
                VALUES (?, ?, ?, 'password_reset', ?, ?)
                """,
                (new_id(), user.id, token_hash, expires_iso, now_iso),
            )
            self.db.record_audit(
                conn,
                action="user.password_reset_requested",
                target_type="user",
                target_id=user.id,
                user_id=user.id,
                details={},
            )

        rendered = render_password_reset_email(
            display_name=user.display_name,
            reset_url=self.mailer.build_reset_url(raw_token),
            locale=locale,
        )
        self.mailer.send(user.email, rendered)
        return generic_response

    def confirm_password_reset(self, raw_token: str, new_password: str) -> None:
        """Consume single-use password reset token, update password, and invalidate existing JWT sessions."""
        cleaned = raw_token.strip()
        if not cleaned:
            raise ValidationError("Reset token is required.")
        if len(new_password) < 8:
            raise ValidationError("New password must be at least 8 characters.")

        token_hash = _hash_token(cleaned)
        now_iso = utc_now_iso()
        with self.db.connect() as conn:
            tok = conn.execute(
                """
                SELECT * FROM email_tokens
                WHERE token_hash = ? AND purpose = 'password_reset'
                LIMIT 1
                """,
                (token_hash,),
            ).fetchone()
            if tok is None:
                raise NotFoundError("Password reset token is invalid.")
            if tok["used_at"] is not None:
                raise ValidationError("Password reset token has already been used.")
            if str(tok["expires_at"]) < now_iso:
                raise ValidationError("Password reset token has expired.")

            user_id = str(tok["user_id"])
            new_hash = hash_password(new_password)
            conn.execute(
                "UPDATE email_tokens SET used_at = ? WHERE id = ?",
                (now_iso, tok["id"]),
            )
            conn.execute(
                "UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
                (new_hash, user_id),
            )
            self.db.record_audit(
                conn,
                action="user.password_reset_completed",
                target_type="user",
                target_id=user_id,
                user_id=user_id,
                details={},
            )

    def send_verification_email(
        self,
        user_id: str,
        *,
        locale: Literal["pt-BR", "en"] = "pt-BR",
    ) -> bool:
        """Issue a single-use verification token and dispatch the HTML verification email."""
        user = self.get_user_by_id(user_id)
        if user.is_system_agent or user.email_verified:
            return False

        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        now = datetime.now(UTC)
        expires_at = (now + timedelta(hours=24)).isoformat().replace("+00:00", "Z")
        created_at = now.isoformat().replace("+00:00", "Z")
        token_id = new_id()

        with self.db.connect() as conn:
            conn.execute(
                """
                INSERT INTO email_tokens (id, user_id, token_hash, purpose, expires_at, created_at)
                VALUES (?, ?, ?, 'verify_email', ?, ?)
                """,
                (token_id, user_id, token_hash, expires_at, created_at),
            )
            self.db.record_audit(
                conn,
                action="user.verification_sent",
                target_type="email_token",
                target_id=token_id,
                user_id=user_id,
                details={"email": user.email},
            )

        rendered = render_verification_email(
            display_name=user.display_name,
            verify_url=self.mailer.build_verify_url(raw_token),
            locale=locale,
        )
        self.mailer.send(user.email, rendered)
        return True

    def verify_email_token(self, raw_token: str) -> UserPublic:
        """Validate a verification token and mark the user's email as verified."""
        cleaned = raw_token.strip()
        if not cleaned:
            raise ValidationError("Verification token is required.")

        token_hash = _hash_token(cleaned)
        now_iso = utc_now_iso()
        with self.db.connect() as conn:
            token_row = conn.execute(
                """
                SELECT * FROM email_tokens
                WHERE token_hash = ? AND purpose = 'verify_email'
                LIMIT 1
                """,
                (token_hash,),
            ).fetchone()
            if token_row is None:
                raise ValidationError("Invalid verification token.")
            if token_row["used_at"] is not None:
                raise ValidationError("Verification token has already been used.")
            if str(token_row["expires_at"]) < now_iso:
                raise ValidationError("Verification token has expired.")

            conn.execute(
                "UPDATE email_tokens SET used_at = ? WHERE id = ?",
                (now_iso, token_row["id"]),
            )
            conn.execute(
                "UPDATE users SET email_verified = 1 WHERE id = ?",
                (token_row["user_id"],),
            )
            self.db.record_audit(
                conn,
                action="user.email_verified",
                target_type="user",
                target_id=token_row["user_id"],
                user_id=token_row["user_id"],
                details={"token_id": token_row["id"]},
            )
            user_row = conn.execute(
                "SELECT * FROM users WHERE id = ?", (token_row["user_id"],)
            ).fetchone()
            assert user_row is not None
            return _row_to_user(user_row)

    # ------------------------------------------------------------------
    # Email invitations for unregistered colleagues
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_invitation(row: sqlite3.Row) -> ReviewInvitationInfo:
        return ReviewInvitationInfo(
            id=row["id"],
            review_id=row["review_id"],
            email=row["email"],
            role=ReviewRole(row["role"]),
            status=row["status"],
            invited_by=row["invited_by"],
            expires_at=row["expires_at"],
            created_at=row["created_at"],
        )

    def invite_to_review(
        self,
        review_id: str,
        caller_user_id: str,
        identifier: str,
        role: ReviewRole = ReviewRole.REVIEWER,
        *,
        locale: Literal["pt-BR", "en"] = "pt-BR",
    ) -> InviteMemberResult:
        """Add an existing user directly OR send an HTML email invitation to an unregistered email."""
        caller_role = self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_MEMBERS
        )
        if caller_role == ReviewRole.REVIEW_ADMIN and role in ADMIN_ROLES:
            raise PermissionDeniedError(
                "Review Admins cannot invite users as 'owner' or 'review_admin'."
            )
        cleaned = identifier.strip()
        if not cleaned:
            raise ValidationError("Username or email is required.")

        try:
            member = self.add_review_member(
                review_id=review_id,
                caller_user_id=caller_user_id,
                identifier=cleaned,
                role=role,
            )
            return InviteMemberResult(
                outcome="member_added",
                member=member,
                invitation=None,
                email_dispatched=False,
            )
        except NotFoundError:
            if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
                raise

        email = cleaned.lower()
        caller = self.get_user_by_id(caller_user_id)
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        now = datetime.now(UTC)
        created_at = now.isoformat().replace("+00:00", "Z")
        expires_at = (now + timedelta(days=7)).isoformat().replace("+00:00", "Z")
        invitation_id = new_id()

        with self.db.connect() as conn:
            review_row = conn.execute(
                "SELECT title FROM reviews WHERE id = ? LIMIT 1", (review_id,)
            ).fetchone()
            if review_row is None:
                raise NotFoundError(f"Review '{review_id}' not found.")

            conn.execute(
                """
                UPDATE review_invitations
                SET status = 'revoked'
                WHERE review_id = ? AND lower(email) = ? AND status = 'pending'
                """,
                (review_id, email),
            )
            conn.execute(
                """
                INSERT INTO review_invitations (
                    id, review_id, email, role, token_hash, invited_by, status, expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    invitation_id,
                    review_id,
                    email,
                    role.value,
                    token_hash,
                    caller_user_id,
                    expires_at,
                    created_at,
                ),
            )
            self.db.record_audit(
                conn,
                action="member.invitation_sent",
                target_type="review_invitation",
                target_id=invitation_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"email": email, "role": role.value},
            )
            inv_row = conn.execute(
                "SELECT * FROM review_invitations WHERE id = ?", (invitation_id,)
            ).fetchone()
            assert inv_row is not None
            invitation = self._row_to_invitation(inv_row)

        rendered = render_review_invitation_email(
            inviter_name=caller.display_name,
            review_title=review_row["title"],
            role=role.value,
            invite_url=self.mailer.build_invite_url(raw_token, email),
            locale=locale,
        )
        email_dispatched = True
        try:
            self.mailer.send(email, rendered)
        except Exception:
            email_dispatched = False

        return InviteMemberResult(
            outcome="invitation_sent",
            member=None,
            invitation=invitation,
            email_dispatched=email_dispatched,
        )

    def list_review_invitations(
        self, review_id: str, caller_user_id: str
    ) -> list[ReviewInvitationInfo]:
        """List email invitations for a review."""
        self.require_permission(review_id, caller_user_id, Permission.VIEW_REVIEW)
        with self.db.connect() as conn:
            self._ensure_review_exists(conn, review_id)
            rows = conn.execute(
                """
                SELECT * FROM review_invitations
                WHERE review_id = ?
                ORDER BY created_at DESC
                """,
                (review_id,),
            ).fetchall()
        return [self._row_to_invitation(r) for r in rows]

    def revoke_review_invitation(
        self, review_id: str, caller_user_id: str, invitation_id: str
    ) -> None:
        """Revoke a pending email invitation."""
        caller_role = self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_MEMBERS
        )
        with self.db.connect() as conn:
            inv_row = conn.execute(
                "SELECT role FROM review_invitations WHERE id = ? AND review_id = ? AND status = 'pending' LIMIT 1",
                (invitation_id, review_id),
            ).fetchone()
            if inv_row is None:
                raise NotFoundError(
                    f"Pending invitation '{invitation_id}' not found for review '{review_id}'."
                )
            if caller_role == ReviewRole.REVIEW_ADMIN and ReviewRole(inv_row["role"]) in ADMIN_ROLES:
                raise PermissionDeniedError(
                    "Review Admins cannot revoke invitations for 'owner' or 'review_admin'."
                )
            conn.execute(
                """
                UPDATE review_invitations
                SET status = 'revoked'
                WHERE id = ? AND review_id = ? AND status = 'pending'
                """,
                (invitation_id, review_id),
            )
            self.db.record_audit(
                conn,
                action="member.invitation_revoked",
                target_type="review_invitation",
                target_id=invitation_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={},
            )

    def accept_review_invitation(self, raw_token: str, user_id: str) -> ReviewMemberInfo:
        """Accept a pending review invitation for an authenticated user."""
        cleaned = raw_token.strip()
        if not cleaned:
            raise ValidationError("Invitation token is required.")
        token_hash = _hash_token(cleaned)
        user = self.get_user_by_id(user_id)
        now_iso = utc_now_iso()

        with self.db.connect() as conn:
            inv = conn.execute(
                "SELECT * FROM review_invitations WHERE token_hash = ? LIMIT 1",
                (token_hash,),
            ).fetchone()
            if inv is None:
                raise NotFoundError("Invitation not found.")
            if inv["status"] != "pending":
                raise ValidationError(f"Invitation is already '{inv['status']}'.")
            if str(inv["expires_at"]) < now_iso:
                raise ValidationError("Invitation has expired.")
            if inv["email"].lower() != user.email.lower():
                raise PermissionDeniedError(
                    "This invitation was sent to a different email address."
                )

            existing = conn.execute(
                "SELECT role, added_at FROM review_members WHERE review_id = ? AND user_id = ? LIMIT 1",
                (inv["review_id"], user_id),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO review_members (review_id, user_id, role, added_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (inv["review_id"], user_id, inv["role"], now_iso),
                )
                role = ReviewRole(inv["role"])
                added_at = now_iso
            else:
                role = ReviewRole(existing["role"])
                added_at = existing["added_at"]

            conn.execute(
                """
                UPDATE review_invitations
                SET status = 'accepted', accepted_by = ?
                WHERE id = ?
                """,
                (user_id, inv["id"]),
            )
            self.db.record_audit(
                conn,
                action="member.invitation_accepted",
                target_type="review_invitation",
                target_id=inv["id"],
                user_id=user_id,
                review_id=inv["review_id"],
                details={"email": user.email, "role": role.value},
            )
            return ReviewMemberInfo(
                review_id=inv["review_id"],
                user=user,
                role=role,
                added_at=added_at,
            )

    def get_user_preferences(self, user_id: str) -> dict[str, Any]:
        """Return stored UI/shortcut preferences for a user."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT preferences_json FROM users WHERE id = ? LIMIT 1",
                (user_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"User '{user_id}' not found.")
            raw = json_loads(row["preferences_json"], {})
            return raw if isinstance(raw, dict) else {}

    def update_user_preferences(
        self, user_id: str, preferences: dict[str, Any]
    ) -> dict[str, Any]:
        """Persist UI/shortcut preferences for a user."""
        if not isinstance(preferences, dict):
            raise ValidationError("Preferences payload must be a JSON object.")
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE users SET preferences_json = ? WHERE id = ?",
                (json_dumps(preferences), user_id),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"User '{user_id}' not found.")
        return preferences
