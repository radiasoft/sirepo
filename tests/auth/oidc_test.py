"""OIDC identity binding and configuration.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import pytest


@pytest.fixture(scope="module")
def _qcall():
    from pykern import pkunit
    from sirepo import srunit

    pkunit.empty_work_dir()
    with srunit.quest_start(
        cfg={
            "SIREPO_AUTH_METHODS": "oidc",
            "SIREPO_AUTH_OIDC_ISSUER": "https://idp.example",
            "SIREPO_AUTH_OIDC_CLIENT_ID": "sirepo",
            "SIREPO_AUTH_OIDC_CLIENT_SECRET": "test-secret",
            "SIREPO_AUTH_OIDC_REDIRECT_URI": "https://sirepo.example/auth-oidc-callback",
            "SIREPO_FEATURE_CONFIG_SIM_TYPES": "myapp",
            "SIREPO_FEATURE_CONFIG_IS_REGISTRATION_MODERATED": "0",
        }
    ) as q:
        yield q


@pytest.fixture
def qcall(_qcall):
    _qcall.auth.reset_state()
    return _qcall


def test_accounts(qcall):
    from pykern import pkunit
    from sirepo import util

    uid = _login(qcall, "accounts-subject", "Existing@Example.com")
    pkunit.pkeq(True, qcall.auth.need_complete_registration(uid))
    qcall.auth.complete_registration("Existing User")
    roles = qcall.auth_db.model("UserRole").get_roles(uid)
    pkunit.pkeq("existing@example.com", qcall.auth.user_name(uid))
    pkunit.pkeq(uid, qcall.auth.unchecked_get_user("existing@example.com"))
    pkunit.pkeq("Existing User", qcall.auth.user_display_name(uid))
    with pytest.raises(util.Forbidden):
        _login(qcall, "accounts-alias-subject", "EXISTING@example.com")
    assert (
        qcall.auth_db.model("AuthOidcUser").unchecked_search_by(
            issuer="https://idp.example",
            subject="accounts-alias-subject",
        )
        is None
    )
    changed = _login(qcall, "accounts-subject", "changed@example.com")
    pkunit.pkeq(uid, changed)
    pkunit.pkeq(roles, qcall.auth_db.model("UserRole").get_roles(uid))
    pkunit.pkeq("existing@example.com", qcall.auth.user_name(changed))
    pkunit.pkeq(uid, _login(qcall, "accounts-subject", "existing@example.com"))
    pkunit.pkne(uid, _login(qcall, "accounts-other-subject", "other@example.com"))


def test_subject_email_conflict(qcall):
    from sirepo import util

    original = _login(qcall, "conflict-stable-subject", "first@example.com")
    qcall.auth.complete_registration("First User")
    other = _login(qcall, "conflict-other-subject", "second@example.com")
    qcall.auth.complete_registration("Second User")
    with pytest.raises(util.Forbidden):
        _login(qcall, "conflict-stable-subject", "second@example.com")
    assert original != other
    # An unclaimed pending email row (uid=None) must not block a bound subject.
    qcall.auth_db.model(
        "AuthEmailUser", unverified_email="unclaimed-pending@example.com"
    ).save()
    qcall.auth_db.commit()
    assert _login(qcall, "conflict-stable-subject", "unclaimed-pending@example.com") == original


def test_missing_email_preserves_binding(qcall):
    from sirepo import util

    uid = _login(qcall, "missing-user-subject", "missing-user@example.com")
    qcall.auth_db.model("AuthEmailUser").unchecked_search_by(uid=uid).delete()
    qcall.auth_db.commit()
    with pytest.raises(util.Forbidden):
        _login(qcall, "missing-user-subject", "missing-user@example.com")
    assert (
        qcall.auth_db.model("AuthOidcUser").search_by(uid=uid).subject
        == "missing-user-subject"
    )


def test_missing_user_dir_removes_binding(qcall):
    from sirepo import srdb

    uid = _login(qcall, "deleted-subject", "deleted@example.com")
    qcall.auth.user_dir_not_found(srdb.root().join("user", uid), uid)
    assert qcall.auth_db.model("AuthOidcUser").unchecked_search_by(uid=uid) is None
    assert _login(qcall, "deleted-subject", "deleted@example.com") != uid


def test_link_existing_and_pending(qcall):
    from pykern import pkunit
    from sirepo import util

    qcall.auth_db.model(
        "AuthEmailUser",
        unverified_email="pre-existing@example.com",
        user_name="pre-existing@example.com",
    ).save()
    uid = _login(qcall, "link-existing-subject", "PRE-EXISTING@example.com")
    pkunit.pkeq("pre-existing@example.com", qcall.auth.user_name(uid))
    with pytest.raises(util.Forbidden):
        _login(qcall, "link-existing-other-subject", "pre-existing@example.com")
    qcall.auth_db.model("AuthEmailUser", unverified_email="pending@example.com").save()
    uid = _login(qcall, "link-pending-subject", "pending@example.com")
    pkunit.pkeq("pending@example.com", qcall.auth.user_name(uid))
    cli_uid = qcall.auth.create_user_from_email("cli-user@example.com", "CLI User")
    qcall.auth_db.commit()
    pkunit.pkeq(cli_uid, _login(qcall, "cli-user-subject", "cli-user@example.com"))
    pkunit.pkeq("CLI User", qcall.auth.user_display_name(cli_uid))


def test_invalid_accounts(qcall):
    from sirepo import util
    from sirepo.auth import oidc

    with pytest.raises(util.Forbidden):
        oidc._validated_identity({"email": "valid@example.com", "email_verified": True})
    with pytest.raises(util.Forbidden):
        _login(qcall, "x" * 256, "valid@example.com")
    qcall.auth_db.model(
        "AuthEmailUser",
        user_name="renamed@example.com",
        unverified_email="old@example.com",
    ).save()
    with pytest.raises(util.Forbidden):
        _login(qcall, "conflict", "old@example.com")


def test_urls(qcall):
    from sirepo.auth import oidc

    for url in (
        "https://idp.example",
        "http://localhost:9000",
        "http://127.0.0.1:9000",
        "http://[::1]:9000",
    ):
        assert oidc._cfg_url(url) == url
    for url in (
        "http://idp.example",
        "//idp.example",
        "https://user:password@idp.example",
        "https://@idp.example",
        "https://idp.example:bad",
        "https://idp.example/path with space",
        "https://idp.example/\n",
        "https://idp.example/#fragment",
        "javascript:alert(1)",
    ):
        with pytest.raises(AssertionError):
            oidc._cfg_url(url)


@pytest.mark.parametrize(
    "value,domain,verified,required,expected",
    [
        ("Person@Example.org", None, True, True, "person@example.org"),
        ("Person", "example.org", None, False, "person@example.org"),
        ("Person@Other.org", "example.org", None, False, "person@other.org"),
        ("Person", None, None, False, None),
        ("bad name", "example.org", None, False, None),
        (["Person"], "example.org", None, False, None),
        (None, "example.org", None, False, None),
        ("Person@Example.org", None, None, True, None),
        ("Person@Example.org", None, False, False, None),
        ("Person@Example.org", None, "true", False, None),
        ("Person@Example.org", None, 1, False, None),
        ("x" * 250, "example.org", None, False, None),
    ],
)
def test_email_mapping(qcall, monkeypatch, value, domain, verified, required, expected):
    from sirepo import util
    from sirepo.auth import oidc

    monkeypatch.setitem(oidc._cfg, "email_claim", "directory_user")
    monkeypatch.setitem(oidc._cfg, "email_domain", domain)
    monkeypatch.setitem(oidc._cfg, "require_verified_email", required)
    claims = dict(sub="subject", directory_user=value, email="ignored@example.org")
    if verified is not None:
        claims["email_verified"] = verified
    if expected is None:
        with pytest.raises(util.Forbidden):
            oidc._validated_identity(claims)
    else:
        assert oidc._validated_identity(claims).email == expected


def test_email_domain(qcall):
    from sirepo.auth import oidc

    assert oidc._cfg_email_domain("Example.ORG") == "example.org"
    for domain in ("@example.org", "https://example.org", "bad domain", "a@b.org"):
        with pytest.raises(AssertionError):
            oidc._cfg_email_domain(domain)


def test_client_key_validation(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from sirepo.auth import oidc
    import base64
    import datetime

    def _key_and_certificate(bits, start_offset=-1, end_offset=1):
        key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-client")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now + datetime.timedelta(days=start_offset))
            .not_valid_after(now + datetime.timedelta(days=end_offset))
            .sign(key, hashes.SHA256())
        )
        return key, cert

    def _write(path, value):
        path.write_bytes(value)
        return str(path)

    def _key_pem(key):
        return key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

    def _cert_pem(cert):
        return cert.public_bytes(serialization.Encoding.PEM)

    small_key, small_cert = _key_and_certificate(2048)
    key_4096, cert_4096 = _key_and_certificate(4096)
    expired_key, expired_cert = _key_and_certificate(4096, start_offset=-5, end_offset=-1)
    key_file = _write(tmp_path / "key.pem", _key_pem(small_key))
    small_cert_file = _write(tmp_path / "small.crt", _cert_pem(small_cert))
    with pytest.raises(AssertionError, match="at least 4096 bits"):
        oidc._load_client_credentials(key_file, small_cert_file)

    key_4096_file = _write(tmp_path / "large.key", _key_pem(key_4096))
    cert_4096_file = _write(tmp_path / "large.crt", _cert_pem(cert_4096))
    with pytest.raises(AssertionError, match="does not match"):
        oidc._load_client_credentials(key_4096_file, small_cert_file)

    expired_key_file = _write(tmp_path / "expired.key", _key_pem(expired_key))
    expired_cert_file = _write(tmp_path / "expired.crt", _cert_pem(expired_cert))
    with pytest.raises(AssertionError, match="expired or not yet valid"):
        oidc._load_client_credentials(expired_key_file, expired_cert_file)

    loaded_key, thumbprint = oidc._load_client_credentials(key_4096_file, cert_4096_file)
    assert loaded_key is not None
    expected_thumbprint = (
        base64.urlsafe_b64encode(cert_4096.fingerprint(hashes.SHA256()))
        .rstrip(b"=")
        .decode("ascii")
    )
    assert thumbprint == expected_thumbprint


@pytest.mark.parametrize(
    "changes,message",
    [
        (dict(scopes=("email", "profile")), "scopes must include openid"),
        (dict(email_claim=None), "email_claim must not be empty"),
        (
            dict(email_domain="example.org", require_verified_email=True),
            "email_domain requires require_verified_email=false",
        ),
        (
            dict(
                token_endpoint_auth_method="private_key_jwt",
                client_secret="unexpected",
                client_key_file="key.pem",
                client_cert_file="cert.pem",
            ),
            "client_secret must be unset",
        ),
        (
            dict(
                token_endpoint_auth_method="private_key_jwt",
                client_secret=None,
                client_key_file="key.pem",
                client_cert_file=None,
            ),
            "client_key_file and client_cert_file are required",
        ),
        (
            dict(
                token_endpoint_auth_method="private_key_jwt",
                client_secret=None,
                client_key_file="/dev/null",
                client_cert_file="/dev/null",
            ),
            "unreadable or invalid",
        ),
        (
            dict(
                token_endpoint_auth_method="client_secret_basic",
                client_secret=None,
            ),
            "client_secret is required",
        ),
        (
            dict(
                token_endpoint_auth_method="private_key_jwt",
                client_secret=None,
                client_key_file="key.pem",
                client_cert_file="cert.pem",
                client_assertion_alg="RS256",
            ),
            "invalid OIDC client_assertion_alg",
        ),
        (
            dict(
                token_endpoint_auth_method="client_secret_basic",
                client_assertion_alg="RS256",
            ),
            "invalid OIDC client_assertion_alg",
        ),
    ],
)
def test_invalid_identity_config(qcall, monkeypatch, changes, message):
    from sirepo.auth import oidc

    cfg = oidc._cfg.copy()
    cfg.update(changes)
    monkeypatch.setattr(oidc, "_cfg", cfg)
    monkeypatch.setattr(oidc.pkconfig, "init", lambda **kwargs: cfg)
    with pytest.raises(AssertionError, match=message):
        oidc.init_apis()


def test_periodic_cleanup(qcall):
    import asyncio
    import datetime
    from sirepo import srtime
    from sirepo.auth import oidc

    m = qcall.auth_db.model("AuthOidcLogin")
    now = srtime.utc_now()
    for state, email, expires in (
        ("expired-auth", None, now - datetime.timedelta(seconds=1)),
        (
            "expired-registration",
            "expired@example.com",
            now - datetime.timedelta(seconds=1),
        ),
        ("live-auth", None, now + datetime.timedelta(minutes=5)),
        ("live-registration", "live@example.com", now + datetime.timedelta(minutes=5)),
    ):
        m.new(
            state=state,
            email=email,
            expires=expires,
            nonce=None if email else "nonce",
            verifier=None if email else "verifier",
            issuer="https://idp.example" if email else None,
            subject="subject" if email else None,
            simulation_type="myapp",
        ).save()
    qcall.auth_db.commit()
    asyncio.run(oidc._cleanup(None))
    for state in ("expired-auth", "expired-registration"):
        assert (
            qcall.auth_db.model("AuthOidcLogin").unchecked_search_by(state=state)
            is None
        )
    for state in ("live-auth", "live-registration"):
        assert qcall.auth_db.model("AuthOidcLogin").unchecked_search_by(state=state)


def _login(qcall, subject, email):
    from sirepo import util
    from sirepo.auth import oidc

    identity = oidc._validated_identity(
        {"sub": subject, "email": email, "email_verified": True}
    )
    user, binding = oidc._identity_user(qcall, identity)
    with pytest.raises(util.Redirect):
        oidc._login(qcall, user, binding, "myapp")
    return qcall.auth.logged_in_user()
