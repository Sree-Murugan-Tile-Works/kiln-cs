"""One real Chrome for the whole test run.

Duct Studio's and Scan Studio's browser tests share this fixture: Playwright's sync API can only be started once per
process, so a fixture in each folder made the second folder's browser tests error when the whole suite ran together.
Browser tests are skipped when Playwright or Chrome is not available."""
import pytest

SOFTWARE_GL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]  # WebGL without a GPU


@pytest.fixture(scope="session")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        try:
            instance = playwright.chromium.launch(channel="chrome", args=SOFTWARE_GL)
        except Exception as exc:  # no Chrome installed
            pytest.skip(f"Chrome not available: {exc}")
        yield instance
        instance.close()
