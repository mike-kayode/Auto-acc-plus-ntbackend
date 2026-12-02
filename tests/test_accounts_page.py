import asyncio
from pathlib import Path

import pytest

from pages.accounts_page import AccountsPage


async def _open(tmp_path: Path):
    from playwright.async_api import async_playwright

    playwright = await async_playwright().start()
    browser = None
    for kwargs in ({"channel": "chrome"}, {}):
        try:
            browser = await playwright.chromium.launch(headless=True, **kwargs)
            break
        except Exception:
            continue
    if browser is None:
        await playwright.stop()
        pytest.skip("no usable browser (need Google Chrome or `playwright install chromium`)")

    page = await browser.new_page()
    html = """<!DOCTYPE html>
    <html><body>
      <h1>My accounts</h1>
      <div role="group">
        <button aria-pressed="true" id="real">Real</button>
        <button aria-pressed="false" id="demo">Demo</button>
      </div>
      <button id="create">Create account</button>
      <script>
        const real = document.querySelector('#real');
        const demo = document.querySelector('#demo');
        demo.addEventListener('click', () => {
          real.setAttribute('aria-pressed', 'false');
          demo.setAttribute('aria-pressed', 'true');
        });
        document.querySelector('#create').addEventListener('click', () => {
          history.pushState({}, '', '?server=' +
            (demo.getAttribute('aria-pressed') === 'true' ? 'demo' : 'real'));
          document.body.insertAdjacentHTML('beforeend', '<h2>Professional accounts</h2>');
        });
      </script>
    </body></html>"""
    target = tmp_path / "accounts.html"
    target.write_text(html, encoding="utf-8")
    await page.goto(target.as_uri())
    return playwright, browser, page


def test_current_accounts_page_selects_demo_before_opening_account(tmp_path: Path) -> None:
    async def scenario() -> None:
        playwright, browser, page = await _open(tmp_path)
        try:
            accounts = AccountsPage(page, timeout_ms=4000)
            await accounts.wait_until_loaded()
            await accounts.select_demo()
            await accounts.open_new_account()
            assert page.url.endswith("?server=demo")
        finally:
            await browser.close()
            await playwright.stop()

    asyncio.run(scenario())
