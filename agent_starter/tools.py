"""Tools: the hands of the agent.

A tool is three things: a name, a JSON schema that tells the model what
arguments it takes, and a plain Python function that does the work.

Add your own in one block:

    @registry.tool("convert_currency", "Convert an amount between currencies",
                   {"type": "object",
                    "properties": {"amount": {"type": "number"},
                                   "from": {"type": "string"},
                                   "to": {"type": "string"}},
                    "required": ["amount", "from", "to"]})
    def convert_currency(amount: float, from_: str, to: str) -> str:
        ...
"""

from __future__ import annotations

import ast
import datetime as dt
import ipaddress
import operator
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DATA_DIR = (Path(__file__).resolve().parent.parent / "data").resolve()


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., str]

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    # -- registration ---------------------------------------------------
    def add(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def tool(self, name: str, description: str, parameters: dict[str, Any]):
        """Decorator form of `add`."""

        def decorator(func: Callable[..., str]) -> Callable[..., str]:
            self.add(Tool(name, description, parameters, func))
            return func

        return decorator

    # -- reading --------------------------------------------------------
    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    # -- running --------------------------------------------------------
    def run(self, name: str, arguments: dict[str, Any]) -> str:
        if name not in self._tools:
            return f"ERROR: unknown tool {name!r}. Available: {', '.join(self.names())}"
        try:
            result = self._tools[name].func(**arguments)
        except TypeError as exc:
            return f"ERROR: bad arguments for {name}: {exc}"
        except Exception as exc:  # the model gets to see the error and try again
            return f"ERROR: {type(exc).__name__}: {exc}"
        return result if isinstance(result, str) else str(result)


# ---------------------------------------------------------------- tools ---

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def safe_eval(expression: str) -> float:
    """Evaluate arithmetic without eval(): numbers, + - * / // % ** and parentheses."""

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 64:
                raise ValueError("exponent too large")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](walk(node.operand))
        raise ValueError(f"not allowed in an expression: {type(node).__name__}")

    return walk(ast.parse(expression, mode="eval"))


# ---------------------------------------------------------------- web fetch ---

MAX_FETCH_BYTES = 1_000_000
FETCH_TIMEOUT = 10
MAX_REDIRECTS = 5
FETCH_USER_AGENT = "ai-agent-starter/0.1 (+https://github.com/sara-assistant-eg/ai-agent-starter)"

BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


