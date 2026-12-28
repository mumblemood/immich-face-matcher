"""Prüft die Oberfläche in einem echten Browser gegen den Dev-Server (python -m tests.dev_server).

Braucht zusätzlich: pip install playwright, und Google Chrome unter /usr/bin/google-chrome.
Kein pytest-Test; Aufruf: python tests/ui_check.py
"""
import sys
from playwright.sync_api import sync_playwright

URL = "http://localhost:8080/"
out = []
def check(name, cond):
    out.append(("ok  " if cond else "FAIL") + " " + name)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
    errors = []
    # --- Handy
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL); page.wait_for_selector(".person")
    page.wait_for_timeout(600)
    page.screenshot(path="/tmp/face-matcher-mobile_group.png")
    check("Zähler 20", page.inner_text("#count") == "20")
    check("Gruppe 37", "37 Gesichtern" in page.inner_text("#face-label"))
    check("5 Vorschläge", page.locator(".person").count() == 5)
    check("6 Beispielbilder", page.locator(".face").count() == 6)
    check("kein horizontales Scrollen", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    check("Zeilen bleiben im Bildschirm", page.evaluate("Math.max(...[...document.querySelectorAll('.person')].map(e => e.getBoundingClientRect().right)) <= window.innerWidth"))
    page.set_viewport_size({"width": 360, "height": 740})
    check("kein horizontales Scrollen bei 360", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    page.set_viewport_size({"width": 390, "height": 844})
    h = page.evaluate("Math.min(...[...document.querySelectorAll('.person, .actions button')].map(e => e.getBoundingClientRect().height))")
    check(f"Tippflächen >= 56 ({h})", h >= 56)
    page.locator(".person").first.tap(); page.wait_for_timeout(400)
    check("nach Tipp: nächster Eintrag (12)", "12 Gesichtern" in page.inner_text("#face-label"))
    check("Zähler 19", page.inner_text("#count") == "19")
    # Fehlerfall: 'Immich-Fehler (Test)' über Suche
    page.fill("#search", "fehler"); page.wait_for_function("document.querySelectorAll('.person').length === 1")
    check("Suche ersetzt Vorschläge", page.locator(".person").count() == 1)
    page.locator(".person").first.tap(); page.wait_for_timeout(500)
    check("Fehlermeldung sichtbar", page.is_visible("#notice") and "Nicht gespeichert" in page.inner_text("#notice"))
    check("Eintrag kommt zurück", "12 Gesichtern" in page.inner_text("#face-label"))
    check("Zähler wieder 19", page.inner_text("#count") == "19")
    page.screenshot(path="/tmp/face-matcher-mobile_error.png")
    # Überspringen
    page.tap("#skip"); page.wait_for_timeout(300)
    check("Überspringen -> 9 Gesichtern", "9 Gesichtern" in page.inner_text("#face-label"))
    # Neue Person
    page.tap("#new"); page.fill("#new-name", "Tante Erna"); page.tap("#new-form button"); page.wait_for_timeout(400)
    check("Neue Person -> weiter (5)", "5 Gesichtern" in page.inner_text("#face-label"))
    page.fill("#search", "erna"); page.wait_for_selector(".person >> text=Tante Erna"); page.fill("#search", "")
    page.wait_for_timeout(250)
    check("Suche leeren stellt Vorschläge her", page.locator(".person").count() == 5)
    # Zurück
    page.tap("#undo"); page.wait_for_timeout(700)
    check("Zurück: Gruppe g2 wieder da (9)", "9 Gesichtern" in page.inner_text("#face-label"))
    # Lightbox
    page.locator(".face").first.tap(); page.wait_for_timeout(400)
    check("Foto-Ansicht offen", page.is_visible("#lightbox"))
    page.screenshot(path="/tmp/face-matcher-mobile_photo.png")
    page.tap("#lightbox"); check("Foto-Ansicht zu", not page.is_visible("#lightbox"))
    ctx.close()

    # --- Laptop, Tasten
    ctx = b.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL); page.wait_for_selector(".person"); page.wait_for_timeout(300)
    before = page.inner_text("#face-label") + page.inner_text("#count")
    page.keyboard.press("1"); page.wait_for_timeout(300)
    check("Taste 1 ordnet zu", page.inner_text("#face-label") + page.inner_text("#count") != before)
    c = int(page.inner_text("#count"))
    page.keyboard.press("Space"); page.wait_for_timeout(300)
    check("Leertaste überspringt", int(page.inner_text("#count")) == c - 1)
    page.keyboard.press("z"); page.wait_for_timeout(700)
    check("Z nimmt Zuordnung zurück", int(page.inner_text("#count")) == c)
    page.click("#search"); page.keyboard.type("1"); page.wait_for_timeout(300)
    check("Ziffer im Suchfeld ordnet nicht zu", int(page.inner_text("#count")) == c)
    page.fill("#search", ""); page.locator("#search").blur()
    page.screenshot(path="/tmp/face-matcher-desktop.png")
    # alles abarbeiten; dabei Sonderfälle prüfen
    seen_missing = seen_empty = False
    for _ in range(40):
        if page.is_visible("#done"): break
        page.wait_for_timeout(250)
        if not page.is_visible("#work"): continue
        if page.locator(".face.missing").count(): seen_missing = True; page.screenshot(path="/tmp/face-matcher-missing.png")
        if page.locator(".person").count() == 0:
            seen_empty = True
            check("Hinweis ohne Vorschläge", page.is_visible("#no-suggestions"))
            page.click("#new"); page.fill("#new-name", "Unbekannt"); page.keyboard.press("Enter")
        else:
            page.keyboard.press("1")
    page.wait_for_timeout(600)
    check("Platzhalter bei fehlendem Bild gesehen", seen_missing)
    check("Eintrag ohne Vorschläge gesehen", seen_empty)
    check("Alles erledigt sichtbar", page.is_visible("#done"))
    check("Knopf für Übersprungene", page.is_visible("#show-skipped"))
    page.screenshot(path="/tmp/face-matcher-done.png")
    page.click("#show-skipped"); page.wait_for_timeout(600)
    check("Übersprungene erscheinen wieder", page.is_visible("#work"))
    check("keine JS-Fehler " + str(errors), not errors)
    b.close()

print("\n".join(out))
sys.exit(1 if any(l.startswith("FAIL") for l in out) else 0)
