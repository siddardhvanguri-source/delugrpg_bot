import nodriver as uc
import asyncio
import random
import os
import shlex
import sys
import shutil
import tempfile
import io
import signal
import pytesseract
from PIL import Image
import csv

# ── CONFIG ──────────────────────────────────────────────────────────────────
RARE_KEYWORDS = [
    "legendary", "shiny", "retro", "custom",
    "mirage", "chrome", "negative", "ghost"
]
NOTIFY_KEYWORDS = ["legendary", "shiny"]

CSV_FILE = "encounter_log.csv"

# Load legendary Pokémon list
LEGENDARY_POKEMON = set()
legendary_csv = "/Users/siddardh/Downloads/full_delugerpg_legendary_list.csv"
try:
    with open(legendary_csv, 'r') as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if row:
                LEGENDARY_POKEMON.add(row[0].strip().lower())
    print(f"[config] Loaded {len(LEGENDARY_POKEMON)} legendaries from CSV")
except Exception as e:
    print(f"[config] Could not load legendary list: {e}")

# Movement config
MIN_STEP_DELAY  = 0.9
MAX_STEP_DELAY  = 1.8
FOCUS_CLICK_X   = 400
FOCUS_CLICK_Y   = 400
LONG_BREAK_MIN  = 5.0
LONG_BREAK_MAX  = 10.0
LONG_BREAK_PROB = 0.06

# ── GLOBALS ──────────────────────────────────────────────────────────────────
_paused     = False
_stop       = False
_step       = 0


# ── SIGNAL HANDLING (Ctrl+C = pause/resume, Ctrl+\ = quit) ──────────────────
def _handle_sigint(sig, frame):
    global _paused, _stop
    if not _paused:
        _paused = True
        print("\n\n[⏸  PAUSED]  Press Ctrl+C again to RESUME, or Ctrl+\\ to QUIT.\n")
    else:
        _paused = False
        print("\n[▶  RESUMED]\n")

def _handle_sigquit(sig, frame):
    global _stop
    _stop = True
    print("\n[🛑 STOPPING…]\n")

signal.signal(signal.SIGINT,  _handle_sigint)
try:
    signal.signal(signal.SIGQUIT, _handle_sigquit)
except (OSError, AttributeError):
    pass   # Windows doesn't have SIGQUIT


# ── CSV HELPERS ──────────────────────────────────────────────────────────────
def init_csv():
    """Create CSV with header if it doesn't exist."""
    if not os.path.exists(CSV_FILE):
        with open(CSV_FILE, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(["step", "pokemon", "name"])
        print(f"[csv] Created {CSV_FILE}")
    else:
        print(f"[csv] Appending to existing {CSV_FILE}")


def log_step(step: int, pokemon_name: str | None, is_legendary: bool):
    """
    Append one row to the CSV and print the terminal line.
    pokemon_name=None  → no encounter this step
    """
    if pokemon_name:
        label = "yes"
        display_name = f"✨{pokemon_name}" if is_legendary else pokemon_name
        terminal_line = f"[step {step:>5}]  pokemon-yes  →  {display_name}"
    else:
        label        = "no"
        display_name = ""
        terminal_line = f"[step {step:>5}]  pokemon-no"

    print(terminal_line)

    with open(CSV_FILE, 'a', newline='') as f:
        writer = csv.writer(f)
        writer.writerow([step, label, display_name])


# ── BROWSER HELPERS ──────────────────────────────────────────────────────────
async def launch_browser(profile_dir=None):
    kwargs = {"no_sandbox": True}
    if profile_dir:
        kwargs["user_data_dir"] = profile_dir
    try:
        return await uc.start(**kwargs)
    except Exception:
        pass
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
    ]
    for exe in candidates:
        if os.path.exists(exe):
            try:
                return await uc.start(executable_path=exe, **kwargs)
            except Exception:
                continue
    return await uc.start(no_sandbox=True)


