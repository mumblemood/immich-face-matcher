"""Randfälle der Oberfläche in einem echten Browser, gegen einen frisch gestarteten Dev-Server.

Aufruf: python -m tests.dev_server  (in einem zweiten Fenster), dann: python tests/ui_check_edge.py
Braucht: pip install playwright, Google Chrome unter /usr/bin/google-chrome.
"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = "http://localhost:8080/"
out = []


def check(name, cond):
    out.append(("ok  " if cond else "FAIL") + " " + name)


def count(page):
    return int(page.inner_text("#count"))


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
    page = b.new_context(viewport={"width": 1280, "height": 800}, locale="de-DE").new_page()
    page.goto(URL)
    page.wait_for_selector(".person")
    page.wait_for_timeout(500)
    start = count(page)

    # 1. Gehaltene Taste ordnet nur einmal zu
    for _ in range(4):
        page.keyboard.down("1")
    page.keyboard.up("1")
    page.wait_for_timeout(600)
    check(f"gehaltene Taste 1: genau eine Zuordnung ({start - count(page)})", count(page) == start - 1)

    # 2. Doppeltipp auf dieselbe Stelle ordnet nur einmal zu
    before = count(page)
    page.evaluate("document.querySelector('.person').click(); document.querySelector('.person').click();")
    page.wait_for_timeout(600)
    check(f"Doppeltipp: genau eine Zuordnung ({before - count(page)})", count(page) == before - 1)

    # 3. Verspätete Suchtreffer landen nicht beim nächsten Eintrag
    def slow(route):
        time.sleep(0.7)
        route.continue_()

    page.route("**/api/people*", slow)
    page.click("#search")
    page.keyboard.type("an")
    page.wait_for_timeout(250)                     # Anfrage ist unterwegs
    page.evaluate("document.querySelector('.person').click()")
    page.wait_for_timeout(1300)
    rows = page.locator(".person").count()
    check("Suchfeld ist leer", page.input_value("#search") == "")
    check(f"nächster Eintrag zeigt Vorschläge, keine alten Suchtreffer ({rows})",
          rows > 1 and page.locator(".person .percent").count() == rows)
    page.unroute("**/api/people*")
    page.locator("#search").blur()

    # 4. Rückgängig holt den Eintrag nach vorn
    label = page.inner_text("#face-label")
    page.wait_for_timeout(400)
    page.keyboard.press("1")
    page.wait_for_timeout(500)
    check("vor Zurück: anderer Eintrag", page.inner_text("#face-label") != label)
    page.keyboard.press("z")
    page.wait_for_timeout(900)
    check(f"Zurück zeigt den zurückgenommenen Eintrag ({page.inner_text('#face-label')})",
          page.inner_text("#face-label") == label)

    # 5. Gehaltenes Z nimmt nur einen Schritt zurück
    page.wait_for_timeout(400)
    page.keyboard.press("1")
    page.wait_for_timeout(500)
    page.keyboard.press("1")
    page.wait_for_timeout(500)
    before = count(page)
    for _ in range(4):
        page.keyboard.down("z")
    page.keyboard.up("z")
    page.wait_for_timeout(1500)
    check(f"gehaltenes Z: genau ein Schritt zurück ({count(page) - before})", count(page) == before + 1)

    # 6. Fehler beim Nachladen: kein Dauerfeuer
    hits = []

    def broken(route):
        hits.append(1)
        route.fulfill(status=503, content_type="application/json", body='{"error": "Die Immich-Datenbank antwortet gerade nicht."}')

    page.route("**/api/items*", broken)
    page.reload()
    page.wait_for_timeout(2500)
    check(f"Nachladen bei Fehler wird gebremst ({len(hits)} Anfragen in 2,5 s)", 1 <= len(hits) <= 2)
    check("Fehlermeldung beim Nachladen sichtbar", page.is_visible("#notice"))
    page.unroute("**/api/items*")
    page.wait_for_timeout(5000)
    check("erholt sich von selbst", page.is_visible("#work"))
    b.close()

print("\n".join(out))
sys.exit(1 if any(line.startswith("FAIL") for line in out) else 0)
