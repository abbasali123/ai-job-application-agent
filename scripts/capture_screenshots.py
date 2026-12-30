"""Regenerate README screenshots from the Streamlit UI in demo mode.

Requires (not a project dependency):  pip install playwright   and Google Chrome installed.
Usage:
  rm -f /tmp/shots.db
  DEMO_MODE=true DATABASE_URL=sqlite:////tmp/shots.db \
      streamlit run src/job_agent/ui/app.py --server.port 8599 &
  python scripts/capture_screenshots.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
RESUME = ROOT / "data" / "sample" / "sample_resume.md"
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1280, "height": 1000}, device_scale_factor=2)
    page.goto("http://localhost:8599")
    page.get_by_text("AI Job Application Agent").first.wait_for()
    page.wait_for_timeout(1000)
    page.screenshot(path=OUT / "01-home.png")

    page.locator("input[type=file]").set_input_files(str(RESUME))
    page.get_by_role("button", name="Parse resume").click()
    page.get_by_text("Jordan Rivera").first.wait_for(timeout=30000)
    page.wait_for_timeout(800)
    page.screenshot(path=OUT / "02-resume.png")

    page.get_by_role("tab", name="🔎 Search & Matches").click()
    page.get_by_role("button", name="Search jobs").click()
    page.get_by_text("Lumen AI").first.wait_for(timeout=30000)
    page.get_by_text("Lumen AI").first.click()
    page.wait_for_timeout(800)
    page.screenshot(path=OUT / "03-matches.png")

    page.get_by_role("button", name="✍️ Prepare materials").first.click()
    page.wait_for_timeout(2000)
    page.get_by_role("tab", name="📋 Tracker").click()
    page.get_by_text("DRAFTED").first.wait_for(timeout=30000)
    page.wait_for_timeout(800)
    page.screenshot(path=OUT / "04-tracker-approval.png", full_page=True)

    page.get_by_role("button", name="✅ Approve").click()
    page.get_by_text("Approved. Submit it yourself").wait_for(timeout=30000)
    page.wait_for_timeout(500)
    page.screenshot(path=OUT / "05-approved.png", full_page=True)

    page.get_by_role("tab", name="🔔 Alerts").click()
    page.get_by_label("Alert title").fill("Data Engineer")
    page.get_by_label("Alert title").press("Enter")
    page.wait_for_timeout(1500)  # let the rerun triggered by Enter settle
    page.get_by_role("button", name="➕ Save alert").click()
    page.get_by_text("never run").wait_for(timeout=30000)
    page.get_by_role("button", name="▶️ Run alerts now").wait_for()
    page.get_by_role("button", name="▶️ Run alerts now").click()
    page.get_by_text("new match(es)").wait_for(timeout=30000)
    page.wait_for_timeout(500)
    page.screenshot(path=OUT / "06-alerts.png")
    browser.close()
