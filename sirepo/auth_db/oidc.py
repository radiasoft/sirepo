"""Pending OpenID Connect requests and account bindings.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import sirepo.auth_db
import sirepo.srtime
import sqlalchemy


class AuthOidcLogin(sirepo.auth_db.UserDbBase):
    """Email and subject mark registration; consumed retains in-flight login."""

    __tablename__ = "auth_oidc_login_t"
    state = sqlalchemy.Column(sqlalchemy.String(64), primary_key=True)
    nonce = sqlalchemy.Column(sqlalchemy.String(64), nullable=False)
    verifier = sqlalchemy.Column(sqlalchemy.String(128), nullable=False)
    simulation_type = sqlalchemy.Column(sqlalchemy.String(100), nullable=False)
    expires = sqlalchemy.Column(sqlalchemy.DateTime(), nullable=False)
    email = sqlalchemy.Column(sqlalchemy.String(255))
    issuer = sqlalchemy.Column(sqlalchemy.String(2048))
    subject = sqlalchemy.Column(sqlalchemy.String(255))
    guest_uid = sqlalchemy.Column(sirepo.auth_db.STRING_ID)
    consumed = sqlalchemy.Column(sqlalchemy.Boolean, nullable=False, default=False)

    def is_pending_authorization(self):
        return not self.email and self._is_pending()

    def is_pending_registration(self):
        return bool(self.email and self.issuer and self.subject) and self._is_pending()

    def _is_pending(self):
        return not self.consumed and self.expires >= sirepo.srtime.utc_now()


class AuthOidcUser(sirepo.auth_db.UserDbBase):
    """Map a provider subject to its Sirepo account."""

    __tablename__ = "auth_oidc_user_t"
    issuer = sqlalchemy.Column(sqlalchemy.String(2048), primary_key=True)
    subject = sqlalchemy.Column(sqlalchemy.String(255), primary_key=True)
    uid = sqlalchemy.Column(sirepo.auth_db.STRING_ID, nullable=False, unique=True)
