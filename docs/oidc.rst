OpenID Connect authentication
=============================

The ``oidc`` authentication method lets users sign in through one OpenID
Connect provider per Sirepo deployment. Sirepo handles authentication
directly, without identity headers from a reverse proxy.

Provider setup
--------------

Register Sirepo as a confidential web client with authorization-code support
and PKCE using ``S256``. The authorization response must use query parameters
on a GET callback (not ``form_post``). Register this callback URL, substituting
the public Sirepo origin::

    https://sirepo.example.org/auth-oidc-callback

Provider and callback URLs require HTTPS, except on ``localhost``,
``127.0.0.1`` and ``::1``. If Sirepo runs behind a reverse proxy, expose
the OIDC routes on the application's public origin and preserve session cookies.

Sirepo strips any trailing slash from the configured issuer when fetching
``<issuer>/.well-known/openid-configuration``. The configured issuer must
still match the discovery document and the ID token ``iss`` claim verbatim,
including any path or trailing slash.

The signed ID token must contain ``sub`` and the configured email claim.
Sirepo accepts RS256, RS384, RS512, ES256, ES384 and ES512 signatures.
It does not call the UserInfo endpoint.

Sirepo configuration
--------------------

Configure the provider and client credentials::

    SIREPO_AUTH_METHODS=oidc
    SIREPO_AUTH_OIDC_ISSUER=https://idp.example.org
    SIREPO_AUTH_OIDC_CLIENT_ID=sirepo
    SIREPO_AUTH_OIDC_CLIENT_SECRET=<client-secret>
    SIREPO_AUTH_OIDC_REDIRECT_URI=https://sirepo.example.org/auth-oidc-callback

The redirect URI must match the registered callback URL. By default, Sirepo
sends client credentials using HTTP Basic authentication
(``client_secret_basic``). For providers that require credentials in the
request body, set::

    SIREPO_AUTH_OIDC_TOKEN_ENDPOINT_AUTH_METHOD=client_secret_post

Certificate authentication
~~~~~~~~~~~~~~~~~~~~~~~~~~

For certificate-based client authentication, omit
``SIREPO_AUTH_OIDC_CLIENT_SECRET`` and set::

    SIREPO_AUTH_OIDC_TOKEN_ENDPOINT_AUTH_METHOD=private_key_jwt
    SIREPO_AUTH_OIDC_CLIENT_KEY_FILE=/etc/sirepo/oidc/client.key
    SIREPO_AUTH_OIDC_CLIENT_CERT_FILE=/etc/sirepo/oidc/client.crt
    SIREPO_AUTH_OIDC_CLIENT_ASSERTION_ALG=PS256

Register the public certificate with the provider. Sirepo loads both PEM
files at startup and checks that the certificate matches the unencrypted
RSA private key (at least 4096 bits). Restrict the private key file to the
Sirepo service account (mode ``0600``). Restart Sirepo after replacing the files.

Client assertions include the certificate's SHA-256 thumbprint
(``x5t#S256``) and expire after five minutes. Supported signing algorithms
are ``PS256`` (default), ``PS384`` and ``PS512``.

Email claim mapping
~~~~~~~~~~~~~~~~~~~

``SIREPO_AUTH_OIDC_EMAIL_CLAIM`` names the top-level ID-token claim to use
as the account address (default ``email``). Sirepo does not fall back to
other claims. ``SIREPO_AUTH_OIDC_SCOPES`` is a colon-separated list of
requested scopes (default ``openid:email:profile``) and must include ``openid``.

By default, Sirepo requires the boolean claim ``email_verified=true``.
Setting ``SIREPO_AUTH_OIDC_REQUIRE_VERIFIED_EMAIL=0`` allows the claim to
be absent. Sirepo still rejects an explicit false or a non-boolean value.
This setting is required whenever ``SIREPO_AUTH_OIDC_EMAIL_DOMAIN`` is set.

For example, to map ``samaccountname=jsmith`` to ``jsmith@example.org``::

    SIREPO_AUTH_OIDC_EMAIL_CLAIM=samaccountname
    SIREPO_AUTH_OIDC_EMAIL_DOMAIN=example.org
    SIREPO_AUTH_OIDC_REQUIRE_VERIFIED_EMAIL=0

Sirepo appends the domain only if the value contains no ``@``. A full
address can belong to any domain. Sirepo validates and lowercases the
result before looking up the account.

Microsoft Entra ID
~~~~~~~~~~~~~~~~~~

Use a tenant-specific issuer rather than ``common`` or ``organizations``.
For certificate authentication, use ``private_key_jwt`` with ``PS256``.

Entra's ``email`` claim can change, and its ID tokens may omit
``email_verified``. If the tenant assigns user principal names (UPNs)
that match Sirepo account addresses, configure the app registration to
include ``upn`` in the ID token and set::

    SIREPO_AUTH_OIDC_EMAIL_CLAIM=upn
    SIREPO_AUTH_OIDC_REQUIRE_VERIFIED_EMAIL=0

A UPN is not necessarily a deliverable email address. Sirepo uses the
account address for moderation notices. See Microsoft's `ID token claims
reference <https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference>`_.

Accounts and access
-------------------

On first sign-in, Sirepo matches the mapped address to an existing email
or LDAP account, ignoring case. A match grants access to that account's
roles and simulations without a separate email confirmation. This also
applies to addresses derived from usernames and UPNs.

Sirepo links each account to one ``(issuer, sub)`` pair. Later sign-ins
use that pair, not the email address. If the address changes, Sirepo keeps
the original account name. Sign-in fails if the new address belongs to a
different account or if another subject tries to use an already linked account.

New users enter a display name. Sirepo creates the account and links the
identity when the user submits the registration form. Guests who register
a new account keep their user directory. When guests sign in to an existing
account, Sirepo transfers their non-example simulations to that account.

To allow registration without requesting approval, set
``SIREPO_FEATURE_CONFIG_IS_REGISTRATION_MODERATED=0``. With registration
moderation enabled, new users enter their display name and reason for requesting
access on the registration page. Requests use Sirepo's existing moderator
review and approval workflow. Registered OIDC users can also request access to
applications listed in ``SIREPO_FEATURE_CONFIG_MODERATED_SIM_TYPES``.
Moderation applies to the requested plan or application role. The account
exists before approval and receives the deployment's standard roles,
including premium access when payments are disabled.

Login and sessions
------------------

With OIDC as the only login method, Sirepo's login page automatically starts
single sign-on. When other methods are enabled, users select
``Sign in with Single Sign-On``. The browser visits
``/auth-oidc-login/<simulation_type>``, signs in at the provider, and returns to
the callback. After login, Sirepo returns to the selected application or its
registration page.

Only guests and signed-out users can start OIDC sign-in. Each sign-in
request is valid once, for ten minutes, in the browser that started it.
After identity verification, new users have ten minutes to submit the
registration form. Signing out, switching accounts or starting a new sign-in
cancels any pending request or registration in that browser.

If a request expires or another browser completes registration first,
restart sign-in. The login-failure page shows a generic error. The server
log identifies the failed step, including a missing email claim.

After login, normal Sirepo cookie sessions and permission checks apply to HTTP
and WebSocket requests. Sirepo does not store access, refresh, or ID tokens
after authentication or refresh them in the background.

Sirepo logout ends only the local Sirepo session. It does not end the provider's
SSO session, so signing in again may not require a password. Provider logout
and back-channel logout are not implemented. Similarly, provider-session expiry
does not revoke an existing Sirepo session or close open WebSocket connections.
