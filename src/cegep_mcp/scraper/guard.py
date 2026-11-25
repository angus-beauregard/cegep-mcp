"""Default-deny network policy; service dispatcher links require exact approval."""

import asyncio
from html import escape
from urllib.parse import parse_qs, urljoin, urlsplit

# Product-wide web part ids (the same for every college) for the two read-only home panels.
NEWS_PART = "00000000-0000-0000-0003-000000000007"
WHATS_NEW_PART = "00000000-0000-0000-0003-000000000008"


COMPOSER = "/webapplication/module.mioe/commun/composer/"
PICKER = "/webapplication/commun.selectionindividu/"
SEND_GET = frozenset(
    {
        COMPOSER + "nouveaumessage.ashx",
        COMPOSER + "nouveaumessage2.aspx",
        COMPOSER + "sauvegardebrouillon.aspx",
        "/webapplication/authentification/acces/omnivox/commun.selectionindividu",
        PICKER + "login.aspx",
        PICKER + "prive/",
        PICKER + "prive/selectionindividu.asmx/js",
    }
)
SEND_JSON_POST = frozenset(
    PICKER + "prive/selectionindividu.asmx/" + name
    for name in (
        "getlisteitemsselectionnes",
        "lancerrecherche",
        "ajouteritemselectionne",
        "sauvegarder",
    )
)
COMPOSER_FORM = COMPOSER + "nouveaumessage2.aspx"
PREPARE_TARGET = "ctl00$cntFormulaire$btnHiddenPostback"
SEND_TARGET = "ctl00$cntFormulaire$btnSend"


