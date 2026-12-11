"""Safety rules: approval gates, blocked targets, robots.txt, CAPTCHA/login-wall detection.

The agent never bypasses CAPTCHAs, logins or rate limits; it reports them and looks for another route.
"""
import ipaddress
import re
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
import httpx

USER_AGENT = "AgenticBrowserBot/1.0 (+student research project)"

SENSITIVE = re.compile(
    r"\b(submit|send|post|publish|buy|purchase|pay|payment|checkout|check out|place order|order now|"
    r"confirm order|book|reserve|reservation|delete|remove|cancel (?:order|booking|subscription)|"
    r"subscribe|donate|transfer|sign up|register|apply now|save changes|update (?:profile|account))\b", re.I)
SECRET_FIELD = re.compile(r"(pass(word)?|pwd|card|cvv|cvc|ccnum|iban|ssn|otp|pin\b|account.?number)", re.I)
CAPTCHA = re.compile(r"(captcha|verify you are (a )?human|unusual traffic|are you a robot|"
                     r"press (&|and) hold|checking your browser)", re.I)


def url_allowed(url: str) -> tuple[bool, str]:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False, f"Only http(s) URLs are allowed (got '{p.scheme or 'none'}')."
    host = (p.hostname or "").lower()
    if not host or host == "localhost" or host.endswith(".local"):
        return False, "Local addresses are blocked."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            return False, "Private network addresses are blocked."
    except ValueError:
        pass
    return True, ""


_robots: dict[str, RobotFileParser | None] = {}


async def robots_allowed(url: str) -> bool:
    p = urlparse(url)
    origin = f"{p.scheme}://{p.netloc}"
    if origin not in _robots:
        rp = RobotFileParser()
        try:
            async with httpx.AsyncClient(timeout=8, follow_redirects=True) as c:
                r = await c.get(f"{origin}/robots.txt", headers={"User-Agent": USER_AGENT})
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
                _robots[origin] = rp
            else:
                _robots[origin] = None  # no robots.txt: nothing to restrict
        except httpx.HTTPError:
            _robots[origin] = None
    rp = _robots[origin]
    return True if rp is None else rp.can_fetch("*", url)


def approval_reason(action: dict, element: dict | None) -> str | None:
    """Return why a user must approve this action, or None if it is safe to run."""
    kind = action.get("action")
    params = action.get("params", {})
    if action.get("sensitive"):
        return "The agent marked this action as sensitive."
    if kind == "click" and element:
        label = " ".join(str(element.get(k, "")) for k in ("text", "aria", "value", "name"))
        if element.get("type") == "submit" and not element.get("in_search_form"):
            return f"Submits a form ('{label.strip()[:60]}')."
        if SENSITIVE.search(label):
            return f"Looks like a sensitive action ('{label.strip()[:60]}')."
    if kind == "type" and params.get("press_enter") and element and not element.get("is_search"):
        return "Presses Enter in a form field, which may submit a form."
    if kind == "press" and str(params.get("key", "")).lower() == "enter" and element and not element.get("is_search"):
        return "Presses Enter outside a search box, which may submit a form."
    return None


def forbidden_reason(action: dict, element: dict | None) -> str | None:
    """Actions that are refused outright, even with approval."""
    if action.get("action") in ("type", "select") and element:
        meta = " ".join(str(element.get(k, "")) for k in ("name", "placeholder", "aria", "type"))
        if element.get("type") == "password" or SECRET_FIELD.search(meta):
            return "Entering passwords, card numbers or other secrets is not allowed."
    return None
