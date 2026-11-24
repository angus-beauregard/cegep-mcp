"""Default-deny network policy; service dispatcher links require exact approval."""

import asyncio
from html import escape
from urllib.parse import parse_qs, urljoin, urlsplit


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
        if any(
            word in parsed.path.lower()
            for word in (
                "composer",
                "supprim",
                "delete",
                "envoyer",
                "send",
                "register",
                "paiement",
                "logout",
            )
        ):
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

    def permits(self, url: str, method: str, resource_type: str) -> bool:
        u = urlsplit(url)
        if not self.allowed_origin(url) or method != "GET":
            return False
        if any(
            word in u.path.lower()
            for word in (
                "composer",
                "supprim",
                "delete",
                "envoyer",
                "send",
                "register",
                "paiement",
                "logout",
            )
        ):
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
            "/cvir/ddle/visualisedocument.aspx",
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
        if path == "/intr/module/servicesexterne/skytech.aspx":
            return parse_qs(u.query).get("IdService") == ["CVIE"]
        return False

    async def route(self, route) -> None:
        request = route.request
        if not self.permits(request.url, request.method, request.resource_type):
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
