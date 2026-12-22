import hmac
from dataclasses import replace

from aiohttp import web

from app.core.config import Config
from app.core.identity import Identity
from app.db.sessions_repo import SessionsRepository
from app.db.users_repo import User, UsersRepository

AUTH_HEADER = "X-Platform-Auth"

SESSION_COOKIE = "platform_session"

DAY_SECONDS = 86400
_RESOLVED_USER = web.RequestKey("resolved_user", User | None)


def verify_access(request: web.Request) -> web.Response | None:
    """Reject requests that do not carry the shared secret.

    The web interface is exposed through a reverse proxy that terminates TLS.
    This check guarantees that only the proxy, which holds the secret, can reach
    the application. Without it, anything able to reach the port could issue
    commands.

    It is a transport check and not an account check: it proves the request
    travelled through the proxy, not who the user is. Identifying the user is
    the job of resolve_identity below.
    """
    if not Config.WEB_ACCESS_TOKEN:
        return None

    provided = request.headers.get(AUTH_HEADER, "")
    expected = Config.WEB_ACCESS_TOKEN

    if not hmac.compare_digest(provided, expected):
        return web.json_response({"error": "Unauthorized"}, status=401)

    return None


async def preload_user(request: web.Request, sessions: SessionsRepository) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token and _RESOLVED_USER not in request and sessions.database.session_pool:
        found = await sessions.lookup_user(token)
        request[_RESOLVED_USER] = _session_user(request, *found) if found else None


def resolve_user(
    request: web.Request,
    users: UsersRepository,
    sessions: SessionsRepository,
) -> User | None:
    """The account behind the session cookie, if the session is worth anything.

    The one place a request becomes a user. `resolve_identity` is this plus a
    projection, so the two cannot disagree about what counts as a live
    session — and a check that "is this account active" exists in exactly one
    place, rather than in each thing that later needs to ask.
    """
    if request.method != "GET" or request.path == "/api/events":
        return _lookup_user(request, users, sessions)
    if _RESOLVED_USER not in request:
        request[_RESOLVED_USER] = _lookup_user(request, users, sessions)
    return request[_RESOLVED_USER]


def _lookup_user(request, users, sessions) -> User | None:
    token = request.cookies.get(SESSION_COOKIE, "")

    if not token:
        return None

    found = sessions.lookup(token)

    if found is None:
        return None

    user_id, passkey = found
    return _session_user(request, users.get_by_id(user_id), passkey)


def _session_user(request, user: User | None, passkey: bool) -> User | None:
    if user is None or not user.is_active:
        return None

    request["passkey"] = passkey
    request["account_admin"] = user.is_admin

    if user.is_admin and not passkey:
        return replace(user, is_admin=False)

    return user


def resolve_identity(
    request: web.Request,
    users: UsersRepository,
    sessions: SessionsRepository,
) -> Identity | None:
    """Return the identity behind the session cookie, if it is valid.

    The projection of `resolve_user`, and the single place the rest of the
    application learns who is asking: every plugin and repository receives the
    identity that comes out of here, which is why per-user accounts needed no
    change in any of them.
    """
    user = resolve_user(request, users, sessions)

    if user is None:
        return None

    return users.identity_for(user)


def set_session_cookie(response: web.Response, token: str) -> None:
    """Attach a fresh session to a response.

    HttpOnly keeps the token away from scripts, SameSite=Lax blocks cross-site
    submissions of the login and logout forms, and Secure stops the cookie from
    ever travelling in clear text.
    """
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=Config.SESSION_TTL_DAYS * DAY_SECONDS,
        path="/",
        httponly=True,
        samesite="lax",
        secure=Config.SESSION_COOKIE_SECURE,
    )


def clear_session_cookie(response: web.Response) -> None:
    response.del_cookie(SESSION_COOKIE, path="/")
