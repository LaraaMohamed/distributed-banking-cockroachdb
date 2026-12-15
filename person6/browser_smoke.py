import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
api = os.environ.get("DASHBOARD_API", "http://localhost:8000")
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1200, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto((root / "person6/Banking_Transfer_Interactive_Report.html").as_uri())
    expect(page.locator("#topic")).to_have_text("Trace a transfer")
    page.get_by_role("button", name="The database transaction committed", exact=True).click()
    expect(page.locator("#feedback")).to_contain_text("Correct")
    page.get_by_role("button", name="Compare concurrent inserts", exact=True).click()
    expect(page.get_by_text("Recorded throughput comparison", exact=True)).to_be_visible()
    page.get_by_role("button", name="Splitting worked; throughput effect was mixed").click()
    expect(page.locator("#feedback")).to_contain_text("Correct")
    page.get_by_role("button", name="Meet the six project roles").click()
    page.get_by_role("button", name="Person 6", exact=True).click()
    expect(page.locator("#topic")).to_contain_text("range distribution")
    expect(page.get_by_role("button", name="distribution_lab.py", exact=False).first).to_be_visible()
    page.screenshot(path="person6/ci-evidence/interactive-report.png", full_page=True)
    assert not errors, errors
    if os.getenv("TEST_LIVE_DASHBOARD") == "1":
        page.goto(api + "/dashboard")
        expect(page.locator("#sample")).to_contain_text("Sample:", timeout=30000)
        expect(page.locator("#error")).to_have_text("")
        expect(page.locator("#nodes .node")).to_have_count(3)
        expect(page.locator("#ranges tr")).to_have_count(4)
        page.screenshot(path="person6/ci-evidence/dashboard.png", full_page=True)
        assert not errors, errors
    browser.close()