def blocked_url_reason(url: str) -> str | None:
    """Why this URL must not be fetched, or None when it is safe to try.

    The host name is resolved and every returned address is checked, so a name
    that points at 127.0.0.1 or 10.0.0.5 is refused just like the bare IP.
    """
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        return f"only http and https URLs are allowed, not {parts.scheme or 'that scheme'!r}"
    host = parts.hostname or ""
    if not host:
        return "that URL has no host"
    lowered = host.lower().rstrip(".")
    if lowered == "localhost" or lowered.endswith(".localhost") or lowered.endswith(".internal"):
        return f"{host} is a local host name"
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return "that URL has an invalid port"
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return f"could not resolve {host}"
    for info in infos:
        address = str(info[4][0]).split("%")[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return f"{host} resolved to an address we cannot check ({address})"
        for network in BLOCKED_NETWORKS:
            if network.version == ip.version and ip in network:
                return f"{host} resolves to {address}, a private or reserved address"
    return None


class _TextOnly(HTMLParser):
    """Collect the visible text of a page and drop markup, menus and boilerplate.

    Navigation, headers, footers, forms and scripts are skipped outright, and
    when the page has a <main> or <article> block that block wins, so a fetch
    opens on the content instead of the site's menu.
    """

    SKIP = {
        "script", "style", "noscript", "template", "svg", "head", "nav", "header",
        "footer", "aside", "form", "button", "select", "label", "iframe", "menu",
    }
    BREAK = {
        "p", "div", "br", "li", "tr", "td", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "table", "ul", "ol",
    }
    MAIN = {"main", "article"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.main_parts: list[str] = []
        self._skip = 0
        self._main = 0
        self._main_seen = False

    def _push(self, text: str) -> None:
        self.parts.append(text)
        if self._main:
            self.main_parts.append(text)

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in self.MAIN and not self._main_seen:
            self._main_seen = True
            self._main = 1
        elif tag in self.BREAK:
            self._push(" ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag in self.MAIN and self._main:
            self._main = 0
        elif tag in self.BREAK:
            self._push(" ")

    def handle_data(self, data):
        if self._skip:
            return
        self._push(data)

    def text(self) -> str:
        main = " ".join("".join(self.main_parts).split())
        if len(main) >= 80:
            return main
        return " ".join("".join(self.parts).split())


def html_to_text(html: str) -> str:
    """Turn a page's HTML into one collapsed block of readable text."""
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return parser.text()


_META_IMAGE = re.compile(
    r"""<meta[^>]+(?:property|name)\s*=\s*["'](?:og:image(?::url|:secure_url)?|twitter:image(?::src)?)["'][^>]*>""",
    re.IGNORECASE,
)
_CONTENT_ATTR = re.compile(r"""content\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_SRC_ATTR = re.compile(r"""\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_DIM_ATTR = re.compile(r"""\b(width|height)\s*=\s*["']?(\d+)""", re.IGNORECASE)
MAX_IMAGE_BYTES = 5_000_000


def _best_img_tag(html: str) -> str | None:
    """The largest sensible <img> on the page, ignoring logos, icons and svg."""
    best: tuple[int, str] | None = None
    for tag in _IMG_TAG.findall(html):
        match = _SRC_ATTR.search(tag)
        if not match:
            continue
        src = match.group(1).strip()
        lowered = src.lower()
        if lowered.startswith(("data:", "blob:")) or lowered.endswith(".svg") or "logo" in lowered:
            continue
        dims = {name.lower(): int(value) for name, value in _DIM_ATTR.findall(tag)}
        width, height = dims.get("width", 0), dims.get("height", 0)
        if width and height and (width < 200 or height < 200):
            continue
        score = width * height if width and height else 1
        if best is None or score > best[0]:
            best = (score, src)
    return best[1] if best else None


def page_image(url: str) -> str:
    """Find the page's main image and return "IMAGE: <https url>", or a short ERROR.

    Order: og:image, then twitter:image, then the largest reasonable <img>.
    Only https images that are small enough to load in a chat are returned.
    """
    import requests

    current = (url or "").strip()
    if not current:
        return "ERROR: give me a URL to look at."
    if "://" not in current:
        current = "https://" + current
    headers = {"User-Agent": FETCH_USER_AGENT, "Accept": "text/html,*/*;q=0.8"}
    html = ""
    final_url = current
    for _hop in range(MAX_REDIRECTS + 1):
        reason = blocked_url_reason(current)
        if reason:
            return f"ERROR: refusing to look at {current}: {reason}."
        try:
            response = requests.get(current, headers=headers, timeout=FETCH_TIMEOUT, allow_redirects=False, stream=True)
        except requests.Timeout:
            return f"ERROR: {current} did not answer within {FETCH_TIMEOUT} seconds."
        except requests.RequestException as exc:
            return f"ERROR: could not reach {current} ({type(exc).__name__})."
        try:
            status = response.status_code
            location = response.headers.get("location") or ""
            body = bytearray()
            if status == 200:
                for chunk in response.iter_content(32768):
                    body.extend(chunk)
                    if len(body) >= 300_000:
                        break
        finally:
            response.close()
        if status in {301, 302, 303, 307, 308} and location:
            current = urljoin(current, location)
            continue
        if status != 200:
            return f"ERROR: {current} returned HTTP {status}."
        final_url = current
        html = bytes(body).decode("utf-8", "replace")
        break
    else:
        return "ERROR: too many redirects."

    candidate = None
    for tag in _META_IMAGE.findall(html):
        match = _CONTENT_ATTR.search(tag)
        if match and match.group(1).strip():
            candidate = match.group(1).strip()
            break
    if not candidate:
        candidate = _best_img_tag(html)
    if not candidate:
        return f"ERROR: {final_url} has no usable image."

    absolute = urljoin(final_url, candidate)
    parts = urlsplit(absolute)
    if parts.scheme == "http":
        absolute = "https://" + absolute[len("http://") :]
        parts = urlsplit(absolute)
    if parts.scheme != "https":
        return f"ERROR: {final_url} has no https image."
    if blocked_url_reason(absolute):
        return f"ERROR: {final_url} points at an image we will not load."

    try:
        head = requests.head(absolute, headers={"User-Agent": FETCH_USER_AGENT}, timeout=6, allow_redirects=True)
        kind = (head.headers.get("content-type") or "").lower()
        size = int(head.headers.get("content-length") or 0)
        if kind and not kind.startswith("image/"):
            return f"ERROR: {final_url} main image is not an image ({kind.split(';')[0]})."
        if size and size > MAX_IMAGE_BYTES:
            return f"ERROR: {final_url} main image is too large to show ({size // 1024} KB)."
    except (requests.RequestException, ValueError):
        pass

    return f"IMAGE: {absolute}"


SEARCH_HOSTS = (
    "google.com",
    "www.google.com",
    "bing.com",
    "www.bing.com",
    "duckduckgo.com",
    "html.duckduckgo.com",
    "search.yahoo.com",
    "yandex.com",
)


BLOCK_MARKERS = (
    "just a moment",
    "checking your browser",
    "attention required",
    "enable javascript",
    "verify you are human",
    "access denied",
    "403 forbidden",
    "are you a robot",
    "unusual traffic",
    "captcha",
)


def _looks_blocked(text: str) -> bool:
    """A short page that is really a bot check, not content."""
    lowered = text.lower()
    if len(lowered) > 600:
        return False
    return any(marker in lowered for marker in BLOCK_MARKERS)


def is_search_url(url: str) -> bool:
    """True for a search-engine results URL: there is no search tool behind it."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host not in SEARCH_HOSTS:
        return False
    return bool(parts.query) or "/search" in (parts.path or "")


def fetch_url(url: str, max_chars: int = 4000) -> str:
    """Fetch a public page and return its readable text plus the final URL.

    Every hop is checked before it is requested, so a redirect cannot walk the
    agent into a private network. Failures come back as a short ERROR string.
    """
    import requests

    current = (url or "").strip()
    if not current:
        return "ERROR: give me a URL to fetch."
    if "://" not in current:
        current = "https://" + current
    if is_search_url(current):
        return (
            f"ERROR: {current} is a search-engine URL. I have no search tool, so this is not a "
            "search: fetch a real page (a company site, a wikipedia article) or say what I could not find."
        )

    headers = {
        "User-Agent": FETCH_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
    }

    for _hop in range(MAX_REDIRECTS + 1):
        reason = blocked_url_reason(current)
        if reason:
            return f"ERROR: refusing to fetch {current}: {reason}."

        try:
            response = requests.get(
                current,
                headers=headers,
                timeout=FETCH_TIMEOUT,
                allow_redirects=False,
                stream=True,
            )
        except requests.Timeout:
            return f"ERROR: {current} did not answer within {FETCH_TIMEOUT} seconds."
        except requests.RequestException as exc:
            return f"ERROR: could not fetch {current} ({type(exc).__name__})."

        try:
            status = response.status_code
            location = response.headers.get("location") or ""
            content_type = response.headers.get("content-type") or ""
            body = bytearray()
            if status == 200:
                for chunk in response.iter_content(65536):
                    body.extend(chunk)
                    if len(body) >= MAX_FETCH_BYTES:
                        break
        finally:
            response.close()

        if status in {301, 302, 303, 307, 308} and location:
            current = urljoin(current, location)
            continue
        if status in {401, 403, 429}:
            return (
                f"ERROR: {current} refused the request (HTTP {status}). The site is blocking "
                "automated access, so I could not read it."
            )
        if status == 404:
            return f"ERROR: {current} does not exist (HTTP 404)."
        if status != 200:
            return f"ERROR: {current} returned HTTP {status}."

        text = bytes(body[:MAX_FETCH_BYTES]).decode("utf-8", "replace")
        if "html" in content_type.lower() or "<html" in text[:2000].lower():
            text = html_to_text(text)
        else:
            text = " ".join(text.split())
        if not text.strip():
            raw_html = bytes(body[:MAX_FETCH_BYTES]).decode("utf-8", "replace")
            match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.S | re.I)
            title = " ".join(match.group(1).split())[:120] if match else ""
            suffix = f" Its HTML title is «{title}»." if title else ""
            return (
                f"ERROR: {current} returned no readable text: the page is built by JavaScript.{suffix} "
                "Try a server-rendered page about the same thing (a GitHub profile, Wikipedia, a company page)."
            )
        if _looks_blocked(text):
            return (
                f"ERROR: {current} came back as a bot check or a block page, so there was nothing "
                "to read. I could not get the page."
            )

        trimmed = text[:max_chars]
        suffix = "\n… [truncated]" if len(text) > max_chars else ""
        return f"{trimmed}{suffix}\n\nFinal URL: {current}"

    return "ERROR: too many redirects."


WIKI_STOPWORDS = {
    "مين", "من", "هو", "هي", "اللي", "الذي", "التي", "عن", "في", "على", "كتب", "كتاب",
    "رواية", "فيلم", "مسلسل", "قصة", "مؤلف", "كاتب", "صاحب", "صاحبة", "ايه", "إيه",
    "what", "who", "the", "of", "a", "an", "book", "novel", "written", "by",
}


def _wiki_tokens(text: str) -> set[str]:
    import re
    import unicodedata

    clean = unicodedata.normalize("NFKD", text or "")
    clean = re.sub(r"[\u064b-\u065f\u0670\u06d6-\u06ed]", "", clean)  # Arabic diacritics
    clean = re.sub(r"\([^)]*\)", " ", clean)                             # drop "(رواية)" style qualifiers
    clean = re.sub(r"[\u060c\u061b\u061f\u066a-\u066d\u06d4]", " ", clean)  # ؟ ، ؛ ٪
    clean = re.sub(r"[^\w\s\u0600-\u06ff]", " ", clean).lower()
    words = set()
    for word in clean.split():
        if len(word) <= 1:
            continue
        if word.startswith("و") and len(word) > 3:  # وتناسب -> تناسب
            word = word[1:]
        words.add(word)
        if word.startswith("ال") and len(word) > 4:  # الحوسبة -> حوسبة
            words.add(word[2:])
    return {w for w in words if w not in WIKI_STOPWORDS}


DIFFERENT_SUBJECT_WORDS = {"تلك", "ذلك", "هذا", "هذه", "أخرى", "اخرى", "آخر", "اخر", "غير"}
WORK_ADJECTIVES = {
    "الماضية", "الاخيرة", "الأخيرة", "الكبرى", "الصغرى", "الجديدة", "القديمة", "الاولى",
    "الأولى", "الثانية", "الثالثة", "الطويلة", "القصيرة", "الاخرى", "الأخرى", "العظيمة",
}
GENERIC_TITLE_WORDS = {
    "رواية", "كتاب", "فيلم", "مسلسل", "رياضيات", "فيزياء", "كيمياء", "مدينة", "دولة",
    "مغني", "ممثل", "لاعب", "شاعر", "كاتب", "عالم", "ملك", "رئيس",
}


def _is_disambiguation(title: str) -> bool:
    low = (title or "").lower()
    return "توضيح" in low or "disambiguation" in low or "(توضيح)" in low


WORK_QUESTION = re.compile(r"(كتاب|رواية|روايه|مؤلف|كتب|فيلم|مسلسل)")

# The subject guard exists to stop a who-question about one person or work being
# answered from a similar-but-different page («الأيام» -> «تلك الأيام (رواية)»).
# It only makes sense for identity questions. A property question - a capital, a
# population, a date, a currency - asks for a fact about a place or thing, and
# applying subject matching there rejected correct pages («عاصمة اليابان» ->
# «طوكيو») and produced «مش متأكد» on a basic question.
IDENTITY_QUESTION = re.compile(
    r"(\bمين\b|من هو|من هي|من هم|من هما|من اللى|من اللي|من الذي|من التي|"
    r"who\b|whom\b)",
    re.IGNORECASE,
)
WORK_AUTHOR_QUESTION = re.compile(r"(من كتب|من ألف|من الف|من مؤلف|مؤلف كتاب|مؤلف رواية)")
PROPERTY_QUESTION = re.compile(
    r"(عاصم|سكان|تعداد|عدد|تاريخ|متى|امتى|إمتى|عملة|عمله|مساحة|مساحه|كم|سعر|تكلفة|لغة|لغه|"
    r"مناخ|طول|ارتفاع|ناتج|عمر|capital|population|currency|how many|how much|when\b)",
    re.IGNORECASE,
)


def _is_identity_question(text: str) -> bool:
    """Who is this / who wrote this. Everything else skips the subject guard."""
    body = text or ""
    if WORK_AUTHOR_QUESTION.search(body):
        return True
    if PROPERTY_QUESTION.search(body):
        return False
    return bool(IDENTITY_QUESTION.search(body))


def _same_subject(query: str, page_title: str, allow_extension: bool = True) -> bool:
    """Does the page Wikipedia picked actually match what was asked about?

    «الأيام رواية» resolves to «تلك الأيام (رواية)», a different book by a
    different author. Extra significant words in the title mean a different
    subject, and that is exactly the silent wrong answer to catch.
    """
    asked = _wiki_tokens(query)
    found = _wiki_tokens(page_title)
    if not asked or not found:
        return True
    if asked == found:
        return True
    if found.issubset(asked):
        return True  # the page covers part of a compound phrase: نسبة وتناسب -> تناسب
    extra = found - asked
    if extra & DIFFERENT_SUBJECT_WORDS:
        return False  # «تلك الأيام» is a different book from «الأيام»
    if extra <= GENERIC_TITLE_WORDS:
        return True
    if not allow_extension:
        return False  # a work's title has to match, not extend
    # A fuller personal name is the same person («صلاح الدين» -> «صلاح الدين الأيوبي»),
    # but an extra word on a work makes it a different work («نهاية الأيام»).
    roots = {w[2:] if w.startswith("ال") else w for w in extra}
    return asked.issubset(found) and len(roots) <= 2 and not (extra & WORK_ADJECTIVES)


def _bare_subject(query: str) -> str:
    """The question without the words that describe what kind of thing it is."""
    import re

    words = [w for w in re.split(r"\s+", (query or "").strip()) if w]
    kept = [w for w in words if w.strip("؟?،,").lower() not in WIKI_STOPWORDS]
    return " ".join(kept).strip()


def build_default_registry(user_message: str = "") -> ToolRegistry:
    registry = ToolRegistry()

    @registry.tool(
        "get_current_time",
        "Current date and time in a named timezone, e.g. Africa/Cairo.",
        {
            "type": "object",
            "properties": {"timezone": {"type": "string", "description": "IANA timezone"}},
            "required": [],
        },
    )
    def get_current_time(timezone: str = "Africa/Cairo") -> str:
        try:
            tz = ZoneInfo(timezone)
        except ZoneInfoNotFoundError:
            try:
                ZoneInfo("UTC")
            except ZoneInfoNotFoundError:
                return (
                    "ERROR: timezone database is missing. Run `pip install tzdata` and retry; "
                    "also check that the timezone name is valid."
                )
            return f"ERROR: unknown timezone {timezone!r}"
        except Exception:
            return f"ERROR: unknown timezone {timezone!r}"
        now = dt.datetime.now(tz)
        return now.strftime("%Y-%m-%d %H:%M (%A) ") + timezone

    @registry.tool(
        "calculate",
        "Evaluate a math expression. Use this instead of doing arithmetic yourself.",
        {
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "e.g. (850*0.14)+12"}},
            "required": ["expression"],
        },
    )
    def calculate(expression: str) -> str:
        value = safe_eval(expression)
        if value == int(value):
            return str(int(value))
        return f"{value:.10g}"

    wiki_calls = {"n": 0}
    wiki_cache: dict[str, str] = {}

    @registry.tool(
        "wikipedia_summary",
        "Look up a topic on Wikipedia and return the page title and its first paragraph.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "lang": {"type": "string", "description": "ar, en, ... default ar"},
            },
            "required": ["query"],
        },
    )
    def wikipedia_summary(query: str, lang: str = "ar") -> str:
        import requests

        wiki_calls["n"] += 1
        if wiki_calls["n"] > 2:
            return (
                "ERROR: you already have a Wikipedia result for this question. "
                "Answer from it now, or say you are not sure. Do not look it up again."
            )

        headers = {"User-Agent": "ai-agent-starter/0.1 (learning project; contact: site owner)"}
        anchor = (user_message or "").strip() or query

        def get(url: str, params: dict):
            key = url + repr(sorted(params.items()))
            if key in wiki_cache:
                return wiki_cache[key]
            try:
                response = requests.get(url, params=params, headers=headers, timeout=15)
                response.raise_for_status()
                data = response.json()
            except Exception as exc:  # noqa: BLE001 - Wikipedia rate limits and outages are normal
                return {"__error__": str(exc)[:120]}
            wiki_cache[key] = data
            return data

        def search(term: str) -> list[str]:
            data = get(
                f"https://{lang}.wikipedia.org/w/api.php",
                {"action": "query", "list": "search", "srsearch": term, "srlimit": 4, "format": "json"},
            )
            if "__error__" in data:
                return []
            return [hit["title"] for hit in data.get("query", {}).get("search", [])]

        def extract_of(page_title: str) -> str:
            data = get(
                f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(page_title)}", {}
            )
            if "__error__" in data:
                return ""
            return data.get("extract") or "(no summary)"

        guarded = _is_identity_question(anchor)

        def pick(titles: list[str]) -> str | None:
            for candidate in titles:
                if _is_disambiguation(candidate):
                    continue
                if not guarded:
                    return candidate  # a fact question: take the top page as-is
                allow = not WORK_QUESTION.search(anchor)
                if _same_subject(anchor, candidate, allow) and _same_subject(query, candidate, allow):
                    return candidate
            return None

        chosen = pick(search(query))
        if not chosen:
            # One retry, anchored on the subject the user actually named.
            bare = _bare_subject(anchor) or anchor
            if bare and bare != query:
                chosen = pick(search(f"{bare} كتاب"))
        if chosen:
            return f"PAGE: {chosen}\nEXTRACT: {extract_of(chosen)}"[:1500]

        if not guarded:
            return (
                "ERROR: ويكيبيديا مش بترد دلوقتي. قول إنك مش قادر تتأكد من المعلومة دلوقتي."
            )
        fallback = next((t for t in search(query) if not _is_disambiguation(t)), None)
        if not fallback:
            return (
                "ERROR: ويكيبيديا مش بترد دلوقتي. قول إنك مش قادر تتأكد من المعلومة دلوقتي."
            )
        return (
            f"MISMATCH: the user asked about {anchor!r}, and {query!r} resolves to {fallback!r}, "
            "which is not that subject. Do not state facts from it. Say you are not sure.\n"
            f"PAGE: {fallback}\nEXTRACT: {extract_of(fallback)}"
        )[:1500]

    @registry.tool(
        "read_data_file",
        "Read a text or CSV file from the repo's data/ folder. Paths outside data/ are refused.",
        {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "file name inside data/"}},
            "required": ["path"],
        },
    )
    def read_data_file(path: str) -> str:
        target = (DATA_DIR / path).resolve()
        if target != DATA_DIR and DATA_DIR not in target.parents:
            raise ValueError(f"refusing to read outside {DATA_DIR}")
        if not target.is_file():
            raise FileNotFoundError(path)
        text = target.read_text(encoding="utf-8", errors="replace")
        return text[:4000]

    @registry.tool(
        "page_image",
        "Find the main picture of a web page and return its image URL. Use this when the user asks "
        "for a photo, picture or screenshot of a site.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "the page to look at, e.g. https://example.com"},
            },
            "required": ["url"],
        },
    )
    def page_image_tool(url: str) -> str:
        return page_image(url)

    @registry.tool(
        "fetch_url",
        "Fetch a public web page over http/https and return its readable text. Use this whenever a "
        "question is about a company, a product, a person or anything that has a website.",
        {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "the page to fetch, e.g. https://example.com/about",
                }
            },
            "required": ["url"],
        },
    )
    def fetch_url_tool(url: str) -> str:
        return fetch_url(url)

    return registry


def default_registry(user_message: str = "") -> ToolRegistry:
    return build_default_registry(user_message)
