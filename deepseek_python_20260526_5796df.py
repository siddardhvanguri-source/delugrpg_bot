"""
DelugeRPG Enhanced Bot - Ultimate Detection Fix
═══════════════════════════════════════════════════════════════════
- Waits for encounter panel to appear after each move
- Parses #pokemonimg.src reliably
- Falls back to text scan
- Logs debug info when detection fails
═══════════════════════════════════════════════════════════════════
"""

import asyncio
import csv
import json
import os
import random
import shutil
import signal
import sys
import tempfile
from datetime import datetime
from urllib.parse import urlparse

import nodriver as uc

# ══════════════════════════════════════════════════════════════════
# CONFIG (same as yours, unchanged)
# ══════════════════════════════════════════════════════════════════

CONFIG = {
    "CSV_FILE":      "encounter_log.csv",
    "JSON_FILE":     "encounter_stats.json",
    "LEGENDARY_CSV": os.path.expanduser("~/Downloads/full_delugerpg_legendary_list.csv"),
    "MIN_STEP_DELAY":  0.9,
    "MAX_STEP_DELAY":  1.8,
    "LONG_BREAK_MIN":  5.0,
    "LONG_BREAK_MAX":  10.0,
    "LONG_BREAK_PROB": 0.06,
    "FOCUS_CLICK_X": 630,
    "FOCUS_CLICK_Y": 480,
    "FOCUS_EVERY":   20,
    "MAP_TIMEOUT":   300,
    "AUTO_CATCH":          True,
    "AUTO_SELECT_MAP":     "overworld10",
    "PAUSE_ON_TARGET":     True,
    "HUNT_TARGET":         "",
    "TRACK_POSITIONS":     False,
}

KNOWN_VARIANTS = {
    "normal", "shiny", "retro", "custom", "mirage", "chrome",
    "negative", "ghost", "legendary", "dark", "delta",
    "shadow", "crystal", "metallic", "jade",
}
RARE_VARIANTS = {
    "shiny", "retro", "custom", "mirage", "chrome",
    "negative", "ghost", "dark", "delta", "shadow",
    "crystal", "metallic", "jade",
}

_stop = False
LEGENDARY_POKEMON = set()
STATS = {
    "total_steps": 0, "total_encounters": 0, "legendaries": 0,
    "shinies": 0, "custom": 0, "rares": 0,
    "session_start": datetime.now().isoformat(),
    "last_encounter": None, "encounter_types": {}, "positions": [],
}

# ══════════════════════════════════════════════════════════════════
# LEGENDARY LIST LOAD (unchanged)
# ══════════════════════════════════════════════════════════════════

def load_legendary_list():
    paths = [CONFIG["LEGENDARY_CSV"], "full_delugerpg_legendary_list.csv"]
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, newline="") as f:
                    reader = csv.reader(f)
                    next(reader, None)
                    for row in reader:
                        if row:
                            LEGENDARY_POKEMON.add(row[0].strip().lower())
                print(f"[config] Loaded {len(LEGENDARY_POKEMON)} legendaries")
                return
            except Exception as e:
                print(f"[config] Error: {e}")
    print("[config] WARNING: legendary list not loaded")

load_legendary_list()

# ══════════════════════════════════════════════════════════════════
# SIGNAL, NOTIFY, CSV, STATS (unchanged, keep your existing code)
# ══════════════════════════════════════════════════════════════════

def _handle_sigint(sig, frame):
    global _stop
    _stop = True
    print("\n[bot] Stopping...")

signal.signal(signal.SIGINT, _handle_sigint)

def notify(msg):
    try:
        os.system(f'say "{msg}" &')
    except:
        pass
    try:
        os.system(f'notify-send "DelugeBot" "{msg}" &')
    except:
        pass