async def get_page(browser, url: str):
    if hasattr(browser, "get"):
        return await browser.get(url)
    if hasattr(browser, "new_page"):
        page = await browser.new_page()
        await page.goto(url)
        return page
    raise RuntimeError("Cannot obtain a page object from this browser version.")


async def focus_game(page):
    try:
        await page.mouse.click(FOCUS_CLICK_X, FOCUS_CLICK_Y)
    except Exception:
        pass
    try:
        await page.evaluate(
            "() => { "
            "  const el = document.querySelector('canvas') "
            "         || document.querySelector('#game') "
            "         || document.activeElement "
            "         || document.body; "
            "  if (el) el.focus(); "
            "}"
        )
    except Exception:
        pass


async def press_arrow(page, direction: str, hold_ms: int = 60):
    key_map = {
        "left":  ("ArrowLeft",  37),
        "right": ("ArrowRight", 39),
        "up":    ("ArrowUp",    38),
        "down":  ("ArrowDown",  40),
    }
    key, keycode = key_map.get(direction, ("ArrowLeft", 37))

    try:
        if hasattr(page, 'key_down') and hasattr(page, 'key_up'):
            await page.key_down(key)
            await asyncio.sleep(hold_ms / 1000)
            await page.key_up(key)
            return True
    except Exception:
        pass

    try:
        if hasattr(page, 'keyboard') and hasattr(page.keyboard, 'press'):
            await page.keyboard.press(key)
            return True
    except Exception:
        pass

    try:
        js_inline = f"""
        (function(){{
            const key = {repr(key)};
            const kc = {keycode};
            const hold = {hold_ms};
            const opts = {{ key: key, code: key, keyCode: kc, which: kc, bubbles: true, cancelable: true }};
            const target = document.activeElement || document.body;
            target.dispatchEvent(new KeyboardEvent('keydown', opts));
            setTimeout(() => {{ target.dispatchEvent(new KeyboardEvent('keyup', opts)); }}, hold);
        }})();
        """
        await page.evaluate(js_inline)
        return True
    except Exception as e:
        print(f"[press_arrow] all strategies failed: {e}")
        return False


# ── MAP DETECTION ─────────────────────────────────────────────────────────────
async def check_map_selected(page) -> bool:
    """Return True if a game map is currently active."""
    try:
        url = page.url
        if "/map/" in url or "overworld" in url.lower():
            return True
        if await page.query_selector('canvas'):
            return True
        for sel in ('#game', '.game', '[id*="game"]', '.map', '#map', '[class*="map"]'):
            if await page.query_selector(sel):
                return True
        body = await page.evaluate("() => document.body.innerText.toLowerCase()")
        if "map" in body and any(w in body for w in ("navigate", "keyboard", "movement")):
            return True
        iframe = await page.query_selector('iframe')
        if iframe:
            src = await iframe.get_attribute('src') or ""
            if 'map' in src.lower() or 'game' in src.lower():
                return True
    except Exception:
        pass
    return False


async def wait_for_map(page, timeout: int = 300) -> bool:
    """
    Block until a map is detected or timeout (seconds) elapses.
    Returns True on success, False on timeout → caller should abort.
    """
    print(f"[map] Waiting for a map to load (timeout {timeout}s)…")
    for elapsed in range(timeout):
        if await check_map_selected(page):
            print("[✓ map] Map detected.")
            return True
        if elapsed > 0 and elapsed % 15 == 0:
            print(f"[map] Still waiting… ({elapsed}s elapsed)")
        await asyncio.sleep(1)

    print("\n" + "═"*60)
    print("  ❌  ERROR: MAP NOT FOUND")
    print("─"*60)
    print("  The bot waited but could not detect an active game map.")
    print("  Possible reasons:")
    print("    • You didn't navigate to a map in time")
    print("    • The page failed to load")
    print("    • The map element changed / is inside an iframe")
    print(f"  Current URL: {page.url}")
    print("═"*60 + "\n")
    notify("Error: map not found. Bot is stopping.")
    return False


