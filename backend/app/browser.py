"""Playwright wrapper: persistent visible browser, multi-tab management, cursor tracking, observation and action execution."""
import asyncio
import base64
import hashlib
import time
from urllib.parse import quote_plus
from playwright.async_api import async_playwright, Page, Error as PWError, TimeoutError as PWTimeout
from .settings import Settings, get_settings
from . import safety

ELEMENTS_JS = """
() => {
  document.querySelectorAll('[data-agent-id]').forEach(e => e.removeAttribute('data-agent-id'));
  const sel = 'a[href],button,input,textarea,select,summary,[contenteditable="true"],[role=textbox],[role=button],[role=link],[role=tab],[role=menuitem],[onclick]';
  const found = [];
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    if (el.type === 'hidden' || el.disabled) continue;
    const clean = s => (s || '').replace(/\\s+/g, ' ').trim().slice(0, 90);
    const form = el.closest('form');
    const searchy = el.type === 'search' || /^(q|query|search|s|keyword)$/i.test(el.name || '') ||
                    /search/i.test((el.getAttribute('aria-label') || '') + (el.placeholder || '') + (form ? form.getAttribute('role') || form.action || '' : ''));
    const formSearch = !!form && (form.getAttribute('role') === 'search' || !!form.querySelector('input[type=search],input[name=q],input[name=query],input[name=search]'));
    const val = el.value !== undefined ? el.value : (el.isContentEditable ? el.innerText : '');
    found.push({
      vis: r.top < innerHeight && r.bottom > 0 ? 0 : 1, y: r.top,
      tag: el.tagName.toLowerCase(), type: el.type || (el.isContentEditable ? 'contenteditable' : ''),
      text: clean(el.innerText || el.value),
      aria: clean(el.getAttribute('aria-label') || el.title), placeholder: clean(el.placeholder || el.getAttribute('data-placeholder')),
      name: el.name || '', href: el.tagName === 'A' ? el.href : '', value: clean(val),
      is_search: !!searchy, in_search_form: !!searchy || formSearch, is_editable: !!el.isContentEditable, el
    });
  }
  found.sort((a, b) => a.vis - b.vis || a.y - b.y);
  return found.slice(0, 70).map((f, i) => { f.el.setAttribute('data-agent-id', String(i)); delete f.el; f.id = i; return f; });
}
"""

OVERLAY_JS = """
() => {
  const words = /^(accept( all)?( cookies)?|i agree|agree|got it|ok(ay)?|no thanks|not now|maybe later|dismiss|close|×|x)$/i;
  for (const el of document.querySelectorAll('button,[role=button],a')) {
    const t = (el.innerText || el.getAttribute('aria-label') || '').trim();
    if (!words.test(t)) continue;
    const box = el.closest('[role=dialog],[aria-modal=true],[class*=cookie i],[id*=cookie i],[class*=consent i],[id*=consent i],[class*=modal i],[class*=popup i]');
    if (!box || box.querySelector('input[type=password],input[type=email]')) continue;
    el.click();
    return t;
  }
  return null;
}
"""

TEXT_JS = "() => (document.body ? document.body.innerText : '')"