def init_csv():
    if not os.path.exists(CONFIG["CSV_FILE"]):
        with open(CONFIG["CSV_FILE"], "w", newline="") as f:
            csv.writer(f).writerow(["step","name","variant","legendary","shiny","pos_x","pos_y","timestamp"])
        print(f"[csv] Created {CONFIG['CSV_FILE']}")

def log_encounter(step, name, variant, legendary, shiny, position=None):
    px, py = position if position else (None, None)
    with open(CONFIG["CSV_FILE"], "a", newline="") as f:
        csv.writer(f).writerow([step, name, variant, legendary, shiny, px or "", py or "", datetime.now().isoformat(timespec="seconds")])

def save_stats():
    STATS["session_duration"] = str(datetime.now() - datetime.fromisoformat(STATS["session_start"]))
    with open(CONFIG["JSON_FILE"], "w") as f:
        json.dump(STATS, f, indent=2)

def load_stats():
    global STATS
    if os.path.exists(CONFIG["JSON_FILE"]):
        try:
            with open(CONFIG["JSON_FILE"]) as f:
                STATS = json.load(f)
            print("[stats] Loaded previous session")
        except:
            pass

def print_stats():
    print("\n" + "="*60)
    print(f"  Steps: {STATS['total_steps']:,} | Encounters: {STATS['total_encounters']}")
    print(f"  Legendaries: {STATS['legendaries']} ⭐  Shinies: {STATS['shinies']} ✨  Custom: {STATS['custom']}  Other Rares: {STATS['rares']}")
    print("="*60 + "\n")

# ══════════════════════════════════════════════════════════════════
# BROWSER HELPERS (unchanged)
# ══════════════════════════════════════════════════════════════════

async def launch_browser(profile_dir=None):
    kwargs = {"no_sandbox": True, "headless": False}
    if profile_dir:
        kwargs["user_data_dir"] = profile_dir
    try:
        return await uc.start(**kwargs)
    except:
        pass
    for exe in [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
    ]:
        if os.path.exists(exe):
            try:
                return await uc.start(executable_path=exe, **kwargs)
            except:
                continue
    return await uc.start(no_sandbox=True, headless=False)

async def get_page(browser, url):
    if hasattr(browser, "pages"):
        try:
            pages = await browser.pages()
            page = pages[0] if pages else await browser.new_page()
            await page.goto(url)
            return page
        except:
            pass
    if hasattr(browser, "get"):
        return await browser.get(url)
    raise RuntimeError("Cannot get page")

async def get_live_url(page):
    try:
        return await page.evaluate("window.location.href")
    except:
        return page.url if hasattr(page, "url") else ""

async def focus_game(page):
    try:
        await page.mouse.click(CONFIG["FOCUS_CLICK_X"], CONFIG["FOCUS_CLICK_Y"])
    except:
        pass
    try:
        await page.evaluate("() => { (document.querySelector('canvas') || document.body).focus(); }")
    except:
        pass

# ══════════════════════════════════════════════════════════════════
# MOVEMENT (unchanged)
# ══════════════════════════════════════════════════════════════════

_KEY_MAP = {"left": ("ArrowLeft",37), "right": ("ArrowRight",39), "up": ("ArrowUp",38), "down": ("ArrowDown",40)}

async def press_arrow(page, direction, hold_ms=80):
    key, keycode = _KEY_MAP[direction]
    try:
        await asyncio.wait_for(page.key_down(key), timeout=2)
        await asyncio.sleep(hold_ms/1000)
        await asyncio.wait_for(page.key_up(key), timeout=2)
    except:
        try:
            await asyncio.wait_for(page.evaluate(f"""
            (function(){{
                const opts = {{key:{repr(key)},code:{repr(key)},keyCode:{keycode},which:{keycode},bubbles:true}};
                const t = document.activeElement || document.body;
                t.dispatchEvent(new KeyboardEvent('keydown', opts));
                setTimeout(()=>t.dispatchEvent(new KeyboardEvent('keyup', opts)), {hold_ms});
            }})();
            """), timeout=2)
        except:
            pass