# ── LOGIN CHECK ───────────────────────────────────────────────────────────────
async def check_login_status(page) -> bool:
    try:
        for sel in ('input[type="password"]', '.login-form', '#login'):
            if await page.query_selector(sel):
                return False
        return True
    except Exception:
        return False


# ── POKEMON DETECTION ─────────────────────────────────────────────────────────
async def get_encounter_name(page) -> str | None:
    """
    Return the Pokémon name if an encounter is currently on screen, else None.
    Tries DOM first, then falls back to OCR on a cropped screenshot.
    """
    try:
        result = await page.evaluate(
            "() => {"
            "  const selectors = ["
            "    '#pkmnappeared', '.pkmnname', '#encounter',"
            "    '.pokemon-name', '[class*=pokemon]'"
            "  ];"
            "  for (const s of selectors) {"
            "    const el = document.querySelector(s);"
            "    if (el && el.innerText.trim()) return el.innerText.trim();"
            "  }"
            "  return '';"
            "}"
        )
        if result:
            name = result.replace("Appeared!", "").replace("appeared!", "").strip()
            name = name.split("\n")[0].strip()
            if name:
                return name
    except Exception:
        pass

    try:
        screenshot_bytes = await page.screenshot()
        image = Image.open(io.BytesIO(screenshot_bytes)).convert('L')
        w, h  = image.size
        crop  = image.crop((int(w * 0.6), int(h * 0.2), w, int(h * 0.7)))
        text  = pytesseract.image_to_string(crop)
        for line in text.split('\n'):
            line = line.strip()
            if "appeared" in line.lower() and len(line) > 4:
                name = line.lower().replace("appeared!", "").replace("appeared", "").strip().title()
                if name:
                    return name
    except Exception:
        pass

    return None


async def check_for_rare(page) -> str | None:
    """Return encounter text only if it contains a rare/notify keyword."""
    name = await get_encounter_name(page)
    if name:
        low = name.lower()
        for kw in RARE_KEYWORDS:
            if kw in low:
                return name
    try:
        body = await page.evaluate("() => document.body.innerText.toLowerCase()")
        if "appeared" in body:
            for kw in RARE_KEYWORDS:
                if kw in body:
                    return f"[body scan: {kw}]"
    except Exception:
        pass
    return None


def is_legendary(name: str) -> bool:
    return name.strip().lower() in LEGENDARY_POKEMON


# ── MISC ──────────────────────────────────────────────────────────────────────
async def get_current_position(page) -> str:
    try:
        pos = await page.evaluate(
            "() => { "
            "  const el = document.querySelector('[data-position]') "
            "         || document.querySelector('.player-pos') "
            "         || document.querySelector('#position'); "
            "  return el ? el.innerText.trim() : 'unknown'; "
            "}"
        )
        return pos if pos else "unknown"
    except Exception:
        return "unknown"


def notify(message: str):
    try:
        os.system(f"say {shlex.quote(message)}")
    except Exception:
        pass
    try:
        os.system(
            f"notify-send DelugeBot {shlex.quote(message)} 2>/dev/null"
        )
    except Exception:
        pass