class BrowserSession:
    def __init__(self, settings: Settings):
        self.s = settings
        self.pw = self.browser = self.context = None
        self.page: Page | None = None
        self.tabs: dict[str, Page] = {}
        self._page_to_id: dict[int, str] = {}
        self._tab_seq: int = 0
        self.active_tab_id: str | None = None
        self._tab_history: list[str] = []
        self.cursor: dict = {"x": 640, "y": 400, "clicking": False, "label": "", "visible": False}
        self._on_cursor = None

    @property
    def is_running(self) -> bool:
        return bool(self.browser and self.browser.is_connected() and self.context)

    async def start(self):
        if self.is_running:
            if not self.page or self.page.is_closed():
                await self._ensure_active_page()
            return
        self.pw = await async_playwright().start()
        self.browser = await self.pw.chromium.launch(headless=self.s.headless, slow_mo=self.s.slow_mo_ms)
        self.context = await self.browser.new_context(
            viewport={"width": self.s.viewport_width, "height": self.s.viewport_height},
            user_agent=safety.USER_AGENT)
        self.context.set_default_timeout(self.s.action_timeout_ms)
        self.context.set_default_navigation_timeout(self.s.nav_timeout_ms)
        self.context.on("page", self._on_new_page)  # new tabs/popups become the active page
        page = await self.context.new_page()
        self._register_page(page, activate=True)

    def _register_page(self, page: Page, activate: bool = True) -> str:
        pid = id(page)
        if pid in self._page_to_id:
            tid = self._page_to_id[pid]
        else:
            self._tab_seq += 1
            tid = f"tab-{self._tab_seq}"
            self.tabs[tid] = page
            self._page_to_id[pid] = tid
            page.on("dialog", lambda d: asyncio.ensure_future(d.dismiss()))
            page.on("close", lambda _p=page, _tid=tid: self._on_page_close(_tid))
        if activate:
            if self.active_tab_id and self.active_tab_id != tid:
                self._tab_history.append(self.active_tab_id)
            self.active_tab_id = tid
            self.page = page
        return tid

    def _on_new_page(self, page: Page):
        self._register_page(page, activate=True)

    def _on_page_close(self, tid: str):
        page = self.tabs.pop(tid, None)
        if page is not None:
            self._page_to_id.pop(id(page), None)
        self._tab_history = [h for h in self._tab_history if h != tid]
        if self.active_tab_id == tid:
            fallback = next((h for h in reversed(self._tab_history) if h in self.tabs), None)
            if fallback is None and self.tabs:
                fallback = next(reversed(self.tabs))
            self.active_tab_id = fallback
            self.page = self.tabs.get(fallback) if fallback else None

    async def _ensure_active_page(self):
        # Prune any closed pages and guarantee at least one open tab when context is alive.
        for tid, p in list(self.tabs.items()):
            if p.is_closed():
                self._on_page_close(tid)
        if not self.tabs and self.context:
            page = await self.context.new_page()
            self._register_page(page, activate=True)
        elif self.active_tab_id and self.active_tab_id in self.tabs:
            self.page = self.tabs[self.active_tab_id]

    async def close(self):
        for obj in (self.context, self.browser):
            try:
                if obj:
                    await obj.close()
            except PWError:
                pass
        if self.pw:
            await self.pw.stop()
        self.pw = self.browser = self.context = self.page = None
        self.tabs.clear()
        self._page_to_id.clear()
        self._tab_history.clear()
        self.active_tab_id = None

    async def list_tabs(self) -> list[dict]:
        out = []
        for tid, p in list(self.tabs.items()):
            if p.is_closed():
                self._on_page_close(tid)
                continue
            try:
                title = await p.title()
            except PWError:
                title = ""
            url = p.url or "about:blank"
            out.append({
                "id": tid,
                "url": url,
                "title": title or (url if url != "about:blank" else "New Tab"),
                "active": tid == self.active_tab_id,
            })
        return out

    async def new_tab(self, url: str | None = None) -> dict:
        await self.start()
        if url:
            ok, why = safety.url_allowed(url)
            if not ok:
                return {"ok": False, "error": why}
            if self.s.respect_robots and not await safety.robots_allowed(url):
                return {"ok": False, "error": f"robots.txt disallows automated access to {url}."}
        page = await self.context.new_page()
        tid = self._register_page(page, activate=True)
        try:
            await page.bring_to_front()
        except PWError:
            pass
        if url:
            try:
                resp = await page.goto(url)
                await self._settle()
                status = resp.status if resp else None
                if status and status >= 400:
                    return {"ok": False, "tab_id": tid, "error": f"Page returned HTTP {status}.",
                            "tabs": await self.list_tabs()}
            except PWTimeout:
                return {"ok": False, "tab_id": tid, "error": f"Timed out loading {url}.",
                        "tabs": await self.list_tabs()}
            except PWError as e:
                return {"ok": False, "tab_id": tid, "error": str(e).splitlines()[0][:200],
                        "tabs": await self.list_tabs()}
        return {"ok": True, "tab_id": tid, "detail": f"Opened tab {tid}" + (f" at {page.url}" if url else ""),
                "tabs": await self.list_tabs()}

    async def switch_tab(self, tab_id: str) -> dict:
        await self._ensure_active_page()
        page = self.tabs.get(tab_id)
        if not page:
            # Allow matching by URL or title substring if LLM passed a site name instead of tab-N
            needle = tab_id.lower()
            for tid, p in self.tabs.items():
                if not p.is_closed() and needle in (p.url or "").lower():
                    tab_id, page = tid, p
                    break
        if not page or page.is_closed():
            return {"ok": False, "error": f"Tab '{tab_id}' does not exist."}
        if self.active_tab_id and self.active_tab_id != tab_id:
            self._tab_history.append(self.active_tab_id)
        self.active_tab_id = tab_id
        self.page = page
        try:
            await page.bring_to_front()
        except PWError:
            pass
        return {"ok": True, "tab_id": tab_id, "detail": f"Switched to tab {tab_id} ({page.url})",
                "tabs": await self.list_tabs()}

    async def previous_tab(self) -> dict:
        await self._ensure_active_page()
        prev = next((h for h in reversed(self._tab_history) if h in self.tabs and h != self.active_tab_id), None)
        if not prev:
            return {"ok": False, "error": "No previous tab to switch back to."}
        return await self.switch_tab(prev)

    async def close_tab(self, tab_id: str | None = None) -> dict:
        await self._ensure_active_page()
        tid = tab_id or self.active_tab_id
        page = self.tabs.get(tid) if tid else None
        if not page:
            return {"ok": False, "error": f"Tab '{tid}' does not exist."}
        # Keep at least one blank tab open so the persistent browser window stays alive.
        if len(self.tabs) == 1:
            blank = await self.context.new_page()
            self._register_page(blank, activate=True)
        try:
            await page.close()
        except PWError:
            pass
        self._on_page_close(tid)
        await self._ensure_active_page()
        if self.page:
            try:
                await self.page.bring_to_front()
            except PWError:
                pass
        return {"ok": True, "closed": tid, "active_tab_id": self.active_tab_id,
                "detail": f"Closed tab {tid}", "tabs": await self.list_tabs()}

    @property
    def url(self) -> str:
        return self.page.url if self.page else ""

    async def _emit_cursor(self, x: float, y: float, clicking: bool = False, label: str = ""):
        self.cursor = {"x": round(x, 1), "y": round(y, 1), "clicking": clicking, "label": label, "visible": True}
        if self._on_cursor:
            try:
                await self._on_cursor(dict(self.cursor))
            except Exception:  # noqa: BLE001
                pass

    async def _move_cursor_to_loc(self, page: Page, loc, label: str = "", clicking: bool = False):
        try:
            box = await loc.bounding_box()
            if not box:
                return
            tx = box["x"] + box["width"] / 2
            ty = box["y"] + box["height"] / 2
            await page.mouse.move(tx, ty, steps=6)
            await self._emit_cursor(tx, ty, clicking=clicking, label=label)
        except PWError:
            pass

    async def screenshot_b64(self) -> str | None:
        try:
            raw = await self.page.screenshot(type="jpeg", quality=55, timeout=5000)
            return base64.b64encode(raw).decode()
        except PWError:
            return None

    async def _settle(self):
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=self.s.nav_timeout_ms)
            await self.page.wait_for_load_state("load", timeout=4000)
        except PWTimeout:
            pass
        await asyncio.sleep(0.6)

    async def observe(self) -> dict:
        """Snapshot the page: URL, title, readable text, interactive elements and block signals."""
        dismissed = None
        try:
            dismissed = await self.page.evaluate(OVERLAY_JS)
            if dismissed:
                await asyncio.sleep(0.5)
            elements = await self.page.evaluate(ELEMENTS_JS)
            text = await self.page.evaluate(TEXT_JS)
            title = await self.page.title()
        except PWError as e:
            return {"url": self.url, "title": "", "text": "", "elements": [], "error": str(e)[:200]}
        text = "\n".join(l.strip() for l in text.splitlines() if l.strip())
        blocked = None
        if safety.CAPTCHA.search(text[:3000] + title) or await self.page.query_selector(
                "iframe[src*='recaptcha'],iframe[src*='hcaptcha'],iframe[src*='turnstile']"):
            blocked = "captcha"
        elif any(e["type"] == "password" for e in elements):
            blocked = "login_wall"
        return {"url": self.page.url, "title": title, "text": text[: self.s.max_page_chars],
                "text_len": len(text), "elements": elements, "blocked": blocked,
                "dismissed_overlay": dismissed}

    async def act(self, action: str, params: dict, element: dict | None = None) -> dict:
        """Run one browser action and verify it where verification is possible."""
        await self._ensure_active_page()
        p = self.page
        try:
            if action == "new_tab":
                return await self.new_tab(params.get("url"))
            if action == "switch_tab":
                return await self.switch_tab(str(params["tab_id"]))
            if action == "previous_tab":
                return await self.previous_tab()
            if action == "close_tab":
                return await self.close_tab(params.get("tab_id"))
            if action in ("goto", "search"):
                url = params["url"] if action == "goto" else self.s.search_url.format(query=quote_plus(params["query"]))
                ok, why = safety.url_allowed(url)
                if not ok:
                    return {"ok": False, "error": why}
                if self.s.respect_robots and action == "goto" and not await safety.robots_allowed(url):
                    return {"ok": False, "error": f"robots.txt disallows automated access to {url}."}
                resp = await p.goto(url)
                await self._settle()
                status = resp.status if resp else None
                if status and status >= 400:
                    return {"ok": False, "error": f"Page returned HTTP {status}."}
                return {"ok": True, "detail": f"Loaded {self.page.url}"}
            loc = lambda: p.locator(f'[data-agent-id="{params["id"]}"]').first
            if action == "click":
                before, n_pages = p.url, len(self.context.pages)
                await loc().scroll_into_view_if_needed()
                await self._move_cursor_to_loc(p, loc(), label=(element or {}).get("text", "")[:40], clicking=True)
                await loc().click()
                await self._settle()
                await self._emit_cursor(self.cursor["x"], self.cursor["y"], clicking=False)
                return {"ok": True, "detail": "Clicked" + (" (opened new tab)" if len(self.context.pages) > n_pages
                                                          else " (page changed)" if self.page.url != before else "")}
            if action == "type":
                text = str(params["text"])
                await loc().scroll_into_view_if_needed()
                await self._move_cursor_to_loc(p, loc(), label="typing", clicking=True)
                await loc().click()
                await self._emit_cursor(self.cursor["x"], self.cursor["y"], clicking=False)
                await loc().fill(text)
                if element and element.get("is_editable"):
                    actual = (await loc().inner_text()).strip()
                    matched = text.strip() in actual
                else:
                    actual = await loc().input_value()
                    matched = actual == text
                if not matched:  # Module 6: verify the field really holds the intended value
                    return {"ok": False, "error": f"Field contains '{actual[:40]}' instead of the intended text."}
                if params.get("press_enter"):
                    await loc().press("Enter")
                    await self._settle()
                return {"ok": True, "detail": f"Typed '{text[:40]}' and verified field value", "verified": True}
            if action == "select":
                await loc().select_option(label=str(params["value"]))
                return {"ok": True, "detail": f"Selected '{params['value']}'"}
            if action == "press":
                await p.keyboard.press(str(params["key"]))
                await self._settle()
                return {"ok": True, "detail": f"Pressed {params['key']}"}
            if action == "scroll":
                dy = int(params.get("amount", 700)) * (-1 if params.get("direction") == "up" else 1)
                await p.mouse.wheel(0, dy)
                await asyncio.sleep(0.5)
                return {"ok": True, "detail": f"Scrolled {params.get('direction', 'down')}"}
            if action == "back":
                await p.go_back()
                await self._settle()
                return {"ok": True, "detail": "Went back"}
            if action == "forward":
                await p.go_forward()
                await self._settle()
                return {"ok": True, "detail": "Went forward"}
            if action == "refresh":
                await p.reload()
                await self._settle()
                return {"ok": True, "detail": "Refreshed page"}
            if action == "wait":
                await asyncio.sleep(min(int(params.get("ms", 1000)), 5000) / 1000)
                return {"ok": True, "detail": "Waited"}
            return {"ok": False, "error": f"Unknown action '{action}'."}
        except PWTimeout:
            return {"ok": False, "error": "Timed out (element missing, hidden or page too slow)."}
        except (PWError, KeyError, ValueError) as e:
            return {"ok": False, "error": str(e).splitlines()[0][:200]}


