from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

from playwright.async_api import (
    Error as PlaywrightError,
    Locator,
    Page,
    Route,
    TimeoutError as PlaywrightTimeoutError,
)


POOL_URL = "https://nairatrader.ng/admin/data-mirror?tab=mt5-pool-create"
POOL_HOSTS = {"nairatrader.ng", "www.nairatrader.ng"}


class PoolPageError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class PoolFormFields:
    form: Locator
    login: Locator
    password: Locator
    server: Locator
    sort_code: Locator
    submit: Locator


def _is_pool_host(url: str) -> bool:
    return urlsplit(url).hostname in POOL_HOSTS


def _is_pool_route(url: str) -> bool:
    parsed = urlsplit(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    return (
        parsed.hostname in POOL_HOSTS
        and parsed.path.rstrip("/") == "/admin/data-mirror"
        and query.get("tab") == "mt5-pool-create"
    )


async def open_or_find_pool_page(source_page: Page, timeout_ms: int) -> NairaTraderPoolPage:
    context = source_page.context
    target = next(
        (page for page in context.pages if _is_pool_route(page.url)),
        None,
    )
    if target is None:
        target = next(
            (page for page in context.pages if _is_pool_host(page.url)),
            None,
        )
    if target is None:
        target = await context.new_page()

    if not _is_pool_route(target.url):
        try:
            await target.goto(POOL_URL, wait_until="domcontentloaded", timeout=timeout_ms)
        except PlaywrightError:
            raise PoolPageError("NAIRATRADER_PAGE_UNAVAILABLE") from None

    pool_page = NairaTraderPoolPage(target, timeout_ms)
    await pool_page.wait_until_ready()
    await target.bring_to_front()
    return pool_page


class NairaTraderPoolPage:
    def __init__(self, page: Page, timeout_ms: int):
        self.page = page
        self.timeout_ms = timeout_ms

    async def wait_until_ready(self) -> None:
        if not _is_pool_route(self.page.url):
            raise PoolPageError("NAIRATRADER_SESSION_REQUIRED")
        try:
            await self._submit_button().wait_for(state="visible", timeout=self.timeout_ms)
        except PlaywrightTimeoutError:
            raise PoolPageError("NAIRATRADER_SESSION_REQUIRED") from None

        fields = await self._fields()
        safe_submit = await fields.form.evaluate(
            """form => {
                const key = Object.keys(form).find(name => name.startsWith('__reactProps$'));
                const handler = form.onsubmit || (key && form[key].onSubmit);
                const source = handler ? Function.prototype.toString.call(handler) : '';
                return form.method.toLowerCase() !== 'get' || source.includes('preventDefault');
            }"""
        )
        if not safe_submit:
            raise PoolPageError("NAIRATRADER_UNSAFE_FORM_METHOD")

    async def ensure_account_size_available(self, deposit: int) -> None:
        await self.wait_until_ready()
        radio = await self._account_size_radio(deposit)
        if not await radio.is_enabled():
            raise PoolPageError("NAIRATRADER_ACCOUNT_SIZE_UNAVAILABLE")
        label = await radio.evaluate(
            "input => input.labels && input.labels.length ? input.labels[0].innerText : ''"
        )
        stock = re.search(r"(?:—|-)\s*([\d,]+)\s+left\b", label, re.I)
        if stock is None or int(stock.group(1).replace(",", "")) <= 0:
            raise PoolPageError("NAIRATRADER_ACCOUNT_SIZE_UNAVAILABLE")

    async def get_generated_password(self) -> str:
        await self.wait_until_ready()
        try:
            await self.page.wait_for_function(
                """() => {
                    const input = document.querySelector(
                        'form input.form-control.font-monospace'
                    );
                    return !!input && !!input.value.trim();
                }""",
                polling=100,
                timeout=self.timeout_ms,
            )
        except PlaywrightTimeoutError:
            raise PoolPageError("NAIRATRADER_GENERATED_PASSWORD_UNAVAILABLE") from None
        fields = await self._fields()
        password = await fields.password.input_value()
        if not password or password != password.strip():
            raise PoolPageError("NAIRATRADER_GENERATED_PASSWORD_UNAVAILABLE")
        return password

    async def submit_account(
        self,
        mt5_number: str,
        password: str,
        deposit: int,
        server: str | None,
        sort_code: str = "",
    ) -> None:
        if not re.fullmatch(r"\d{9}", mt5_number):
            raise PoolPageError("INVALID_MT5_LOGIN")
        if not password:
            raise PoolPageError("EMPTY_MT5_PASSWORD")

        await self.ensure_account_size_available(deposit)
        fields = await self._fields()
        radio = await self._account_size_radio(deposit)
        before_count = await self._today_created_count()
        old_messages = await self._visible_feedback()
        unsafe_url = asyncio.Event()
        generated_password = await fields.password.input_value()
        if generated_password != password:
            raise PoolPageError("NAIRATRADER_GENERATED_PASSWORD_CHANGED")

        async def route_guard(route: Route) -> None:
            request = route.request
            parsed = urlsplit(request.url)
            query_keys = {
                key.casefold()
                for key, _ in parse_qsl(parsed.query, keep_blank_values=True)
            }
            decoded_url = unquote(request.url).casefold()
            sensitive_query = any(
                re.search(r"password|passwd|pwd|secret", key)
                for key in query_keys
            )
            credential_in_url = password.casefold() in decoded_url
            native_form_get = (
                request.method.upper() == "GET"
                and parsed.hostname in POOL_HOSTS
                and parsed.path.rstrip("/") == "/admin/data-mirror"
                and query_keys - {"tab", "_rsc"}
            )
            if sensitive_query or credential_in_url or native_form_get:
                unsafe_url.set()
                await route.abort()
                return
            await route.continue_()

        await self.page.route("**/*", route_guard)
        try:
            await self.page.bring_to_front()
            await fields.login.fill(mt5_number)
            await radio.check()
            await fields.server.fill(server or "")
            await fields.sort_code.fill(sort_code)
            if (
                await fields.login.input_value() != mt5_number
                or await fields.password.input_value() != generated_password
                or await fields.sort_code.input_value() != sort_code
                or not await radio.is_checked()
            ):
                raise PoolPageError("NAIRATRADER_FORM_VALIDATION_FAILED")

            try:
                await fields.submit.click(timeout=self.timeout_ms)
            except PlaywrightError:
                if unsafe_url.is_set():
                    raise PoolPageError("NAIRATRADER_PASSWORD_URL_BLOCKED") from None
                raise PoolPageError("NAIRATRADER_SUBMISSION_UNCERTAIN") from None

            try:
                result = await self.page.wait_for_function(
                    r"""({beforeCount, oldMessages}) => {
                        const visible = element => {
                            const rect = element.getBoundingClientRect();
                            return !!rect.width && !!rect.height;
                        };
                        const notices = [...document.querySelectorAll(
                            '[role="alert"], [role="status"], .alert, .toast, .Toastify__toast'
                        )].filter(visible).map(element => (element.innerText || '').trim()).filter(Boolean);
                        const fresh = notices.filter(message => !oldMessages.includes(message));
                        if (fresh.some(message => /\b(error|failed|invalid|unable|already exists|rejected)\b/i.test(message))) {
                            return 'error';
                        }
                        if (fresh.some(message => /\b(success|added|created|saved)\b/i.test(message))) {
                            return 'success';
                        }
                        if (Number.isFinite(beforeCount)) {
                            const row = [...document.querySelectorAll('table tbody tr')]
                                .find(candidate => candidate.children[0]?.innerText.trim().toLowerCase() === 'today');
                            const count = Number((row?.children[1]?.innerText || '').replace(/[^\d]/g, ''));
                            if (Number.isFinite(count) && count > beforeCount) return 'count';
                        }
                        return false;
                    }""",
                    arg={"beforeCount": before_count, "oldMessages": old_messages},
                    polling=100,
                    timeout=self.timeout_ms,
                )
                outcome = await result.json_value()
            except PlaywrightTimeoutError:
                if unsafe_url.is_set():
                    raise PoolPageError("NAIRATRADER_PASSWORD_URL_BLOCKED") from None
                raise PoolPageError("NAIRATRADER_SUBMISSION_UNCERTAIN") from None

            current_url = unquote(self.page.url).casefold()
            if password.casefold() in current_url:
                await self.page.evaluate(
                    "(url) => history.replaceState(null, '', url)",
                    POOL_URL,
                )
                raise PoolPageError("NAIRATRADER_PASSWORD_URL_BLOCKED")
            if unsafe_url.is_set():
                raise PoolPageError("NAIRATRADER_PASSWORD_URL_BLOCKED")
            if outcome == "error":
                raise PoolPageError("NAIRATRADER_SUBMISSION_REJECTED")
            if outcome not in {"success", "count"}:
                raise PoolPageError("NAIRATRADER_SUBMISSION_UNCERTAIN")
        finally:
            await self.page.unroute("**/*", route_guard)

    async def _fields(self) -> PoolFormFields:
        forms = self.page.locator("form")
        if await forms.count() != 1:
            raise PoolPageError("NAIRATRADER_FORM_CHANGED")
        form = forms.first
        inputs = form.locator('input.form-control:not([type="radio"])')
        if await inputs.count() != 4:
            raise PoolPageError("NAIRATRADER_FORM_CHANGED")
        login = inputs.nth(0)
        password = inputs.nth(1)
        if await login.get_attribute("required") is None:
            raise PoolPageError("NAIRATRADER_FORM_CHANGED")
        password_class = await password.get_attribute("class") or ""
        if "font-monospace" not in password_class:
            raise PoolPageError("NAIRATRADER_FORM_CHANGED")
        submit = form.get_by_role("button", name="Add to pool", exact=True)
        if await submit.count() != 1:
            raise PoolPageError("NAIRATRADER_FORM_CHANGED")
        return PoolFormFields(
            form=form,
            login=login,
            password=password,
            server=inputs.nth(2),
            sort_code=inputs.nth(3),
            submit=submit,
        )

    async def _account_size_radio(self, deposit: int) -> Locator:
        expected_amount = f"₦{deposit:,}"
        radios = self.page.locator(
            'form input[type="radio"][name="pool-create-account-size"]'
        )
        matches = []
        for index in range(await radios.count()):
            radio = radios.nth(index)
            label = await radio.evaluate(
                "input => input.labels && input.labels.length ? input.labels[0].innerText : ''"
            )
            if expected_amount in label:
                matches.append(radio)
        if len(matches) != 1:
            raise PoolPageError("NAIRATRADER_ACCOUNT_SIZE_UNAVAILABLE")
        return matches[0]

    async def _today_created_count(self) -> int | None:
        rows = self.page.locator("table tbody tr")
        for index in range(await rows.count()):
            cells = rows.nth(index).locator("td")
            if await cells.count() < 2:
                continue
            period = (await cells.nth(0).inner_text()).strip().casefold()
            if period != "today":
                continue
            digits = re.sub(r"\D", "", await cells.nth(1).inner_text())
            return int(digits) if digits else None
        return None

    async def _visible_feedback(self) -> list[str]:
        return await self.page.locator(
            '[role="alert"], [role="status"], .alert, .toast, .Toastify__toast'
        ).evaluate_all(
            """elements => elements.filter(element => {
                const rect = element.getBoundingClientRect();
                return !!rect.width && !!rect.height;
            }).map(element => (element.innerText || '').trim()).filter(Boolean)"""
        )

    def _submit_button(self) -> Locator:
        return self.page.get_by_role("button", name="Add to pool", exact=True)
