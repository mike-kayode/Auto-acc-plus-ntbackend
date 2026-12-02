import pytest

from browser import browser_manager


def test_macos_cdp_error_shows_zsh_launcher(monkeypatch):
    monkeypatch.setattr(browser_manager, "_cdp_ok", lambda _endpoint: False)
    monkeypatch.setattr(browser_manager.sys, "platform", "darwin")
    manager = browser_manager.BrowserManager("./browser_profile", 1000)

    with pytest.raises(RuntimeError) as error:
        manager._ensure_debugging()

    message = str(error.value)
    assert "./tools/launch_chrome_debug.sh" in message
    assert "python3 main.py" in message
    assert "powershell" not in message