# ── MAIN ──────────────────────────────────────────────────────────────────────
async def main():
    global _paused, _stop, _step

    init_csv()

    original_profile = os.path.join(os.getcwd(), "deluge_profile")
    tmp_root = None
    active_profile = None
    if os.path.exists(original_profile):
        tmp_root = tempfile.mkdtemp(prefix="deluge_tmp_")
        dest = os.path.join(tmp_root, "profile")
        try:
            shutil.copytree(original_profile, dest)
            active_profile = dest
            print(f"[profile] Using copied profile at {dest}")
        except Exception as e:
            print(f"[profile] Copy failed ({e}), using original")
            active_profile = original_profile

    print("[browser] Starting…")
    browser = await launch_browser(active_profile)
    page    = await get_page(browser, "https://www.delugerpg.com/")

    print("\n" + "═"*60)
    print("  DELUGE SHUFFLER BOT  🎮")
    print("═"*60)
    print("  Ctrl+C  →  Pause / Resume")
    print("  Ctrl+\\  →  Quit")
    print(f"  Log     →  {CSV_FILE}")
    print("═"*60 + "\n")

    notify("Please log in to your account")
    print("[setup] Waiting for login…")
    while not await check_login_status(page):
        await asyncio.sleep(1)
    print("[✓] Logged in")
    notify("Login successful. Please navigate to a map.")

    print("[setup] Waiting for map selection…")
    map_ok = await wait_for_map(page, timeout=300)
    if not map_ok:
        try:
            await browser.close()
        except Exception:
            pass
        return

    notify("Map detected. Starting bot.")
    await focus_game(page)
    print("\n[bot] Running.\n")

    patrol_dir       = None
    patrol_remaining = 0
    focus_every      = 20
    encounter_count  = 0
    rare_count       = 0
    last_logged_name = None

    try:
        while not _stop:
            while _paused and not _stop:
                await asyncio.sleep(0.3)
            if _stop:
                break

            _step += 1

            pokemon_name = await get_encounter_name(page)

            if pokemon_name and pokemon_name != last_logged_name:
                legendary = is_legendary(pokemon_name)
                log_step(_step, pokemon_name, legendary)
                last_logged_name = pokemon_name
                encounter_count += 1

                if legendary or any(kw in pokemon_name.lower() for kw in NOTIFY_KEYWORDS):
                    rare_count += 1
                    pos = await get_current_position(page)
                    emoji = "✨" if legendary else "🌟"
                    print(f"\n{'!'*60}")
                    print(f"  {emoji}  RARE POKEMON #{rare_count}: {pokemon_name}")
                    print(f"  📍 Position : {pos}")
                    print(f"  📊 Step     : {_step}  |  Encounters: {encounter_count}")
                    print(f"{'!'*60}\n")
                    notify(f"{'Legendary' if legendary else 'Rare'} Pokémon found: {pokemon_name}")
                    _paused = True
                    print("  >> Catch it manually, then press Ctrl+C to RESUME.\n")
                    while _paused and not _stop:
                        await asyncio.sleep(0.3)
                    await focus_game(page)
            else:
                if not pokemon_name:
                    last_logged_name = None
                log_step(_step, None, False)

            if _step % focus_every == 0:
                await focus_game(page)

            if patrol_remaining <= 0:
                patrol_dir       = random.choice(["left", "right", "up", "down"])
                patrol_remaining = random.randint(4, 9)
                await asyncio.sleep(random.uniform(0.3, 0.7))

            hold_ms = random.randint(50, 100)
            await press_arrow(page, patrol_dir, hold_ms)
            patrol_remaining -= 1

            if _step % 50 == 0:
                print(
                    f"\n[progress]  step={_step}  |  "
                    f"encounters={encounter_count}  |  rares={rare_count}\n"
                )

            if random.random() < LONG_BREAK_PROB:
                delay = random.uniform(LONG_BREAK_MIN, LONG_BREAK_MAX)
                print(f"[break] {delay:.1f}s pause…")
            else:
                delay = random.uniform(MIN_STEP_DELAY, MAX_STEP_DELAY)

            slept = 0.0
            while slept < delay and not _stop:
                chunk = min(0.2, delay - slept)
                await asyncio.sleep(chunk)
                slept += chunk
                while _paused and not _stop:
                    await asyncio.sleep(0.3)

    except Exception as e:
        print(f"\n[bot] Unexpected error: {e}")

    finally:
        print(f"\n[bot] Done.  Total steps: {_step}  |  Encounters: {encounter_count}  |  Rares: {rare_count}")
        print(f"[bot] Log saved to → {CSV_FILE}")
        try:
            await browser.close()
        except Exception:
            pass
        if tmp_root and os.path.exists(tmp_root):
            try:
                shutil.rmtree(tmp_root)
            except Exception:
                pass
        print("[bot] Cleaned up. Bye! 👋")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass
    uc.loop().run_until_complete(main())