# ══════════════════════════════════════════════════════════════════
# MAP / LOGIN (unchanged)
# ══════════════════════════════════════════════════════════════════

async def check_map_present(page):
    try:
        url = (await get_live_url(page)).lower()
        if url and "/map/" in url and "/maps" not in url:
            return True
        if await page.query_selector("canvas"):
            return True
        body = await page.evaluate("() => document.body.innerText.toLowerCase()")
        return any(k in body for k in ["keyboard navigation", "arrow keys", "users on this map"])
    except:
        return False

async def check_map_selection_page(page):
    try:
        url = (await get_live_url(page)).lower()
        return bool(url) and ("/maps" in url or "choose" in url or "select" in url)
    except:
        return False

async def auto_select_map(page, map_name):
    try:
        print(f"[map] Auto-selecting '{map_name}'...")
        link = await page.query_selector(f'a[href*="/map/{map_name}"]') or await page.query_selector(f'a[href*="{map_name}"]')
        if link:
            await link.click()
            print(f"[✓] Selected {map_name}")
            return True
        print(f"[map] Link not found for {map_name}")
    except Exception as e:
        print(f"[map] Error: {e}")
    return False

async def wait_for_map(page, timeout=CONFIG["MAP_TIMEOUT"]):
    print("[map] Waiting for map...")
    for elapsed in range(timeout):
        try:
            if await check_map_present(page):
                print("[✓] Map detected")
                return True
            if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                await asyncio.sleep(2)
        except:
            pass
        if elapsed % 30 == 0 and elapsed > 0:
            print(f"[map] Still waiting... ({elapsed}s)")
        await asyncio.sleep(1)
    print("[❌] Map not detected")
    notify("Map not detected")
    return False

async def check_login_status(page):
    try:
        if await page.query_selector('input[type="password"]'):
            return False
        for sel in ('a[href*="logout"]', ".logout", ".user-info", ".profile-link"):
            if await page.query_selector(sel):
                return True
        body = await page.evaluate("() => document.body.innerText.toLowerCase()")
        return any(w in body for w in ("logout", "my profile", "trainer name"))
    except:
        return False

# ══════════════════════════════════════════════════════════════════
# ████  ULTIMATE DETECTION (with waiting and debug)  ████
# ══════════════════════════════════════════════════════════════════

