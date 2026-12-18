"""Pending OpenID Connect requests and account bindings.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import sirepo.auth_db
import sirepo.srtime
import sqlalchemy


class AuthOidcLogin(sirepo.auth_db.UserDbBase):
    """An in-flight exchange has neither authorization nor registration data."""

    __tablename__ = "auth_oidc_login_t"
    state = sqlalchemy.Column(sqlalchemy.String(64), primary_key=True)
    nonce = sqlalchemy.Column(sqlalchemy.String(64))
    verifier = sqlalchemy.Column(sqlalchemy.String(128))
    simulation_type = sqlalchemy.Column(sqlalchemy.String(100), nullable=False)
    expires = sqlalchemy.Column(sqlalchemy.DateTime(), nullable=False)
    email = sqlalchemy.Column(sqlalchemy.String(255))
    issuer = sqlalchemy.Column(sqlalchemy.String(2048))
    subject = sqlalchemy.Column(sqlalchemy.String(255))
    guest_uid = sqlalchemy.Column(sirepo.auth_db.STRING_ID)

    def is_pending_authorization(self):
        return (
            bool(self.nonce and self.verifier and not self.email)
            and self._is_current()
        )

    def is_pending_registration(self):
        return bool(self.email and self.issuer and self.subject) and self._is_current()

    def _is_current(self):
        return self.expires >= sirepo.srtime.utc_now()


class AuthOidcUser(sirepo.auth_db.UserDbBase):
    """Map a provider subject to its Sirepo account."""

    __tablename__ = "auth_oidc_user_t"
    issuer = sqlalchemy.Column(sqlalchemy.String(2048), primary_key=True)
    subject = sqlalchemy.Column(sqlalchemy.String(255), primary_key=True)
    uid = sqlalchemy.Column(sirepo.auth_db.STRING_ID, nullable=False, unique=True)