class BrowserManager:
    """Singleton manager for a persistent visible browser session shared across instructions."""

    def __init__(self):
        self.session: BrowserSession | None = None
        self.lock = asyncio.Lock()
        self.subscribers: list[asyncio.Queue] = []
        self.last_screenshot: dict | None = None
        self._last_shot_hash: str = ""
        self.busy: bool = False
        self._stream_task: asyncio.Task | None = None

    @property
    def is_running(self) -> bool:
        return bool(self.session and self.session.is_running)

    async def ensure_started(self, settings: Settings | None = None) -> BrowserSession:
        async with self.lock:
            s = settings or get_settings()
            if self.session is None or not self.session.is_running:
                self.session = BrowserSession(s)
                self.session._on_cursor = lambda c: self.broadcast("cursor", c)
                await self.session.start()
                await self.broadcast_state("browser_started")
            else:
                self.session.s = s
                self.session._on_cursor = lambda c: self.broadcast("cursor", c)
            return self.session

    async def stop(self):
        async with self.lock:
            if self._stream_task and not self._stream_task.done():
                self._stream_task.cancel()
                self._stream_task = None
            if self.session:
                await self.session.close()
                self.session = None
            self.last_screenshot = None
            await self.broadcast("browser_status", {"running": False, "active_tab_id": None, "tabs": []})

    async def status(self) -> dict:
        if not self.is_running:
            return {"running": False, "active_tab_id": None, "tabs": []}
        tabs = await self.session.list_tabs()
        return {"running": True, "active_tab_id": self.session.active_tab_id, "tabs": tabs}

    async def capture_screenshot(self) -> dict | None:
        if not self.is_running or not self.session.page or self.session.page.is_closed():
            return None
        img = await self.session.screenshot_b64()
        if not img:
            return None
        try:
            title = await self.session.page.title()
        except PWError:
            title = ""
        payload = {
            "image": img,
            "url": self.session.url,
            "title": title,
            "active_tab_id": self.session.active_tab_id,
        }
        self.last_screenshot = payload
        return payload

    async def broadcast(self, type_: str, data: dict):
        msg = {"ts": time.time(), "type": type_, "data": data}
        for q in list(self.subscribers):
            q.put_nowait(msg)

    async def broadcast_state(self, event_type: str = "tabs_updated", detail: str | None = None):
        st = await self.status()
        if detail:
            st["detail"] = detail
        await self.broadcast(event_type, st)
        shot = await self.capture_screenshot()
        if shot:
            await self.broadcast("screenshot", shot)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self.subscribers.append(q)
        if not self._stream_task or self._stream_task.done():
            self._stream_task = asyncio.create_task(self._screenshot_loop())
        return q

    def unsubscribe(self, q: asyncio.Queue):
        if q in self.subscribers:
            self.subscribers.remove(q)
        if not self.subscribers and self._stream_task and not self._stream_task.done():
            self._stream_task.cancel()
            self._stream_task = None

    async def _screenshot_loop(self):
        try:
            while self.subscribers:
                if self.is_running:
                    shot = await self.capture_screenshot()
                    if shot:
                        h = hashlib.md5(shot["image"].encode("ascii")).hexdigest()
                        if h != self._last_shot_hash:
                            self._last_shot_hash = h
                            await self.broadcast("screenshot", shot)
                await asyncio.sleep(0.45 if self.busy else 1.2)
        except asyncio.CancelledError:
            pass


browser_manager = BrowserManager()