async def wait_for_encounter_panel(page, timeout_sec=2.0):
    """
    Poll every 0.1s until either:
      - #pokemonimg is visible and has a src (image layout)
      - any element contains "Appeared!" and a catch button is present (text layout)
    Returns the detection dict or None if timeout.
    """
    start = datetime.now()
    while (datetime.now() - start).total_seconds() < timeout_sec:
        # Try image strategy
        img_info = await page.evaluate("""
            () => {
                const img = document.getElementById('pokemonimg');
                if (!img) return null;
                const style = window.getComputedStyle(img);
                if (style.display === 'none') return null;
                const src = img.src;
                if (!src) return null;
                return { src: src };
            }
        """)
        if img_info and img_info.get("src"):
            # Found image – now parse it
            src = img_info["src"]
            # Make absolute if relative
            if src.startswith("//"):
                src = "https:" + src
            # Split path: .../pokemon/front/{variant}/{name}.png
            parts = src.split('/')
            if len(parts) >= 2:
                filename = parts[-1].replace('.png', '').replace('.PNG', '')
                folder = parts[-2].lower()
                # Strip gender suffix (-f, -m, -F, -M) and numeric form (-1, -2...)
                name = filename.replace(/-[fmFM]$/, '').replace(/-\d+$/, '')
                name = name.replace(/[-_]/g, ' ').trim().toLowerCase();
                if name:
                    name = name.split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
                    variant = KNOWN_VARIANTS.has(folder) ? folder : 'normal';
                    return { name: name, variant: variant, source: 'image' };
                }
            # If parsing fails, fall through to text strategy

        # Text strategy
        txt_info = await page.evaluate("""
            () => {
                // Find any visible element containing "Appeared!"
                let appeared = null;
                for (let el of document.querySelectorAll('*')) {
                    let text = (el.innerText || '');
                    if (/Appeared!/i.test(text)) {
                        let style = window.getComputedStyle(el);
                        if (style.display !== 'none' && style.visibility !== 'hidden') {
                            appeared = el;
                            break;
                        }
                    }
                }
                if (!appeared) return null;
                // Find any catch button
                let catchBtn = null;
                for (let btn of document.querySelectorAll('a, button, input[type="submit"], input[type="button"]')) {
                    let txt = (btn.innerText || btn.value || '').toLowerCase();
                    if (txt.includes('catch it') || txt.includes('catch')) {
                        catchBtn = btn;
                        break;
                    }
                }
                if (!catchBtn) return null;
                const raw = appeared.innerText || appeared.textContent;
                const match = raw.match(/^(.+?)\\s+Appeared!/i);
                if (!match) return null;
                let full = match[1].trim();
                let words = full.split(/\\s+/);
                let variant = 'normal';
                let name = full;
                const known = new Set(["normal","shiny","retro","custom","mirage","chrome","negative","ghost","legendary","dark","delta","shadow","crystal","metallic","jade"]);
                if (words.length > 1 && known.has(words[0].toLowerCase())) {
                    variant = words[0].toLowerCase();
                    name = words.slice(1).join(' ');
                }
                name = name.split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
                return { name: name, variant: variant, source: 'text' };
            }
        """)
        if txt_info and txt_info.get("name"):
            return txt_info

        await asyncio.sleep(0.1)
    return None

async def detect_encounter(page):
    """
    Waits up to 2 seconds for an encounter to appear, then returns full dict.
    Returns default dict with panel_open=False if none found.
    """
    default = {
        "name": None, "variant": "normal",
        "legendary": False, "shiny": False, "custom": False, "rare": False,
        "panel_open": False,
    }
    result = await wait_for_encounter_panel(page, timeout_sec=2.0)
    if result and result.get("name"):
        name = result["name"]
        variant = result["variant"]
        legendary = name.lower() in LEGENDARY_POKEMON
        shiny = variant == "shiny"
        custom = variant == "custom"
        rare = variant in RARE_VARIANTS and not shiny and not custom
        return {
            "name": name,
            "variant": variant,
            "legendary": legendary,
            "shiny": shiny,
            "custom": custom,
            "rare": rare,
            "panel_open": True,
        }
    # Optional debug: print body if "Appeared" is present but not caught
    try:
        body = await page.evaluate("() => document.body.innerText")
        if "Appeared" in body:
            print("[detect] DEBUG: 'Appeared' in body but detection failed. Body snippet:\n", body[:500])
    except:
        pass
    return default

async def wait_for_encounter_to_end(page, timeout=30):
    """Wait until no encounter is visible."""
    start = datetime.now()
    while (datetime.now() - start).seconds < timeout:
        # Check both image and text
        has_encounter = await page.evaluate("""
            () => {
                const img = document.getElementById('pokemonimg');
                if (img && window.getComputedStyle(img).display !== 'none' && img.src) return true;
                for (let el of document.querySelectorAll('*')) {
                    let text = (el.innerText || '');
                    if (/Appeared!/i.test(text)) {
                        let style = window.getComputedStyle(el);
                        if (style.display !== 'none') return true;
                    }
                }
                return false;
            }
        """)
        if not has_encounter:
            return True
        await asyncio.sleep(0.5)
    return False

# ══════════════════════════════════════════════════════════════════
# AUTO-CATCH (improved)
# ══════════════════════════════════════════════════════════════════

async def async_input(prompt):
    print(prompt, end="", flush=True)
    return await asyncio.get_event_loop().run_in_executor(None, sys.stdin.readline)

