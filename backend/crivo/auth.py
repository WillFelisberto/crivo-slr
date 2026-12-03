"""Authentication (bcrypt + PyJWT), bootstrap accounts (Local Owner + Antigravity), and Team RBAC."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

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
from crivo.db import Database, new_id, utc_now_iso
from crivo.models import (
    AuthTokenResponse,
    Permission,
    ReviewMemberInfo,
    ReviewRole,
    TokenClaims,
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
            Permission.MANAGE_TEAM_AND_REVIEW,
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


def _row_to_user(row: sqlite3.Row) -> UserPublic:
    return UserPublic(
        id=row["id"],
        username=row["username"],
        email=row["email"],
        display_name=row["display_name"],
        is_system_agent=bool(row["is_system_agent"]),
        is_local_owner=bool(row["is_local_owner"]),
        created_at=row["created_at"],
    )


class AuthService:
    """Manages user registration, JWT tokens, system bootstrap principals, and review team RBAC."""

    def __init__(self, db: Database, settings: CrivoSettings) -> None:
        self.db = db
        self.settings = settings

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
                        is_system_agent, is_local_owner, created_at
                    ) VALUES (?, ?, ?, ?, ?, 0, 1, ?)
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
                        is_system_agent, is_local_owner, created_at
                    ) VALUES (?, ?, ?, ?, ?, 1, 0, ?)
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

    def register_user(self, req: UserRegisterRequest) -> UserPublic:
        """Create a new human user account with a bcrypt-hashed password."""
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
                    is_system_agent, is_local_owner, created_at
                ) VALUES (?, ?, ?, ?, ?, 0, 0, ?)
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
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            assert row is not None
            return _row_to_user(row)

    def create_access_token(
        self, user: UserPublic, *, expires_delta: timedelta | None = None
    ) -> tuple[str, int]:
        """Issue a signed JWT access token for a human user and return (token, expires_in_seconds)."""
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
        payload = {
            "sub": user.id,
            "username": user.username,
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
        """Verify JWT signature and expiration, returning validated claims."""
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

        return TokenClaims(
            sub=str(decoded["sub"]),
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
                    u.created_at
                FROM review_members rm
                JOIN users u ON u.id = rm.user_id
                WHERE rm.review_id = ?
                ORDER BY
                    CASE rm.role
                        WHEN 'owner' THEN 1
                        WHEN 'collaborator' THEN 2
                        WHEN 'reviewer' THEN 3
                        ELSE 4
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
        self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_TEAM_AND_REVIEW
        )
        target_user = self.find_user_by_identifier(identifier)
        if target_user.is_system_agent and role == ReviewRole.OWNER:
            raise ValidationError("System AI agents cannot hold the 'owner' role.")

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
        """Update a member's role while protecting the last Owner invariant."""
        self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_TEAM_AND_REVIEW
        )
        target_user = self.get_user_by_id(target_user_id)
        if target_user.is_system_agent and new_role == ReviewRole.OWNER:
            raise ValidationError("System AI agents cannot hold the 'owner' role.")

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
        """Remove a member from a review while protecting the last Owner invariant."""
        self.require_permission(
            review_id, caller_user_id, Permission.MANAGE_TEAM_AND_REVIEW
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

            if ReviewRole(current["role"]) == ReviewRole.OWNER:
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
