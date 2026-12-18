"""OpenID Connect authorization-code login with a single trusted provider.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.httpx_client import AsyncOAuth2Client
from authlib.oidc.core import CodeIDToken
from authlib.oauth2.rfc7523 import PrivateKeyJWT
from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet, RSAKey
from pykern import pkconfig, pkinspect
from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdlog
from pathlib import Path
import base64
import datetime
import hmac
import httpx
import pyisemail
import secrets
import sqlalchemy.exc
import time
import urllib.parse
import sirepo.auth
import sirepo.feature_config
import sirepo.cron
import sirepo.events
import sirepo.quest
import sirepo.srtime
import sirepo.uri
import sirepo.util


AUTH_METHOD = sirepo.auth.METHOD_OIDC
AUTH_METHOD_VISIBLE = True
UserModel = "AuthEmailUser"
this_module = pkinspect.this_module()

_COOKIE_STATE = "oidc_state"
_LOGIN_LIFETIME = datetime.timedelta(minutes=10)
_cfg = None
_ASSERTION_LIFETIME_SECONDS = 300


class API(sirepo.quest.API):
    @sirepo.quest.Spec("allow_cookieless_set_user")
    async def api_authOidcLogin(self, simulation_type):
        try:
            return await self._login_redirect(simulation_type)
        except sirepo.util.Forbidden:
            if _finish_pending(self):
                self.auth_db.commit()
            self.auth.login_fail_redirect(this_module, "oauth-state")

    async def _login_redirect(self, simulation_type):
        _require_http_get(self)
        req = self.parse_params(type=simulation_type)
        guest_uid = _guest_context(self)
        if guest_uid is None:
            self.auth.reset_state()
        async with _client() as client:
            metadata = await _metadata(client)
            state = secrets.token_urlsafe(32)
            nonce = secrets.token_urlsafe(32)
            verifier = secrets.token_urlsafe(48)
            url, _ = client.create_authorization_url(
                metadata["authorization_endpoint"],
                state=state,
                nonce=nonce,
                code_verifier=verifier,
                response_mode="query",
            )
            _delete_expired(self)
            _finish_pending(self)
            _new_pending(
                self,
                req.type,
                guest_uid,
                state=state,
                nonce=nonce,
                verifier=verifier,
            )
        return self.reply_redirect(url)

    @sirepo.quest.Spec("allow_visitor")
    async def api_authOidcCallback(self):
        try:
            return await self._callback()
        except sirepo.util.Forbidden:
            self.auth.login_fail_redirect(this_module, "oauth-state")

    @sirepo.quest.Spec("require_cookie_sentinel", display_name="UserDisplayName")
    async def api_authOidcCompleteRegistration(self):
        req = self.parse_post()
        pending = _pending(self)
        if not pending or not pending.is_pending_registration():
            self.auth.login_fail_redirect(this_module, "oauth-state")
        if not _same_context(self, pending.guest_uid):
            if _finish_pending(self):
                self.auth_db.commit()
            self.auth.login_fail_redirect(this_module, "oauth-state")
        if pending.simulation_type != req.type:
            raise sirepo.util.BadRequest("OIDC registration application mismatch")
        moderated = sirepo.feature_config.cfg().is_registration_moderated
        reason = req.req_data.get("reason")
        if moderated and (not isinstance(reason, str) or not reason.strip()):
            raise sirepo.util.UserAlert("Reason for requesting access not provided")
        display_name = req.req_data.get("displayName")
        if not isinstance(display_name, str) or not display_name.strip():
            raise sirepo.util.UserAlert("Full name not provided")
        name = self.auth.parse_display_name(display_name)
        identity = PKDict(
            issuer=pending.issuer,
            subject=pending.subject,
            email=pending.email,
        )
        if not _finish_pending(self):
            self.auth.login_fail_redirect(this_module, "oauth-state")
        self.auth_db.commit()
        # Another browser may have completed registration since the callback.
        try:
            user, binding = _identity_user(self, identity)
            if not self.auth.need_complete_registration(user):
                self.auth.login_fail_redirect(this_module, "oauth-state")
            _login(
                self,
                user,
                binding,
                req.type,
                display_name=name,
                moderation_reason=reason,
            )
        except sirepo.util.Forbidden:
            self.auth.login_fail_redirect(this_module, "oauth-state")

    async def _callback(self):
        _require_http_get(self)
        params = urllib.parse.parse_qs(
            urllib.parse.urlsplit(self.sreq.http_request_uri).query,
            keep_blank_values=True,
        )
        if any(len(v) != 1 for v in params.values()):
            raise sirepo.util.Forbidden("duplicate OIDC callback parameters")
        params = {k: v[0] for k, v in params.items()}
        state = params.get("state", "")
        expected = self.cookie.unchecked_get_value(_COOKIE_STATE)
        if not expected or not hmac.compare_digest(
            state.encode("utf-8"), expected.encode("utf-8")
        ):
            raise sirepo.util.Forbidden("invalid OIDC login state")
        pending = _pending(self)
        if not pending or not pending.is_pending_authorization():
            raise sirepo.util.Forbidden("expired or consumed OIDC login state")
        if not _same_context(self, pending.guest_uid):
            if _finish_pending(self):
                self.auth_db.commit()
            raise sirepo.util.Forbidden("OIDC login context changed")
        login = pending.as_pkdict()
        # Clear the one-time values before network I/O, retaining the row for logout.
        claimed = (
            pending.query()
            .filter_by(state=state, nonce=login.nonce)
            .update(dict(nonce=None, verifier=None))
        )
        self.auth_db.commit()
        if claimed != 1:
            raise sirepo.util.Forbidden("consumed OIDC login state")
        try:
            claims = await self._exchange(params, login)
        finally:
            completed = _finish_pending(self)
            # Commit the deletion even when the exchange fails, so a failed
            # callback cannot leave a claimed row behind.
            self.auth_db.commit()
        if not completed:
            raise sirepo.util.Forbidden("OIDC login was canceled")
        if not _same_context(self, login.guest_uid):
            raise sirepo.util.Forbidden("OIDC login context changed")
        _registration_or_login(self, _validated_identity(claims), login.simulation_type)

    async def _exchange(self, params, login):
        if params.get("error"):
            raise sirepo.util.Forbidden("OIDC authorization was denied")
        if not params.get("code"):
            raise sirepo.util.Forbidden("missing OIDC authorization code")
        if params.get("iss", _cfg.issuer) != _cfg.issuer:
            raise sirepo.util.Forbidden("invalid OIDC authorization issuer")
        async with _client() as client:
            metadata = await _metadata(client)
            if (
                metadata.get("authorization_response_iss_parameter_supported") is True
                and params.get("iss") != _cfg.issuer
            ):
                raise sirepo.util.Forbidden(
                    "missing or invalid OIDC authorization issuer"
                )
            stage = "token exchange"
            try:
                token_request = dict(
                    grant_type="authorization_code",
                    code=params["code"],
                    code_verifier=login.verifier,
                )
                if _cfg.token_endpoint_auth_method == "private_key_jwt":
                    token_request["client_id"] = _cfg.client_id
                token = await client.fetch_token(
                    metadata["token_endpoint"],
                    **token_request,
                )
                if not isinstance(token, dict):
                    raise sirepo.util.Forbidden("invalid OIDC token response")
                if not isinstance(token.get("id_token"), str) or not token["id_token"]:
                    raise sirepo.util.Forbidden("missing or invalid OIDC ID token")
                stage = "signing-key retrieval"
                response = await client.request(
                    "GET", metadata["jwks_uri"], withhold_token=True
                )
                response.raise_for_status()
                keys = KeySet.import_key_set(response.json())
                stage = "ID-token validation"
                decoded = jwt.decode(
                    token["id_token"],
                    keys,
                    algorithms=["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"],
                )
                access_token = token.get("access_token")
                if "at_hash" in decoded.claims and (
                    not isinstance(access_token, str) or not access_token
                ):
                    raise sirepo.util.Forbidden("missing OIDC access token for at_hash")
                claims = CodeIDToken(
                    decoded.claims,
                    decoded.header,
                    options={
                        "iss": {"essential": True, "value": _cfg.issuer},
                        "aud": {"essential": True, "value": _cfg.client_id},
                    },
                    params={
                        "nonce": login.nonce,
                        "client_id": _cfg.client_id,
                        "access_token": access_token,
                    },
                )
                claims.validate(leeway=30)
                return claims
            except (
                OAuthError,
                JoseError,
                httpx.HTTPError,
                httpx.InvalidURL,
                ValueError,
                KeyError,
                TypeError,
                sirepo.util.Forbidden,
            ) as e:
                pkdlog("OIDC {} failed: {}", stage, type(e).__name__)
                raise sirepo.util.Forbidden("OIDC authentication failed") from None


def init_apis(*args, **kwargs):
    global _cfg

    _cfg = pkconfig.init(
        issuer=pkconfig.Required(_cfg_url, "Exact OIDC provider issuer URL"),
        client_id=pkconfig.Required(str, "OIDC client identifier"),
        client_secret=(None, str, "OIDC confidential client secret"),
        client_key_file=(None, str, "PEM private key for private_key_jwt"),
        client_cert_file=(None, str, "PEM certificate for private_key_jwt"),
        client_assertion_alg=("PS256", str, "OIDC client assertion signing algorithm"),
        email_claim=("email", str, "ID-token claim containing email or username"),
        email_domain=(
            None,
            _cfg_email_domain,
            "Domain appended to usernames without @",
        ),
        require_verified_email=(
            True,
            bool,
            "Require email_verified=true from provider",
        ),
        scopes=(("openid", "email", "profile"), tuple, "OIDC scopes to request"),
        redirect_uri=pkconfig.Required(
            _cfg_url, "Registered public URL ending in /auth-oidc-callback"
        ),
        token_endpoint_auth_method=(
            "client_secret_basic",
            str,
            "Token authentication: client_secret_basic, client_secret_post, or private_key_jwt",
        ),
    )
    if "openid" not in _cfg.scopes:
        raise AssertionError("OIDC scopes must include openid")
    if not _cfg.email_claim:
        raise AssertionError("OIDC email_claim must not be empty")
    if _cfg.email_domain and _cfg.require_verified_email:
        raise AssertionError("OIDC email_domain requires require_verified_email=false")
    if _cfg.token_endpoint_auth_method not in (
        "client_secret_basic",
        "client_secret_post",
        "private_key_jwt",
    ):
        raise AssertionError("invalid OIDC token_endpoint_auth_method")
    if _cfg.client_assertion_alg not in ("PS256", "PS384", "PS512"):
        raise AssertionError("invalid OIDC client_assertion_alg")
    if _cfg.token_endpoint_auth_method == "private_key_jwt":
        if _cfg.client_secret:
            raise AssertionError("OIDC client_secret must be unset for private_key_jwt")
        if not _cfg.client_key_file or not _cfg.client_cert_file:
            raise AssertionError(
                "OIDC client_key_file and client_cert_file are required for private_key_jwt"
            )
        _cfg.client_signing_key, _cfg.client_cert_thumbprint = _load_client_credentials(
            _cfg.client_key_file, _cfg.client_cert_file
        )
    else:
        if not _cfg.client_secret:
            raise AssertionError(
                "OIDC client_secret is required for client secret auth"
            )
        if _cfg.client_key_file or _cfg.client_cert_file:
            raise AssertionError(
                "OIDC client key and certificate require private_key_jwt"
            )
    if urllib.parse.urlsplit(_cfg.issuer).query:
        raise AssertionError("OIDC issuer must not have a query")
    u = urllib.parse.urlsplit(_cfg.redirect_uri)
    if u.path != "/auth-oidc-callback" or u.query:
        raise AssertionError("OIDC redirect_uri must end in /auth-oidc-callback")
    sirepo.cron.CronTask(60 * 60, _cleanup, None)
    sirepo.events.register(
        PKDict(auth_logout=_event_auth_logout, end_api_call=_event_end_api_call)
    )


def _new_pending(qcall, sim_type, guest_uid, state=None, **fields):
    pending = qcall.auth_db.model(
        "AuthOidcLogin",
        state=state or secrets.token_urlsafe(32),
        simulation_type=sim_type,
        expires=sirepo.srtime.utc_now() + _LOGIN_LIFETIME,
        guest_uid=guest_uid,
        **fields,
    )
    pending.save()
    qcall.cookie.set_value(_COOKIE_STATE, pending.state)
    return pending


def _pending(qcall):
    if state := qcall.cookie.unchecked_get_value(_COOKIE_STATE):
        return qcall.auth_db.model("AuthOidcLogin").unchecked_search_by(state=state)
    return None


def _finish_pending(qcall):
    state = qcall.cookie.unchecked_get_value(_COOKIE_STATE)
    if not state:
        return False
    # A canceled callback must not overwrite a newer browser cookie.
    if not qcall.auth_db.model("AuthOidcLogin").query().filter_by(state=state).delete():
        return False
    qcall.cookie.unchecked_remove(_COOKIE_STATE)
    return True


def _event_auth_logout(qcall, kwargs):
    if _finish_pending(qcall):
        qcall.auth_db.commit()
    else:
        qcall.cookie.unchecked_remove(_COOKIE_STATE)


def _event_end_api_call(qcall, kwargs):
    pending = _pending(qcall)
    if pending and not _same_context(qcall, pending.guest_uid):
        if _finish_pending(qcall):
            qcall.auth_db.commit()
        qcall.cookie.save_to_reply(kwargs.resp)


def _guest_context(qcall):
    if uid := qcall.auth.user_if_logged_in(qcall.auth.METHOD_GUEST):
        return uid
    if qcall.auth.is_logged_in():
        raise sirepo.util.Forbidden("Log out before starting OIDC login")
    return None


def _same_context(qcall, guest_uid):
    if guest_uid is None:
        return not qcall.auth.is_logged_in()
    return qcall.auth.user_if_logged_in(qcall.auth.METHOD_GUEST) == guest_uid


async def _cleanup(_):
    with sirepo.quest.start() as qcall:
        _delete_expired(qcall)


def _delete_expired(qcall):
    m = qcall.auth_db.model("AuthOidcLogin")
    m.query().filter(type(m).expires < sirepo.srtime.utc_now()).delete()


def _cfg_url(value):
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        raise AssertionError("OIDC URL must be a valid string")
    u = urllib.parse.urlsplit(value)
    try:
        _ = u.port
    except ValueError as e:
        raise AssertionError("OIDC URL has an invalid port") from e
    if (
        u.scheme not in ("https", "http")
        or not u.hostname
        or "@" in u.netloc
        or u.username
        or u.password
        or u.fragment
        or (u.scheme != "https" and u.hostname not in ("localhost", "127.0.0.1", "::1"))
    ):
        raise AssertionError("OIDC URLs require HTTPS (HTTP allowed only on loopback)")
    return value


def _cfg_email_domain(value):
    value = value.lower()
    if "@" in value or not pyisemail.is_email("oidc@" + value):
        raise AssertionError("invalid OIDC email_domain")
    return value


def _client():
    private_key = _cfg.token_endpoint_auth_method == "private_key_jwt"
    client = AsyncOAuth2Client(
        _cfg.client_id,
        _cfg.client_signing_key if private_key else _cfg.client_secret,
        token_endpoint_auth_method=_cfg.token_endpoint_auth_method,
        redirect_uri=_cfg.redirect_uri,
        scope=" ".join(_cfg.scopes),
        code_challenge_method="S256",
        timeout=10,
        follow_redirects=False,
    )
    if private_key:
        now = int(time.time())
        client.register_client_auth_method(
            PrivateKeyJWT(
                claims=dict(iat=now, nbf=now, exp=now + _ASSERTION_LIFETIME_SECONDS),
                headers={
                    "typ": "JWT",
                    "x5t#S256": _cfg.client_cert_thumbprint,
                },
                alg=_cfg.client_assertion_alg,
            )
        )
    return client


def _load_client_credentials(key_file, cert_file):
    try:
        key_pem = Path(key_file).read_bytes()
        key = serialization.load_pem_private_key(key_pem, password=None)
        cert = x509.load_pem_x509_certificate(Path(cert_file).read_bytes())
        public_key = cert.public_key()
    except (OSError, TypeError, ValueError, UnsupportedAlgorithm) as e:
        raise AssertionError(
            "OIDC client key or certificate is unreadable or invalid"
        ) from e
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 4096:
        raise AssertionError("OIDC client key must be RSA with at least 4096 bits")
    if not isinstance(public_key, rsa.RSAPublicKey):
        raise AssertionError("OIDC client certificate must contain an RSA public key")
    if key.public_key().public_numbers() != public_key.public_numbers():
        raise AssertionError("OIDC client key does not match its certificate")
    now = datetime.datetime.now(datetime.timezone.utc)
    not_before = getattr(cert, "not_valid_before_utc", None) or (
        cert.not_valid_before.replace(tzinfo=datetime.timezone.utc)
    )
    not_after = getattr(cert, "not_valid_after_utc", None) or (
        cert.not_valid_after.replace(tzinfo=datetime.timezone.utc)
    )
    if not (not_before <= now <= not_after):
        raise AssertionError("OIDC client certificate is expired or not yet valid")
    thumbprint = (
        base64.urlsafe_b64encode(cert.fingerprint(hashes.SHA256()))
        .rstrip(b"=")
        .decode("ascii")
    )
    return RSAKey.import_key(key), thumbprint


def _validated_identity(claims):
    subject = claims.get("sub")
    email = claims.get(_cfg.email_claim)
    if email is None:
        pkdlog("OIDC identity validation failed: configured email claim is missing")
        raise sirepo.util.Forbidden("OIDC email claim is missing")
    if isinstance(email, str) and "@" not in email and _cfg.email_domain:
        email += "@" + _cfg.email_domain
    verified = claims.get("email_verified")
    if (
        not isinstance(subject, str)
        or not subject
        or len(subject) > 255
        or not isinstance(email, str)
        or len(email) > 255
        or not pyisemail.is_email(email)
        or (
            verified is not True
            and (_cfg.require_verified_email or "email_verified" in claims)
        )
    ):
        pkdlog(
            "OIDC identity validation failed: subject, mapped email, or verification missing or invalid"
        )
        raise sirepo.util.Forbidden("OIDC identity does not satisfy email policy")
    return PKDict(issuer=_cfg.issuer, subject=subject, email=email.lower())


def _existing_email_user(qcall, email):
    users = qcall.auth_db.model(UserModel)
    user = users.unchecked_search_by(user_name=email)
    if not user:
        user = users.unchecked_search_by(unverified_email=email)
        if user and user.user_name not in (None, email):
            pkdlog("OIDC account resolution failed: email conflicts with an account")
            raise sirepo.util.Forbidden("OIDC email conflicts with an account")
    return user


def _registration_or_login(qcall, identity, sim_type):
    user, binding = _identity_user(qcall, identity)
    if not qcall.auth.need_complete_registration(user):
        return _login(qcall, user, binding, sim_type)
    _new_pending(qcall, sim_type, _guest_context(qcall), **identity)
    raise sirepo.util.Redirect(sirepo.uri.local_route(sim_type, "oidcRegistration"))


def _identity_user(qcall, identity):
    """Resolve the account and its existing or unsaved subject binding."""
    if identity.issuer != _cfg.issuer:
        raise sirepo.util.Forbidden("OIDC provider changed during registration")
    email_user = _existing_email_user(qcall, identity.email)
    bindings = qcall.auth_db.model("AuthOidcUser")
    key = dict(issuer=identity.issuer, subject=identity.subject)
    binding = bindings.unchecked_search_by(**key)
    if not binding:
        if (
            email_user
            and email_user.uid
            and bindings.unchecked_search_by(uid=email_user.uid)
        ):
            pkdlog("OIDC account is already bound to another subject")
            raise sirepo.util.Forbidden(
                "OIDC account is already bound to another identity"
            )
        return (
            email_user
            or qcall.auth_db.model(UserModel, unverified_email=identity.email),
            bindings.new(**key),
        )
    user = qcall.auth_db.model(UserModel).unchecked_search_by(uid=binding.uid)
    if not user:
        pkdlog("OIDC subject mapping refers to a missing user")
        raise sirepo.util.Forbidden("OIDC subject mapping is invalid")
    if email_user and email_user.uid and email_user.uid != user.uid:
        pkdlog("OIDC subject mapping conflicts with the configured email claim")
        raise sirepo.util.Forbidden("OIDC identity conflicts with an existing account")
    return user, binding


def _login(
    qcall,
    user,
    binding,
    sim_type,
    display_name=None,
    moderation_reason=None,
):
    if not user.user_name:
        user.user_name = user.unverified_email
        user.save()
    if not qcall.auth.user_if_logged_in(qcall.auth.METHOD_GUEST):
        # Preserve normal guest migration without linking other browser accounts.
        qcall.auth.reset_state()
    # Existing accounts may commit during guest migration. New accounts
    # receive their uid only inside auth.login.
    uid = user.uid
    if uid and not binding.uid:
        binding.uid = uid
        binding.save()
    try:
        qcall.auth.login(
            this_module,
            model=user,
            sim_type=sim_type,
            want_redirect=display_name is None,
            display_name=display_name,
            moderation_reason=moderation_reason,
        )
    except (sirepo.util.Redirect, sirepo.util.SReplyExc):
        if not uid:
            binding.uid = user.uid
            binding.save()
        try:
            qcall.auth_db.commit()
        except sqlalchemy.exc.IntegrityError:
            qcall.auth.reset_state()
            pkdlog("OIDC account binding conflicted on commit")
            raise sirepo.util.Forbidden("OIDC account conflict") from None
        raise
    except sqlalchemy.exc.IntegrityError:
        qcall.auth.reset_state()
        pkdlog("OIDC account creation conflicted on commit")
        raise sirepo.util.Forbidden("OIDC account conflict") from None
    except Exception:
        qcall.auth.reset_state()
        raise


async def _metadata(client):
    try:
        response = await client.request(
            "GET",
            _cfg.issuer.rstrip("/") + "/.well-known/openid-configuration",
            withhold_token=True,
        )
        response.raise_for_status()
        metadata = response.json()
        if metadata["issuer"] != _cfg.issuer:
            raise sirepo.util.Forbidden("OIDC discovery issuer mismatch")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            _cfg_url(metadata[key])
        return metadata
    except (
        httpx.HTTPError,
        httpx.InvalidURL,
        ValueError,
        KeyError,
        TypeError,
        AssertionError,
        sirepo.util.Forbidden,
    ) as e:
        pkdlog("OIDC discovery failed: {}", type(e).__name__)
        raise sirepo.util.Forbidden("OIDC discovery failed") from None


def _require_http_get(qcall):
    if qcall.sreq.http_method != "GET" or "http_request_uri" not in qcall.sreq:
        raise sirepo.util.Forbidden("OIDC login requires HTTP GET navigation")