class ReadOnlyGuard:
    def __init__(self, hosts: set[str], max_requests: int = 300, local_origin: str | None = None):
        self.hosts = hosts
        self.local_origin = local_origin
        self.needs_login = False
        self.blocked_paths: set[str] = set()
        self.redirects: dict[str, str] = {}
        self.max_requests = max_requests
        self.requests = 0
        self.approved: set[str] = set()
        self.blocked = 0
        self.send_armed = False
        self.final_sends_left = 0
        self._fetching = asyncio.Semaphore(2)

    def allowed_origin(self, url: str) -> bool:
        u = urlsplit(url)
        if self.local_origin and f"{u.scheme}://{u.netloc}" == self.local_origin:
            return u.hostname in ("127.0.0.1", "localhost", "::1")
        return u.scheme == "https" and u.hostname in self.hosts and u.port in (None, 443)

    def approve_read(self, url: str) -> None:
        parsed = urlsplit(url)
        if not self.allowed_origin(url):
            raise ValueError("Read target outside configured portal")
        if any(word in parsed.path.lower() for word in self.PROHIBITED):
            raise ValueError("Write target is prohibited")
        self.approved.add(url)

    PROHIBITED = (
        "composer",
        "supprim",
        "delete",
        "envoyer",
        "send",
        "register",
        "paiement",
        "logout",
        "ajout",
        "modif",
    )

    def bootstrap_hop(self, url: str) -> bool:
        """Léa session bootstrap, valid only as a redirect target of an approved navigation.

        /cvir/Service.aspx multiplexes read and write actions through Info, so it is
        accepted here only without Info; InitialiseLea.ovx only sets up the session."""
        parsed = urlsplit(url)
        path = parsed.path.lower()
        if not self.allowed_origin(url) or any(word in path for word in self.PROHIBITED):
            return False
        if path == "/cvir/initialiselea.ovx":
            return True
        return path == "/cvir/service.aspx" and "Info" not in parse_qs(parsed.query)

    PAGER_TARGET = "ctl00$cntFormulaire$btnChangerPage"

    def pagination_post(self, url: str, post_data: str | None) -> bool:
        """The only POST ever allowed: a MIO list changing page (no delete/search/sort)."""
        u = urlsplit(url)
        if not self.allowed_origin(url) or not post_data:
            return False
        if not u.path.lower().endswith("/commun/message/mioliste.aspx"):
            return False
        form = parse_qs(post_data, keep_blank_values=True)
        return (
            form.get("__EVENTTARGET") == [self.PAGER_TARGET]
            and all(a.isdigit() for a in form.get("__EVENTARGUMENT", ["x"]))
            and form.get("__EVENTARGUMENT", [""])[0] != ""
            and form.get("ctl00$cntFormulaire$hidIDDeleteID", [""]) == [""]
        )

    def arm_send(self) -> None:
        """Allow the compose-and-pick-recipient requests for ONE approved message. The final
        Send postback stays blocked until allow_final_send() is called, and only works once."""
        self.send_armed, self.final_sends_left = True, 0

    def allow_final_send(self) -> None:
        self.final_sends_left = 1

    def disarm_send(self) -> None:
        self.send_armed, self.final_sends_left = False, 0

    def _send_permits(self, url: str, method: str, post_data: str | None) -> bool:
        path = urlsplit(url).path.lower()
        if not self.allowed_origin(url):
            return False
        if method == "GET":
            return path in SEND_GET
        if method != "POST":
            return False
        if path in SEND_JSON_POST:
            return True
        if path == COMPOSER_FORM:
            target = parse_qs(post_data or "", keep_blank_values=True).get("__EVENTTARGET", [""])[0]
            if target == PREPARE_TARGET:
                return True
            return target == SEND_TARGET and self.final_sends_left > 0
        return False

    def permits(
        self, url: str, method: str, resource_type: str, post_data: str | None = None
    ) -> bool:
        u = urlsplit(url)
        if self.send_armed and (
            self._send_permits(url, method, post_data)
            or resource_type in ("image", "stylesheet", "font", "script")
            and self.allowed_origin(url)
            and self._static_ok(u.path)
        ):
            return True
        if method == "POST":
            return self.pagination_post(url, post_data)
        if not self.allowed_origin(url) or method != "GET":
            return False
        if any(word in u.path.lower() for word in self.PROHIBITED):
            return False
        if resource_type in ("image", "stylesheet", "font", "script"):
            return u.path.lower().endswith(
                (
                    ".js",
                    ".css",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".gif",
                    ".svg",
                    ".ico",
                    ".woff",
                    ".woff2",
                    ".ttf",
                    ".webp",
                    ".axd",
                )
            )
        if url in self.approved:
            return True
        path = u.path.lower()
        fixed = (
            "/webapplication/authentification/acces/mio/",
            "/webapplication/authentification/authentification/loginauthentification",
            "/intr/",
            "/cvir/doce/default.aspx",
            "/cvir/ddle/listedocuments.aspx",
            "/cvir/ddle/visualisedocument.aspx",
            "/cvir/ddle/visualisevideo.aspx",
            "/cvir/note/listeevalcvir.ovx",
            "/cvir/dtrv/listetravauxetu.aspx",
            "/cvir/dtrv/depottravail.aspx",
        )
        mio = "/webapplication/module.mioe/"
        if path in fixed:
            return True
        if path.startswith(mio) and path[len(mio) :] in (
            "default.aspx",
            "commun/layout/menubarreoutils.aspx",
            "commun/layout/menuprincipal2.aspx",
            "commun/message/miolistedetailframeset.aspx",
            "commun/message/mioliste.aspx",
            "commun/message/miodetail.aspx",
            "login.aspx",
        ):
            return True
        if path == "/intr/module/servicesexterne/redirigemio.ashx":
            return True
        if path.endswith("/commun/message/readattachement.ashx"):
            return {"IdMessage", "IdAttachement"} <= set(parse_qs(u.query))
        query = parse_qs(u.query)
        if path == "/intr/webpart.ajax":
            return query.get("IdWebPart") == [WHATS_NEW_PART]
        if path == "/intr/webpart.gestion":
            return query.get("IdWebPart") == [NEWS_PART] and query.get("mode") == ["one"]
        if path == "/intr/ui/webparts/siteintra_actualites/webpart_2_liste.aspx":
            return True
        if path == "/cvir/clre/default.aspx":
            return query.get("cal") == ["classe"] and "mode" in query
        if path == "/intr/module/servicesexterne/skytech.aspx":
            return parse_qs(u.query).get("IdService") == ["CVIE"]
        return False

    @staticmethod
    def _static_ok(path: str) -> bool:
        return path.lower().endswith(
            (
                ".js",
                ".css",
                ".png",
                ".jpg",
                ".jpeg",
                ".gif",
                ".svg",
                ".ico",
                ".woff",
                ".woff2",
                ".ttf",
                ".webp",
                ".axd",
            )
        )

    async def route(self, route) -> None:
        request = route.request
        if not self.permits(request.url, request.method, request.resource_type, request.post_data):
            self.blocked += 1
            path = urlsplit(request.url).path
            if (
                "/login/" in path.lower()
                or "/mfa/" in path.lower()
                or path.lower() == "/intr/login.aspx"
            ):
                self.needs_login = True
                path = "/login/[redacted]"
            self.blocked_paths.add(path)
            await route.abort()
            return
        if (
            self.send_armed
            and request.method == "POST"
            and SEND_TARGET in (request.post_data or "").replace("%24", "$")
        ):
            self.final_sends_left = 0  # the one allowed Send is spent as it goes out
        if request.resource_type not in ("image", "stylesheet", "font", "script"):
            self.requests += 1
            if self.requests > self.max_requests:
                await route.abort()
                return
        # Playwright only routes the first hop of an HTTP redirect chain.
        # Fetch without redirects, then turn approved document redirects into
        # new navigations so every hop passes this policy before it is sent.
        async with self._fetching:
            response = await route.fetch(max_redirects=0, timeout=30000)
        if response.status in (301, 302, 303, 307, 308):
            target = urljoin(request.url, response.headers.get("location", ""))
            if self.bootstrap_hop(target):
                self.approved.add(target)
            if not self.permits(target, "GET", request.resource_type):
                self.blocked += 1
                if (
                    "/login/" in target.lower()
                    or "/mfa/" in target.lower()
                    or urlsplit(target).path.lower() == "/intr/login.aspx"
                ):
                    self.needs_login = True
                self.blocked_paths.add(
                    urlsplit(target).path if not self.needs_login else "/login/[redacted]"
                )
                await route.abort()
                return
            if request.resource_type == "document":
                self.redirects[request.url] = target
                await route.fulfill(
                    status=200,
                    content_type="text/html",
                    body='<meta http-equiv="refresh" content="0;url='
                    + escape(target, quote=True)
                    + '">',
                )
                return
            # Static redirect chains are bounded and checked independently.
            for _ in range(5):
                response = await route.fetch(url=target, max_redirects=0, timeout=30000)
                if response.status not in (301, 302, 303, 307, 308):
                    break
                target = urljoin(target, response.headers.get("location", ""))
                if not self.permits(target, "GET", request.resource_type):
                    await route.abort()
                    return
            else:
                await route.abort()
                return
        await route.fulfill(response=response)
