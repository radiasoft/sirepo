OpenID Connect authentication
=============================

Use the ``oidc`` authentication method to sign in through an OpenID Connect
provider. Sirepo handles the authorization-code flow directly using Authlib;
a reverse proxy does not need to authenticate users or supply identity headers.
One provider is configured per Sirepo deployment.

Provider setup
--------------

Register Sirepo as a confidential web client with authorization-code support
and PKCE using ``S256``. The authorization response must use query parameters
on a GET callback (not ``form_post``). Register this callback URL, substituting
the public Sirepo origin::

    https://sirepo.example.org/auth-oidc-callback

The provider must support discovery and return a signed ID token containing
``sub`` and the configured email claim. By default, Sirepo requires ``email``
and a boolean ``email_verified=true`` and requests the
``openid email profile`` scopes. Supported ID-token signing algorithms are
RS256, RS384, RS512, ES256, ES384, and ES512.
Email claims must be in the ID token; Sirepo does not call the UserInfo endpoint.

Microsoft Entra ID
~~~~~~~~~~~~~~~~~~

Sirepo supports Entra's ``private_key_jwt`` client authentication. Entra's
standard ID-token claims do not guarantee ``email_verified=true``, which
Sirepo requires by default. Microsoft also warns that the ``email`` claim is
mutable and not guaranteed correct. Do not disable the verified-email check
or select a different account-name claim without defining the deployment's
identity trust policy. Verify the app registration, claim policy, and a real
sign-in before treating a deployment as established.
See Microsoft's `ID token claims reference
<https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference>`_.
An Entra deployment would also need a tenant-specific issuer matching discovery
and tokens, rather than a ``common`` or ``organizations`` issuer.
The claim-mapping and trust settings below support organization-managed
identities without Entra-specific application logic, but the administrator must
confirm the app registration's claims and directory policies.

Sirepo configuration
--------------------

Configure the provider and client credentials::

    SIREPO_AUTH_METHODS=oidc
    SIREPO_AUTH_OIDC_ISSUER=https://idp.example.org
    SIREPO_AUTH_OIDC_CLIENT_ID=sirepo
    SIREPO_AUTH_OIDC_CLIENT_SECRET=<client-secret>
    SIREPO_AUTH_OIDC_REDIRECT_URI=https://sirepo.example.org/auth-oidc-callback

For certificate-based client authentication, omit
``SIREPO_AUTH_OIDC_CLIENT_SECRET`` and set::

    SIREPO_AUTH_OIDC_TOKEN_ENDPOINT_AUTH_METHOD=private_key_jwt
    SIREPO_AUTH_OIDC_CLIENT_KEY_FILE=/etc/sirepo/oidc/client.key
    SIREPO_AUTH_OIDC_CLIENT_CERT_FILE=/etc/sirepo/oidc/client.crt
    SIREPO_AUTH_OIDC_CLIENT_ASSERTION_ALG=PS256

The private key must be an unencrypted RSA PEM key of at least 4096 bits and
must match the PEM certificate. Sirepo checks both files at startup. Restrict
the private key to the Sirepo service account (mode ``0600``); the certificate
may be readable by other users. Entra client assertions use ``PS256``, include
the certificate's SHA-256 thumbprint as ``x5t#S256``, and expire after five
minutes. Rotate by registering the replacement certificate in Entra before
switching the configured key and certificate files, restart Sirepo to load
them, then remove the old certificate after the new one is in use. Never copy
or log the private key.

The issuer must exactly match the provider's discovery metadata, including any
path or trailing slash. Sirepo reads discovery metadata at
``<issuer>/.well-known/openid-configuration``.
The redirect URI must exactly match the registered public callback URL.
Keep client credentials out of source control and logs.

The default token endpoint authentication method is ``client_secret_basic``.
If the provider requires credentials in the request body, set::

    SIREPO_AUTH_OIDC_TOKEN_ENDPOINT_AUTH_METHOD=client_secret_post

Email claim mapping and trust
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``SIREPO_AUTH_OIDC_EMAIL_CLAIM`` selects one exact, top-level ID-token claim
(default ``email``); Sirepo does not try alternate claims automatically.
``SIREPO_AUTH_OIDC_SCOPES`` is a colon-separated list (default
``openid:email:profile``) and must contain ``openid``. Scopes request claims;
the provider must be configured to actually emit the selected claim.

For an organization-managed username claim, an example configuration is::

    SIREPO_AUTH_OIDC_EMAIL_CLAIM=samaccountname
    SIREPO_AUTH_OIDC_EMAIL_DOMAIN=example.org
    SIREPO_AUTH_OIDC_SCOPES=openid:profile:email
    SIREPO_AUTH_OIDC_REQUIRE_VERIFIED_EMAIL=0

The domain is appended only when the selected value contains no ``@``, matching
LDAP's convention. Full email addresses are left unchanged; this setting is
not a domain allowlist. LDAP and OIDC domain settings are independent.
The resulting address is validated and lowercased before account lookup.
Never use an arbitrary subject identifier as a mailbox name.

For an Entra deployment whose administrators control UPN assignment, a typical
mapping is::

    SIREPO_AUTH_OIDC_EMAIL_CLAIM=upn
    SIREPO_AUTH_OIDC_REQUIRE_VERIFIED_EMAIL=0

This is a trust-policy choice, not a guarantee that every account has a
deliverable address. Confirm the tenant's member, guest, and service-account
UPN policies before using it.

``SIREPO_AUTH_OIDC_REQUIRE_VERIFIED_EMAIL`` defaults to true. Set it to false
only when the configured issuer and claim mapping are authoritative for the
resulting addresses. This permits an absent ``email_verified`` claim, not an
explicit false or malformed value. Configuring an email domain requires this
explicit opt-in because a derived address has not been verified by OIDC.
For nonstandard email claims, administrators must also confirm any
``email_verified`` assertion applies to the selected address.

Trusting an issuer's mapping allows it to select existing email-based accounts
and their simulations. Confirm username-to-mailbox correspondence, who can
edit the claim, guest enrollment, and identifier reassignment policies.
Deriving an address does not verify that a mailbox exists or is controlled
by the user.

Provider and callback URLs require HTTPS. HTTP is allowed only for loopback
addresses for local development. When using a reverse proxy, expose the OIDC
routes on the same public origin as the application and preserve Sirepo's
session cookies.

Accounts and access
-------------------

At first OIDC login, Sirepo selects an account by the configured, trusted email
address, matched case-insensitively, and binds the provider's ``(issuer, sub)``
to that account. For later logins, the subject binding selects the account;
the email claim is no longer used as its identifier. If the subject is not
bound and there is no matching registered account, Sirepo holds the trusted
identity in a short-lived pending request and asks the user to enter a display
name. It creates the account and subject binding only when the registration
form is submitted, using the normal login and moderation path.
Existing guest accounts retain their user directory when converted to a new
OIDC account.

Only configure a provider trusted to assert ownership of every mapped address.
Its account enrollment, email verification, and recovery policies
are part of Sirepo's authentication trust boundary: a trusted email can grant
access to an existing account and its simulations.

Sirepo retains its existing email/LDAP account name and does not automatically
change it when the OIDC email claim changes. A previously bound subject can
continue to sign in after an address change, provided the new address does not
identify a different Sirepo account. Reassigning an address cannot transfer a
bound OIDC identity: an unbound subject that presents the same address is
refused while that account remains bound to another subject. Initial linking
still trusts the configured address claim, so confirm its ownership and
reassignment policy before enabling OIDC.

To allow registration without requesting approval, set
``SIREPO_FEATURE_CONFIG_IS_REGISTRATION_MODERATED=0``. With registration
moderation enabled, new users enter their display name and reason for requesting
access on the registration page. Requests use Sirepo's existing moderator
review and approval workflow. Registered OIDC users can also request access to
applications listed in ``SIREPO_FEATURE_CONFIG_MODERATED_SIM_TYPES``.
Existing account roles and simulations are preserved. New accounts receive
standard Sirepo roles, including premium access when payments are disabled.
Moderation governs the requested plan or application role, not account creation:
the account exists before approval. Enabling registration moderation does not
revoke roles granted by the deployment's normal role policy.
Guest simulations are transferred to the OIDC account using the same migration
as other login methods; example simulations are not transferred.

Login and sessions
------------------

With OIDC as the only login method, Sirepo's login page automatically starts
single sign-on. When other methods are enabled, users select
``Sign in with Single Sign-On``. The browser visits
``/auth-oidc-login/<simulation_type>``, signs in at the provider, and returns to
the callback. After login, Sirepo returns to the selected application or its
registration page.

Pending logins expire after ten minutes and can be used only once. Starting
another login in the same browser replaces the previous pending login; finish
the most recently started flow. Missing cookies, denied authorization, expired
requests, or invalid tokens open Sirepo's login-failure page. Start again from
the Sirepo login page.
Server logs distinguish discovery, token exchange, signing-key retrieval,
ID-token validation, and identity/account resolution failures without logging
tokens, authorization codes, credentials, or identity claim values.
A missing configured email claim is identified explicitly in the server log;
the browser still receives the normal generic login-failure page.

Starting OIDC requires a logged-out or guest browser session. Log out explicitly
before switching a registered account. Pending flows are bound to that original
session: changing accounts or guests cancels them, and guest simulations can
only migrate from the guest that started the flow.

Logout cancels both pending authorization and pending registration, including
when the browser is not yet logged in and when a token exchange is in flight.
A canceled callback cannot restore a session using a saved cookie.

Pending requests are marked consumed before token exchange and deleted when the
callback finishes or fails. The row remains during network I/O so another tab
can cancel it. Starting a new login
removes the browser's previous pending request and all expired requests.
Sirepo's existing periodic-task scheduler also removes expired requests at
startup and every hour on the primary server. Expiration is checked on
callback even if cleanup has not run.

Pending registrations expire ten minutes after identity verification and are
bound to the browser's cookie. They are deleted when registration succeeds,
when a new login replaces them, or by the same periodic cleanup. An expired
registration must restart sign-in. If another browser finishes registration
first, the stale form cannot overwrite the account. Sign in again to use
the registered account.

After login, normal Sirepo cookie sessions and permission checks apply to HTTP
and WebSocket requests. Sirepo does not store access, refresh, or ID tokens
after authentication or refresh them in the background.

Sirepo logout ends only the local Sirepo session. It does not end the provider's
SSO session, so signing in again may not require a password. Provider logout
and back-channel logout are not implemented. Similarly, provider-session expiry
does not revoke an existing Sirepo session or close open WebSocket connections.