async def try_auto_catch(page):
    try:
        clicked = await page.evaluate("""() => {
            // Find catch button anywhere
            let btns = document.querySelectorAll('a, button, input[type="submit"], input[type="button"]');
            for (let btn of btns) {
                let txt = (btn.innerText || btn.value || '').toLowerCase();
                if (txt.includes('catch it') || txt.includes('catch')) {
                    btn.click();
                    return true;
                }
            }
            return false;
        }""")
        if clicked:
            print("[auto-catch] Clicked catch button")
            await asyncio.sleep(1.5)
        return clicked
    except Exception as e:
        print(f"[auto-catch] Error: {e}")
        return False

# ══════════════════════════════════════════════════════════════════
# POSITION (unchanged)
# ══════════════════════════════════════════════════════════════════

async def get_position(page):
    try:
        pos = await asyncio.wait_for(page.evaluate(
            "() => { const e = document.querySelector('[data-position]') || document.querySelector('.player-pos') || document.querySelector('#map_coords'); return e ? e.innerText.trim().split(',').map(x=>parseFloat(x.trim())) : null; }"
        ), timeout=2)
        return tuple(pos) if pos else None
    except:
        return None

# ══════════════════════════════════════════════════════════════════
# MAIN LOOP (with proper waiting after move)
# ══════════════════════════════════════════════════════════════════

