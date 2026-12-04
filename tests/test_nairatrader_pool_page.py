import asyncio

import pytest
from playwright.async_api import async_playwright

from pages.nairatrader_pool_page import NairaTraderPoolPage, POOL_URL, PoolPageError


def _form_html(submit_script: str, include_500k: bool = True) -> str:
    fifty_hundred_thousand = (
        '<label><input type="radio" name="pool-create-account-size" value="26">'
        "Trade Currencies, Metals & Cryptos Only (₦500,000) — 76 left</label>"
        if include_500k
        else ""
    )
    return f"""<!doctype html>
    <html><body>
      <form method="get" class="row g-3 mb-4" onsubmit="event.preventDefault()">
        <div class="col-md-6"><label>MT5 login (account number)</label>
          <input class="form-control" type="text" required></div>
        <div class="col-md-6"><label>MT5 password</label>
          <div class="input-group"><input class="form-control font-monospace" type="text"
            value="test-only-password"><button type="button">Copy</button></div></div>
        <div>{fifty_hundred_thousand}
          <label><input type="radio" name="pool-create-account-size" value="20">
          Trade Currencies, Metals & Cryptos Only (₦1,500,000) — 1372 left</label>
        </div>
        <div class="col-md-6"><label>Server</label><input class="form-control" type="text"></div>
        <div class="col-md-4"><label>Sort code (optional)</label><input class="form-control" type="text"></div>
        <button type="submit">Add to pool</button>
      </form>
      <div role="status"></div>
      <table><tbody><tr><td>Today</td><td id="today-count">5</td></tr></tbody></table>
      <script>{submit_script}</script>
    </body></html>"""


async def _open_page(html: str):
    playwright = await async_playwright().start()
    browser = None
    for options in ({"channel": "chrome"}, {}):
        try:
            browser = await playwright.chromium.launch(headless=True, **options)
            break
        except Exception:
            continue
    if browser is None:
        await playwright.stop()
        pytest.skip("no usable browser (need Google Chrome or `playwright install chromium`)")
    context = await browser.new_context()

    async def serve(route):
        await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)

    await context.route("https://nairatrader.ng/**", serve)
    page = await context.new_page()
    await page.goto(POOL_URL)
    return playwright, browser, page


async def _close(playwright, browser) -> None:
    await browser.close()
    await playwright.stop()


def test_pool_page_uses_generated_password_and_submits_once():
    async def scenario() -> None:
        html = _form_html(
            """const form = document.querySelector('form');
            form.addEventListener('submit', event => {
              event.preventDefault();
              const inputs = form.querySelectorAll('input.form-control');
              window.submittedCorrectly =
                inputs[0].value === '123456789' &&
                inputs[1].value === 'test-only-password' &&
                form.querySelector('input[value="26"]').checked &&
                inputs[2].value === 'Exness-MT5Trial' &&
                inputs[3].value === 'sort-code-test';
              window.submitCount = (window.submitCount || 0) + 1;
              document.querySelector('[role="status"]').textContent = 'Account added successfully';
              document.querySelector('#today-count').textContent = '6';
              form.reset();
            });"""
        )
        playwright, browser, page = await _open_page(html)
        try:
            pool = NairaTraderPoolPage(page, timeout_ms=1000)
            password = await pool.get_generated_password()
            await pool.submit_account(
                "123456789",
                password,
                500_000,
                "Exness-MT5Trial",
                "sort-code-test",
            )
            assert await page.evaluate("window.submittedCorrectly") is True
            assert await page.evaluate("window.submitCount") == 1
            assert await page.locator("form input.font-monospace").input_value() == password
            assert "test-only-password" not in page.url
        finally:
            await _close(playwright, browser)

    asyncio.run(scenario())


def test_pool_page_blocks_password_in_get_url_and_does_not_retry():
    async def scenario() -> None:
        html = _form_html(
            """document.querySelector('form').addEventListener('submit', event => {
              event.preventDefault();
              const password = document.querySelector('input.font-monospace').value;
              window.location.href = '/admin/data-mirror?password=' + encodeURIComponent(password);
            });"""
        )
        playwright, browser, page = await _open_page(html)
        try:
            pool = NairaTraderPoolPage(page, timeout_ms=100)
            with pytest.raises(PoolPageError, match="NAIRATRADER_PASSWORD_URL_BLOCKED") as error:
                await pool.submit_account("123456789", "test-only-password", 500_000, None)
            assert "test-only-password" not in str(error.value)
            assert "test-only-password" not in page.url
            assert await page.locator("form input.font-monospace").input_value() == "test-only-password"
        finally:
            await _close(playwright, browser)

    asyncio.run(scenario())


def test_pool_page_rejects_password_changed_since_capture():
    async def scenario() -> None:
        playwright, browser, page = await _open_page(
            _form_html("window.submitCount = 0;")
        )
        try:
            pool = NairaTraderPoolPage(page, timeout_ms=1000)
            with pytest.raises(PoolPageError, match="NAIRATRADER_GENERATED_PASSWORD_CHANGED"):
                await pool.submit_account("123456789", "different-password", 500_000, None)
            assert await page.evaluate("window.submitCount") == 0
        finally:
            await _close(playwright, browser)

    asyncio.run(scenario())


def test_pool_page_stops_before_submit_when_account_size_is_unavailable():
    async def scenario() -> None:
        playwright, browser, page = await _open_page(
            _form_html("window.submitCount = 0;", include_500k=False)
        )
        try:
            pool = NairaTraderPoolPage(page, timeout_ms=1000)
            with pytest.raises(PoolPageError, match="NAIRATRADER_ACCOUNT_SIZE_UNAVAILABLE"):
                await pool.ensure_account_size_available(500_000)
            assert await page.evaluate("window.submitCount") == 0
        finally:
            await _close(playwright, browser)

    asyncio.run(scenario())
