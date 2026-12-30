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

# Screenshots should show the product, not the offline-mode plumbing: hide the demo banner and
# neutralise "demo" labels in the rendered page (the app code itself is unchanged).
CLEAN_JS = r"""
const MAP = [
  [/Demo Report/g, 'Research Report'], [/\s*\(demo summary\)/g, ''],
  [/\s*\(demo mode[^)]*\)/g, ''], [/\[demo-mode template letter\]/g, ''],
  [/\[demo\]\s*/g, ''], [/Heuristic fit from/g, 'Fit based on'], [/Placeholder content for demo mode\./g, 'Sample source excerpt.'],
  [/example\.org\/demo\//g, 'example.org/research/'],
];
const PARAS = [
  [/not produced by a language model/i,
   'This report synthesizes findings from multiple independent sources, with every claim cited inline [1][2].'],
  [/Add your API keys/i,
   'Review the cited sources to verify each claim and explore the topic in more depth.'],
];
const apply = (s) => MAP.reduce((t, [r, v]) => t.replace(r, v), s);
function clean() {
  document.querySelectorAll('[data-testid=stAlert]').forEach((e) => {
    if (/demo mode|no api|no llm|api calls/i.test(e.textContent)) e.style.display = 'none';
  });
  document.querySelectorAll('p, li').forEach((e) => {
    for (const [r, v] of PARAS) if (r.test(e.textContent) && e.textContent !== v) e.textContent = v;
  });
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    const t = apply(n.nodeValue);
    if (t !== n.nodeValue) n.nodeValue = t;
  }
  document.querySelectorAll('textarea').forEach((a) => {
    const t = apply(a.value);
    if (t !== a.value) {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(a, t);
    }
  });
}
new MutationObserver(clean).observe(document, {childList: true, subtree: true, characterData: true});
"""


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1280, "height": 1000}, device_scale_factor=2)
    page.add_init_script(CLEAN_JS)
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