async def main():
    global _stop, STATS

    print("\n" + "="*60)
    print("  DELUGE RPG BOT — ULTIMATE DETECTION")
    print("="*60)
    print("  Waits for panel after each move | Parses #pokemonimg.src")
    print("  Ctrl+C to quit")
    print("="*60 + "\n")

    init_csv()
    load_stats()

    # Browser profile
    original_profile = os.path.join(os.getcwd(), "deluge_profile")
    tmp_root = active_profile = None
    if os.path.exists(original_profile):
        tmp_root = tempfile.mkdtemp(prefix="deluge_tmp_")
        dest = os.path.join(tmp_root, "profile")
        try:
            shutil.copytree(original_profile, dest)
            active_profile = dest
            print("[profile] Using copied profile")
        except:
            active_profile = original_profile

    print("[browser] Starting...")
    browser = await launch_browser(active_profile)
    page = await get_page(browser, "https://www.delugerpg.com/")

    notify("Please log in")
    print("[setup] Waiting for login...")
    while not await check_login_status(page) and not _stop:
        await asyncio.sleep(1)
    if _stop:
        return
    print("[✓] Logged in")
    notify("Login OK. Navigate to a map.")

    if not await wait_for_map(page):
        await browser.close()
        return

    notify("Map detected. Starting bot.")
    await focus_game(page)

    step = 0
    patrol_dir = random.choice(["left", "right", "up", "down"])
    patrol_remaining = random.randint(4, 9)
    last_name = None
    in_encounter = False

    print(f"\n  {'step':>6} │ {'result':^22} │ {'name':<25} │ variant")
    print(f"  {'─'*6}─┼─{'─'*22}─┼─{'─'*25}─┼─{'─'*10}")

    try:
        while not _stop:
            # Map recovery
            if not await check_map_present(page):
                if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                    await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                    await asyncio.sleep(2)
                    continue
                print("\n[!] Map lost. Waiting...")
                notify("Map lost")
                while not await check_map_present(page) and not _stop:
                    if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                        await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                    await asyncio.sleep(1)
                if _stop:
                    break
                print("[✓] Map restored")
                await focus_game(page)

            if step % CONFIG["FOCUS_EVERY"] == 0:
                await focus_game(page)

            # ─── MOVEMENT (unless currently in an encounter) ───
            if not in_encounter:
                step += 1
                STATS["total_steps"] = step

                if patrol_remaining <= 0:
                    patrol_dir = random.choice(["left", "right", "up", "down"])
                    patrol_remaining = random.randint(4, 9)
                    await asyncio.sleep(random.uniform(0.2, 0.5))

                await press_arrow(page, patrol_dir, random.randint(60, 110))
                patrol_remaining -= 1

                # Wait for possible encounter (up to 2 seconds)
                enc = await detect_encounter(page)

                if not enc["panel_open"]:
                    # No encounter – normal delay
                    print(f"  {step:>6} │ {'no encounter':^22} │")
                    delay = random.uniform(CONFIG["MIN_STEP_DELAY"], CONFIG["MAX_STEP_DELAY"])
                    if random.random() < CONFIG["LONG_BREAK_PROB"]:
                        delay = random.uniform(CONFIG["LONG_BREAK_MIN"], CONFIG["LONG_BREAK_MAX"])
                    await asyncio.sleep(delay)
                    continue

                # ── ENCOUNTER FOUND ─────────────────────────────────────
                name = enc["name"]
                variant = enc["variant"]
                legendary = enc["legendary"]
                shiny = enc["shiny"]
                custom = enc["custom"]
                rare = enc["rare"]

                if name == last_name:
                    # Same encounter still open – just wait
                    await asyncio.sleep(1)
                    continue

                last_name = name
                STATS["total_encounters"] += 1
                if legendary: STATS["legendaries"] += 1
                if shiny: STATS["shinies"] += 1
                if custom: STATS["custom"] += 1
                elif rare: STATS["rares"] += 1

                pos = await get_position(page) if CONFIG.get("TRACK_POSITIONS") else None
                if pos:
                    STATS["positions"].append({"name": name, "pos": pos})

                log_encounter(step, name, variant, legendary, shiny, pos)

                if legendary:
                    label = "✨ LEGENDARY"
                elif shiny:
                    label = "🌟 SHINY"
                elif custom:
                    label = "🎨 CUSTOM"
                elif rare:
                    label = f"⭐ RARE ({variant})"
                else:
                    label = "Common"

                is_hunt = CONFIG["HUNT_TARGET"] and CONFIG["HUNT_TARGET"].lower() in name.lower()
                if is_hunt:
                    label = f"🎯 HUNT ({label})"

                print(f"  {step:>6} │ {label:^22} │ {name:<25} │ {variant}")

                if legendary or shiny or custom or rare or is_hunt:
                    STATS["last_encounter"] = {"name": name, "step": step, "time": datetime.now().isoformat()}
                    print("\n" + "!"*62)
                    print(f"  🚨 TARGET LOCKED: {name} [{variant}]")
                    print(f"  📍 {label}  |  Step #{step}")
                    print("!"*62 + "\n")
                    notify(f"Alert! {variant} {name}")

                    if CONFIG.get("AUTO_CATCH"):
                        print("[bot] Auto-catching...")
                        await try_auto_catch(page)
                        await asyncio.sleep(2)

                    if CONFIG.get("PAUSE_ON_TARGET"):
                        print("  >> Bot PAUSED — complete capture in browser.")
                        print("  >> Press ENTER to resume...")
                        await async_input("")
                        print("[▶] Resuming")
                        await focus_game(page)
                else:
                    print(f"  >> Non-target encounter ({name}), waiting for it to close...")
                    await wait_for_encounter_to_end(page)
                    print("  >> Encounter ended")

                in_encounter = True

            else:
                # Already in an encounter – check if it ended
                enc = await detect_encounter(page)
                if not enc["panel_open"]:
                    print("  >> Encounter panel closed. Resuming movement.")
                    in_encounter = False
                    last_name = None
                await asyncio.sleep(1)

            if step % 100 == 0:
                print_stats()

    except Exception as e:
        print(f"\n[bot] Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        print_stats()
        save_stats()
        print(f"[bot] Log saved to {CONFIG['CSV_FILE']}")
        try:
            await browser.close()
        except:
            pass
        if tmp_root and os.path.exists(tmp_root):
            shutil.rmtree(tmp_root, ignore_errors=True)
        print("[bot] Done.\n")

if __name__ == "__main__":
    uc.loop().run_until_complete(main())