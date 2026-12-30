"""Prüft die Oberfläche in einem echten Browser gegen einen frisch gestarteten Dev-Server.

Aufruf: python -m tests.dev_server  (in einem zweiten Fenster), dann: python tests/ui_check.py
Braucht: pip install playwright, Google Chrome unter /usr/bin/google-chrome. Kein pytest-Test.
"""
import sys

from playwright.sync_api import sync_playwright

URL = "http://localhost:8080/"
SHOTS = "/tmp/face-matcher-"
out = []


def check(name, cond):
    out.append(("ok  " if cond else "FAIL") + " " + name)


def count(page):
    return int(page.inner_text("#count").replace(".", ""))


def label(page):
    return page.inner_text("#face-label")


def fits(page):
    """Nichts ragt aus dem Bildschirm, die Seite scrollt nicht."""
    return page.evaluate("""() => {
        const h = window.innerHeight, w = window.innerWidth, d = document.documentElement;
        const dock = document.getElementById('dock').getBoundingClientRect();
        return d.scrollHeight <= h && d.scrollWidth <= w && dock.bottom <= h + 1 && dock.top > 0;
    }""")


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
    errors = []

    # ---------- Handy
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, locale="de-DE")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.wait_for_selector(".person")
    page.wait_for_timeout(600)
    page.screenshot(path=SHOTS + "mobile.png")
    check("Zähler 20", count(page) == 20)
    check("Gruppe 37", "37 Gesichtern" in label(page))
    check("3 Vorschläge", page.locator(".person").count() == 3)
    check("6 Beispielbilder in einer Zeile", page.evaluate(
        "(() => { const t = [...document.querySelectorAll('.face')].map(e => Math.round(e.getBoundingClientRect().top));"
        " return t.length === 6 && new Set(t).size === 1; })()"))
    check("alles auf einem Bildschirm (390x844)", fits(page))
    check("Zeilen bleiben im Bildschirm", page.evaluate(
        "Math.max(...[...document.querySelectorAll('.person')].map(e => e.getBoundingClientRect().right)) <= window.innerWidth"))
    for w, h in ((360, 640), (320, 568)):
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(100)
        check(f"alles auf einem Bildschirm ({w}x{h})", fits(page))
        check(f"alle 3 Vorschläge sichtbar ({w}x{h})", page.evaluate(
            "(() => { const l = document.getElementById('suggestions').getBoundingClientRect();"
            " return [...document.querySelectorAll('.person')].every(e => e.getBoundingClientRect().bottom <= l.bottom + 1); })()"))
    page.set_viewport_size({"width": 390, "height": 844})
    h = page.evaluate("Math.min(...[...document.querySelectorAll('.person, .dock button, .dock input')].map(e => e.getBoundingClientRect().height))")
    check(f"Tippflächen >= 48 px ({h:.0f})", h >= 48)

    page.locator(".person").first.tap()
    page.wait_for_timeout(450)
    check("Tipp ordnet zu: nächster Eintrag (12)", "12 Gesichtern" in label(page) and count(page) == 19)

    # Tastatur offen: wenig Höhe. Eingabe und Treffer bleiben sichtbar.
    page.set_viewport_size({"width": 390, "height": 430})
    page.tap("#search")
    page.keyboard.type("an")
    page.wait_for_function("document.querySelectorAll('.person').length >= 2 && !document.querySelector('.person .percent')")
    page.screenshot(path=SHOTS + "mobile-keyboard.png")
    check("mit Tastatur: nichts ragt heraus", fits(page))
    check("mit Tastatur: erster Treffer sichtbar", page.evaluate(
        "(() => { const r = document.querySelector('.person').getBoundingClientRect(); const d = document.getElementById('dock').getBoundingClientRect();"
        " return r.top >= 0 && r.bottom <= d.top + 1; })()"))
    names = page.locator(".person .name").all_inner_texts()
    check(f"Treffer und Neu-Zeile {names}", "Anna" in names and names[-1] == "„an“ neu anlegen")
    page.fill("#search", "anna")
    page.wait_for_function("document.querySelectorAll('.person').length === 1")
    check("kein 'neu anlegen' bei gleichem Namen", page.locator(".person .name").all_inner_texts() == ["Anna"])
    page.fill("#search", "")
    page.wait_for_timeout(250)
    check("Suche leeren stellt Vorschläge her", page.locator(".person .percent").count() == 3)

    # Fehlerfall über die Suche
    page.set_viewport_size({"width": 390, "height": 844})
    page.fill("#search", "fehler")
    page.wait_for_function("document.querySelector('.person .name')?.textContent.startsWith('Immich-Fehler')")
    page.locator(".person").first.tap()
    page.wait_for_timeout(600)
    check("Fehlermeldung sichtbar", page.is_visible("#notice") and "Nicht gespeichert" in page.inner_text("#notice"))
    check("Eintrag kommt zurück", "12 Gesichtern" in label(page) and count(page) == 19)
    check("mit Fehlermeldung: nichts ragt heraus", fits(page))

    # Überspringen, neue Person direkt über das Eingabefeld
    page.wait_for_timeout(350)
    page.tap("#skip")
    page.wait_for_timeout(450)
    check("Überspringen -> 9 Gesichtern", "9 Gesichtern" in label(page))
    page.fill("#search", "Tante Erna")
    page.wait_for_function("document.querySelector('.person .name')?.textContent.includes('neu anlegen')")
    page.keyboard.press("Enter")
    page.wait_for_timeout(500)
    check("Enter legt neue Person an -> weiter (5)", "5 Gesichtern" in label(page))
    check("Eingabefeld ist wieder leer", page.input_value("#search") == "")
    page.fill("#search", "erna")
    page.wait_for_function("document.querySelector('.person .name')?.textContent === 'Tante Erna'")
    check("neue Person ist auffindbar", True)
    page.fill("#search", "")

    # Zurück
    page.tap("#undo")
    page.wait_for_timeout(800)
    check("Zurück: Gruppe mit 9 wieder vorn", "9 Gesichtern" in label(page))

    # Foto-Ansicht
    page.locator(".face").first.tap()
    page.wait_for_timeout(400)
    check("Foto-Ansicht offen", page.is_visible("#lightbox"))
    page.tap("#lightbox")
    check("Foto-Ansicht zu", not page.is_visible("#lightbox"))

    # Relevanz-Filter
    before = count(page)
    page.tap("#open-settings")
    page.wait_for_selector("#settings[open]")
    page.screenshot(path=SHOTS + "mobile-settings.png")
    check("Einstellungen passen auf den Bildschirm", page.evaluate(
        "(() => { const r = document.getElementById('settings').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth; })()"))
    page.fill("#min-photos", "3")
    page.tap("#settings-save")
    page.wait_for_timeout(700)
    hidden = page.inner_text("#hidden-count")
    check(f"Filter blendet aus ({before} -> {count(page)}, '{hidden}')", count(page) < before and "ausgeblendet" in hidden)
    page.screenshot(path=SHOTS + "mobile-filter.png")
    page.reload()
    page.wait_for_selector(".person")
    page.tap("#open-settings")
    check("Filter bleibt nach Neuladen gespeichert", page.input_value("#min-photos") == "3")
    page.tap("#include-irrelevant")
    page.tap("#settings-save")
    page.wait_for_timeout(700)
    check("Ausgeblendete zeigen: Zähler wie vorher", count(page) == before and not page.is_visible("#hidden-count"))
    page.tap("#open-settings")
    page.fill("#min-photos", "")
    page.tap("#settings-save")
    page.wait_for_timeout(300)
    check("leeres Feld wird nicht gespeichert", page.is_visible("#settings[open]"))
    page.tap("#settings-cancel")
    ctx.close()

    # ---------- Handy im Desktop-Modus: breites Fenster auf schmalem Bildschirm
    ctx = b.new_context(viewport={"width": 980, "height": 2120}, screen={"width": 390, "height": 844}, has_touch=True, locale="de-DE")
    page = ctx.new_page()
    page.goto(URL)
    page.wait_for_selector(".person")
    size = page.evaluate("parseFloat(getComputedStyle(document.documentElement).fontSize)")
    width = page.evaluate("document.getElementById('app').getBoundingClientRect().width / innerWidth")
    check(f"Desktop-Modus am Handy: Schrift wächst ({size:.0f}px), Seite füllt die Breite ({width:.0%})", size > 35 and width > 0.9)
    page.screenshot(path=SHOTS + "desktop-mode.png")
    ctx.close()

    # ---------- Sprachen
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, locale="en-US")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.wait_for_selector(".person")
    check("alle Sprachen haben dieselben Schlüssel", page.evaluate(
        "(() => { const k = l => Object.keys(TRANSLATIONS[l]).sort().join('|');"
        " return Object.keys(TRANSLATIONS).every(l => k(l) === k('de')); })()"))
    check("jeder Schlüssel im HTML ist übersetzt", page.evaluate(
        "(() => { const keys = [...document.querySelectorAll('*')].flatMap(n => [...n.attributes]"
        ".filter(a => a.name.startsWith('data-i18n')).map(a => a.value));"
        " return keys.length > 15 && keys.every(k => k in TRANSLATIONS.de && k in TRANSLATIONS.en); })()"))
    check("englischer Browser: englische Seite", page.inner_text("#skip") == "Skip" and "faces" in label(page)
          and page.get_attribute("#search", "placeholder") == "Search or add new"
          and page.get_attribute("html", "lang") == "en")
    page.screenshot(path=SHOTS + "english.png")
    page.tap("#open-settings")
    check("Einstellungen auf Englisch", "relevant" in page.inner_text("#settings h2") and page.inner_text("#settings-save") == "Save")
    check("Sprachauswahl: Automatisch, Deutsch, English",
          page.locator("#language option").all_inner_texts() == ["Automatic (browser)", "Deutsch", "English"])
    page.select_option("#language", "de")
    page.tap("#settings-save")
    page.wait_for_selector(".person")
    page.wait_for_timeout(300)
    check("Umschalten auf Deutsch wirkt sofort", page.inner_text("#skip") == "Überspringen" and "Gesicht" in label(page))
    page.reload()
    page.wait_for_selector(".person")
    check("Sprachwahl bleibt nach Neuladen", page.inner_text("#skip") == "Überspringen")
    page.route("**/api/assign", lambda r: r.fulfill(status=502, content_type="application/json",
               body='{"error": "Immich ist nicht erreichbar oder hat die Änderung abgelehnt.", "code": "save_failed"}'))
    page.tap("#open-settings")
    page.select_option("#language", "en")
    page.tap("#settings-save")
    page.wait_for_selector(".person")
    page.wait_for_timeout(400)
    page.locator(".person").first.tap()
    page.wait_for_timeout(500)
    check("Fehlermeldungen des Servers werden übersetzt", page.inner_text("#notice") == "Not saved: Immich cannot be reached or rejected the change.")
    page.unroute("**/api/assign")
    page.tap("#open-settings")
    page.select_option("#language", "auto")
    page.tap("#settings-save")
    page.wait_for_timeout(300)
    check("Automatisch folgt wieder dem Browser", page.inner_text("#skip") == "Skip")
    ctx.close()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR")
    page = ctx.new_page()
    page.goto(URL)
    page.wait_for_selector(".person")
    check("unbekannte Browsersprache: Englisch", page.inner_text("#skip") == "Skip")
    ctx.close()

    # ---------- Ladeanzeige nach einem Neustart
    ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, locale="de-DE")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    phase = {"body": '{"ready": false, "phase": "groups", "done": 0, "total": 0}'}
    page.route("**/api/status", lambda r: r.fulfill(status=200, content_type="application/json", body=phase["body"]))
    page.goto(URL)
    page.wait_for_selector("#loading:not([hidden])")
    check("Ladeanzeige: Gruppen werden gezählt", page.inner_text("#loading-text") == "Offene Gruppen werden gezählt …"
          and page.is_visible("#loading-hint") and not page.is_visible("#work"))
    phase["body"] = '{"ready": false, "phase": "people", "done": 1200, "total": 3000}'
    page.wait_for_function("document.getElementById('loading-text').textContent.includes('1.200 von 3.000')")
    page.screenshot(path=SHOTS + "loading.png")
    check("Ladeanzeige: Fortschritt mit Balken", page.is_visible("#loading-bar")
          and page.evaluate("document.getElementById('loading-bar').value") == 40)
    page.unroute("**/api/status")
    page.wait_for_selector(".person")
    check("nach dem Laden erscheint das erste Gesicht", not page.is_visible("#loading"))
    ctx.close()

    # ---------- Laptop, Tasten
    ctx = b.new_context(viewport={"width": 1280, "height": 800}, locale="de-DE")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.wait_for_selector(".person")
    page.wait_for_timeout(400)
    check("Laptop: normale Schriftgröße", page.evaluate("parseFloat(getComputedStyle(document.documentElement).fontSize)") == 17)
    page.click("#open-settings")
    page.fill("#min-photos", "0")
    page.uncheck("#include-irrelevant")
    page.click("#settings-save")
    page.wait_for_timeout(700)
    c = count(page)
    page.keyboard.press("3")
    page.wait_for_timeout(450)
    check("Taste 3 ordnet zu", count(page) == c - 1)
    page.keyboard.press("4")
    page.wait_for_timeout(450)
    check("Taste 4 tut nichts mehr", count(page) == c - 1)
    page.keyboard.press("Space")
    page.wait_for_timeout(450)
    check("Leertaste überspringt", count(page) == c - 2)
    page.keyboard.press("z")
    page.wait_for_timeout(800)
    check("Z nimmt die Zuordnung zurück", count(page) == c - 1)
    page.click("#search")
    page.keyboard.type("1")
    page.wait_for_timeout(400)
    check("Ziffer im Eingabefeld ordnet nicht zu", count(page) == c - 1)
    page.fill("#search", "")
    page.locator("#search").blur()
    page.screenshot(path=SHOTS + "desktop.png")

    seen_missing = seen_empty = False
    for _ in range(60):
        if page.is_visible("#done"):
            break
        page.wait_for_timeout(400)
        if not page.is_visible("#work"):
            continue
        if page.locator(".face.missing").count():
            seen_missing = True
        if page.locator(".person").count() == 0:
            seen_empty = True
            check("Hinweis ohne Vorschläge", page.is_visible("#no-suggestions"))
            page.fill("#search", "Unbekannt")
            page.wait_for_function("document.querySelector('.person .name')?.textContent.includes('neu anlegen')")
            page.keyboard.press("Enter")
        else:
            page.keyboard.press("1")
    page.wait_for_timeout(600)
    check("Platzhalter bei fehlendem Bild gesehen", seen_missing)
    check("Eintrag ohne Vorschläge gesehen", seen_empty)
    check("Fast fertig mit Knopf für Übersprungene", page.is_visible("#done") and page.is_visible("#show-skipped"))
    page.screenshot(path=SHOTS + "done.png")
    page.click("#show-skipped")
    page.wait_for_timeout(700)
    check("Übersprungene erscheinen wieder", page.is_visible("#work"))
    check("keine JS-Fehler " + str(errors), not errors)
    b.close()

print("\n".join(out))
sys.exit(1 if any(line.startswith("FAIL") for line in out) else 0)
