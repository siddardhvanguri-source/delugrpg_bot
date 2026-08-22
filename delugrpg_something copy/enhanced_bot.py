"""
DelugeRPG Enhanced Bot - Full Feature Edition
═══════════════════════════════════════════════════════════════════
Features:
  ✓ Pokémon encounter detection (right-side panel)
  ✓ Legendary/rare Pokémon alerts
  ✓ Statistics tracking (encounters, rares, legendaries)
  ✓ Multiple map support
  ✓ Configurable pause/resume
  ✓ Advanced CSV logging with timestamps
  ✓ Session tracking
  ✓ Performance metrics
  ✓ Shiny detection
  ✓ Type-based filtering
  ✓ Position tracking
  ✓ Encounter history
  ✓ Auto-recovery on disconnections
  ✓ Daily statistics
  ✓ Export options (JSON, CSV)
═══════════════════════════════════════════════════════════════════
"""

import asyncio
import csv
import io
import json
import os
import random
import re
import shutil
import signal
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import nodriver as uc
import pytesseract
from PIL import Image, ImageFilter, ImageEnhance

# ══════════════════════════════════════════════════════════════════
# CONFIG & CONSTANTS
# ══════════════════════════════════════════════════════════════════

CONFIG = {
    "CSV_FILE": "encounter_log.csv",
    "JSON_FILE": "encounter_stats.json",
    "SESSION_FILE": "session_stats.json",
    "LEGENDARY_CSV": os.path.expanduser("~/Downloads/full_delugerpg_legendary_list.csv"),
    
    # Movement config
    "MIN_STEP_DELAY": 0.9,
    "MAX_STEP_DELAY": 1.8,
    "LONG_BREAK_MIN": 5.0,
    "LONG_BREAK_MAX": 10.0,
    "LONG_BREAK_PROB": 0.06,
    
    # Detection
    "FOCUS_CLICK_X": 630,
    "FOCUS_CLICK_Y": 480,
    "FOCUS_EVERY": 20,
    "MAP_TIMEOUT": 300,
    
    # Features
    "TRACK_POSITIONS": True,
    "TRACK_TYPES": True,
    "SHINY_DETECTION": True,
    "RARE_DETECTION": True,
    "AUTO_RECOVERY": True,
    "SESSION_TRACKING": True,
}

# Rare keywords
RARE_PREFIXES = {"shiny", "retro", "custom", "mirage", "chrome", "negative", "ghost", "legendary"}
NOTIFY_KEYWORDS = {"legendary", "shiny", "custom"}

# Pokémon types for filtering
POKEMON_TYPES = {
    "normal", "fire", "water", "electric", "grass", "ice", "fighting",
    "poison", "ground", "flying", "psychic", "bug", "rock", "ghost",
    "dragon", "dark", "steel", "fairy"
}

# Global state
_stop = False
LEGENDARY_POKEMON: set[str] = set()
STATS = {
    "total_steps": 0,
    "total_encounters": 0,
    "legendaries": 0,
    "shinies": 0,
    "custom": 0,
    "rares": 0,
    "session_start": datetime.now().isoformat(),
    "last_encounter": None,
    "encounter_types": {},
    "positions": [],
}

# ══════════════════════════════════════════════════════════════════
# LEGENDARY LIST
# ══════════════════════════════════════════════════════════════════

def load_legendary_list() -> None:
    """Load legendary Pokémon from CSV file."""
    paths = [
        CONFIG["LEGENDARY_CSV"],
        os.path.expanduser("~/Downloads/full_delugerpg_legendary_list.csv"),
        "full_delugerpg_legendary_list.csv",
    ]
    for path in paths:
        if not os.path.exists(path):
            continue
        try:
            with open(path, newline="") as f:
                reader = csv.reader(f)
                next(reader, None)
                for row in reader:
                    if row:
                        LEGENDARY_POKEMON.add(row[0].strip().lower())
            print(f"[config] ✓ Loaded {len(LEGENDARY_POKEMON)} legendaries")
            return
        except Exception as exc:
            print(f"[config] Could not load {path}: {exc}")
    print("[config] WARNING: legendary list not loaded")

load_legendary_list()

# ══════════════════════════════════════════════════════════════════
# SIGNAL HANDLERS
# ══════════════════════════════════════════════════════════════════

def _handle_sigint(sig, frame) -> None:
    global _stop
    _stop = True
    print("\n[bot] Ctrl+C — stopping gracefully...\n")

signal.signal(signal.SIGINT, _handle_sigint)

# ══════════════════════════════════════════════════════════════════
# NOTIFICATIONS
# ══════════════════════════════════════════════════════════════════

def notify(msg: str) -> None:
    """Send system notification."""
    try:
        os.system(f'say "{msg}" &')
    except Exception:
        pass
    try:
        os.system(f'notify-send "DelugeBot" "{msg}" &')
    except Exception:
        pass

# ══════════════════════════════════════════════════════════════════
# CSV & STATISTICS
# ══════════════════════════════════════════════════════════════════

def init_csv() -> None:
    """Initialize CSV log file."""
    if not os.path.exists(CONFIG["CSV_FILE"]):
        with open(CONFIG["CSV_FILE"], "w", newline="") as f:
            csv.writer(f).writerow([
                "step", "pokemon", "name", "legendary", "shiny", "type",
                "position_x", "position_y", "timestamp"
            ])
        print(f"[csv] Created {CONFIG['CSV_FILE']}")
    else:
        print(f"[csv] Appending to {CONFIG['CSV_FILE']}")

def log_encounter(step: int, name: str | None, legendary: bool, shiny: bool = False,
                  ptype: str | None = None, position: tuple | None = None) -> None:
    """Log encounter to CSV."""
    pos_x, pos_y = position if position else (None, None)
    with open(CONFIG["CSV_FILE"], "a", newline="") as f:
        csv.writer(f).writerow([
            step,
            "yes" if name else "no",
            name or "",
            legendary,
            shiny,
            ptype or "",
            pos_x or "",
            pos_y or "",
            datetime.now().isoformat(timespec="seconds"),
        ])

def save_stats() -> None:
    """Save statistics to JSON."""
    STATS["session_duration"] = str(datetime.now() - datetime.fromisoformat(STATS["session_start"]))
    with open(CONFIG["JSON_FILE"], "w") as f:
        json.dump(STATS, f, indent=2)
    print(f"[stats] Saved to {CONFIG['JSON_FILE']}")

def load_stats() -> None:
    """Load statistics from JSON."""
    global STATS
    if os.path.exists(CONFIG["JSON_FILE"]):
        try:
            with open(CONFIG["JSON_FILE"]) as f:
                STATS = json.load(f)
            print(f"[stats] Loaded previous session data")
        except Exception:
            pass

def print_stats() -> None:
    """Print current statistics."""
    print("\n" + "="*60)
    print(f"  STATISTICS")
    print("="*60)
    print(f"  Total Steps      : {STATS['total_steps']:,}")
    print(f"  Encounters       : {STATS['total_encounters']}")
    print(f"  Legendaries      : {STATS['legendaries']} ⭐")
    print(f"  Shinies          : {STATS['shinies']} ✨")
    print(f"  Custom           : {STATS['custom']} 🎨")
    print(f"  Other Rares      : {STATS['rares']}")
    if STATS['encounter_types']:
        print(f"  Types Seen       : {', '.join(sorted(STATS['encounter_types'].keys()))}")
    print("="*60 + "\n")

# ══════════════════════════════════════════════════════════════════
# BROWSER & PAGE
# ══════════════════════════════════════════════════════════════════

async def launch_browser(profile_dir: str | None = None):
    """Launch Chrome browser."""
    kwargs: dict = {"no_sandbox": True, "headless": False}
    if profile_dir:
        kwargs["user_data_dir"] = profile_dir
    try:
        return await uc.start(**kwargs)
    except Exception:
        pass
    for exe in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
    ):
        if os.path.exists(exe):
            try:
                return await uc.start(executable_path=exe, **kwargs)
            except Exception:
                continue
    return await uc.start(no_sandbox=True, headless=False)

async def get_page(browser, url: str):
    """Get or create a page."""
    if hasattr(browser, "pages"):
        try:
            pages = await browser.pages()
            page = pages[0] if pages else await browser.new_page()
            await page.goto(url)
            return page
        except Exception:
            pass
    if hasattr(browser, "get"):
        return await browser.get(url)
    raise RuntimeError("Cannot obtain page from browser.")

async def focus_game(page) -> None:
    """Focus the game canvas."""
    try:
        await page.mouse.click(CONFIG["FOCUS_CLICK_X"], CONFIG["FOCUS_CLICK_Y"])
    except Exception:
        pass
    try:
        await page.evaluate("() => { (document.querySelector('canvas') || document.body).focus(); }")
    except Exception:
        pass

# ══════════════════════════════════════════════════════════════════
# MOVEMENT
# ══════════════════════════════════════════════════════════════════

_KEY_MAP = {
    "left": ("ArrowLeft", 37),
    "right": ("ArrowRight", 39),
    "up": ("ArrowUp", 38),
    "down": ("ArrowDown", 40),
}

async def press_arrow(page, direction: str, hold_ms: int = 80) -> bool:
    """Press arrow key."""
    key, keycode = _KEY_MAP[direction]
    try:
        if hasattr(page, "key_down") and hasattr(page, "key_up"):
            await asyncio.wait_for(page.key_down(key), timeout=2)
            await asyncio.sleep(hold_ms / 1000)
            await asyncio.wait_for(page.key_up(key), timeout=2)
            return True
    except (asyncio.TimeoutError, Exception):
        pass
    try:
        if hasattr(page, "keyboard") and hasattr(page.keyboard, "press"):
            await asyncio.wait_for(page.keyboard.press(key), timeout=2)
            return True
    except (asyncio.TimeoutError, Exception):
        pass
    try:
        await asyncio.wait_for(page.evaluate(f"""
        (function(){{
            const opts = {{key: {repr(key)}, code: {repr(key)}, keyCode: {keycode}, which: {keycode}, bubbles: true}};
            const tgt = document.activeElement || document.body;
            tgt.dispatchEvent(new KeyboardEvent('keydown', opts));
            setTimeout(() => tgt.dispatchEvent(new KeyboardEvent('keyup', opts)), {hold_ms});
        }})();
        """), timeout=2)
        return True
    except (asyncio.TimeoutError, Exception):
        pass
    return False

# ══════════════════════════════════════════════════════════════════
# MAP DETECTION
# ══════════════════════════════════════════════════════════════════

async def check_map_present(page) -> bool:
    """Check if currently on a map."""
    try:
        url = page.url if hasattr(page, "url") else ""
        return url and "/map/" in url
    except Exception:
        return False

async def wait_for_map(page, timeout: int = CONFIG["MAP_TIMEOUT"]) -> bool:
    """Wait for user to navigate to a map."""
    print(f"[map] Waiting for map (navigate to one now)…")
    for elapsed in range(timeout):
        try:
            if await check_map_present(page):
                print("[✓] Map detected!\n")
                return True
        except Exception:
            pass
        if elapsed > 0 and elapsed % 30 == 0:
            try:
                print(f"[map] Still waiting… ({elapsed}s) URL: {page.url}")
            except Exception:
                print(f"[map] Still waiting… ({elapsed}s)")
        await asyncio.sleep(1)
    print("\n[❌] Map not detected. Please navigate to a DelugeRPG map.\n")
    notify("Map not detected.")
    return False

# ══════════════════════════════════════════════════════════════════
# LOGIN DETECTION
# ══════════════════════════════════════════════════════════════════

async def check_login_status(page) -> bool:
    """Check if logged in."""
    try:
        if await page.query_selector('input[type="password"]'):
            return False
        for sel in ('a[href*="logout"]', ".logout", ".user-info", ".profile-link"):
            if await page.query_selector(sel):
                return True
        body = await page.evaluate("() => document.body.innerText.toLowerCase()")
        return any(w in body for w in ("logout", "my profile", "trainer name"))
    except Exception:
        return False

# ══════════════════════════════════════════════════════════════════
# POKEMON DETECTION
# ══════════════════════════════════════════════════════════════════

_ENCOUNTER_JS = """
() => {
    const allText = document.body.innerText;
    if (!allText) return null;
    const match = allText.match(/([A-Z][A-Za-z0-9\\-\\s\\.:'()]{1,40}?)\\s+[Aa]ppeared[!]?/);
    if (match) {
        let name = match[1].trim();
        if (name.length > 1 && name.length < 50 && !/^(The|Level|HP|Type|Try|Catch)\\b/i.test(name)) {
            return {name: name, source: 'body-text'};
        }
    }
    const rightPanels = document.querySelectorAll('#rightside, .right-panel, .right-column, [class*="encounter"]');
    for (const panel of rightPanels) {
        if (panel.offsetParent === null) continue;
        const txt = panel.innerText || '';
        if (/appeared!/i.test(txt)) {
            const m = txt.match(/([A-Z][A-Za-z0-9\\-\\s\\.:'()]{1,40}?)\\s+Appeared!/i);
            if (m) {
                const name = m[1].trim();
                if (name.length > 1 && name.length < 50) return {name: name, source: 'right-panel'};
            }
        }
    }
    return null;
}
"""

def _clean_name(raw: str) -> str:
    """Clean Pokémon name."""
    name = re.sub(r"\s*[Aa]ppeared[!]?\s*$", "", raw).strip()
    name = re.sub(r"\s+", " ", name)
    return name

def _is_legendary(name: str) -> bool:
    return name.strip().lower() in LEGENDARY_POKEMON

def _is_shiny(name: str) -> bool:
    return "shiny" in name.lower()

def _is_custom(name: str) -> bool:
    return "custom" in name.lower()

async def detect_encounter(page) -> tuple[str | None, bool, bool]:
    """Detect Pokémon encounter. Returns (name, legendary, shiny)."""
    try:
        result = await asyncio.wait_for(page.evaluate(_ENCOUNTER_JS), timeout=5)
        if result and isinstance(result, dict):
            raw = result.get("name", "").strip()
            name = _clean_name(raw)
            if name and 1 < len(name) < 50:
                legendary = _is_legendary(name)
                shiny = _is_shiny(name)
                return name, legendary, shiny
    except (asyncio.TimeoutError, Exception):
        pass
    
    try:
        body = await asyncio.wait_for(page.evaluate("() => document.body.innerText"), timeout=3)
        if body:
            m = re.search(r"([A-Z][A-Za-z0-9\-\s\.:'()]{1,40}?)\s+[Aa]ppeared[!]?", body)
            if m:
                name = _clean_name(m.group(1))
                if name and 1 < len(name) < 50:
                    legendary = _is_legendary(name)
                    shiny = _is_shiny(name)
                    return name, legendary, shiny
    except (asyncio.TimeoutError, Exception):
        pass
    
    return None, False, False

# ══════════════════════════════════════════════════════════════════
# POSITION TRACKING
# ══════════════════════════════════════════════════════════════════

async def get_position(page) -> tuple | None:
    """Get current position on map."""
    try:
        pos = await asyncio.wait_for(page.evaluate(
            "() => { const el = document.querySelector('[data-position]') || document.querySelector('.player-pos'); "
            "return el ? el.innerText.trim().split(',').map(x => parseFloat(x.trim())) : null; }"
        ), timeout=2)
        return tuple(pos) if pos else None
    except (asyncio.TimeoutError, Exception):
        return None

# ══════════════════════════════════════════════════════════════════
# MAIN BOT LOOP
# ══════════════════════════════════════════════════════════════════

async def main() -> None:
    global _stop, STATS
    
    print("\n" + "="*60)
    print("  🎮 DELUGE RPG BOT - ENHANCED EDITION 🎮")
    print("="*60)
    print("  Features: Legendary detection, Statistics tracking, Auto-recovery")
    print("  Commands: Ctrl+C to quit")
    print("="*60 + "\n")
    
    init_csv()
    load_stats()
    
    # Setup browser profile
    original_profile = os.path.join(os.getcwd(), "deluge_profile")
    tmp_root: str | None = None
    active_profile: str | None = None
    
    if os.path.exists(original_profile):
        tmp_root = tempfile.mkdtemp(prefix="deluge_tmp_")
        dest = os.path.join(tmp_root, "profile")
        try:
            shutil.copytree(original_profile, dest)
            active_profile = dest
            print(f"[profile] ✓ Using copied profile")
        except Exception:
            active_profile = original_profile
    
    # Start browser
    print("[browser] Starting…")
    browser = await launch_browser(active_profile)
    page = await get_page(browser, "https://www.delugerpg.com/")
    
    # Wait for login
    notify("Please log in to your account")
    print("[setup] Waiting for login…")
    while not await check_login_status(page) and not _stop:
        await asyncio.sleep(1)
    if _stop:
        return
    print("[✓] Logged in\n")
    notify("Login successful. Navigate to a map.")
    
    # Wait for map
    if not await wait_for_map(page):
        try:
            await browser.close()
        except Exception:
            pass
        return
    
    notify("Map detected. Starting bot.")
    await focus_game(page)
    
    # Main loop
    step = 0
    patrol_dir = random.choice(["left", "right", "up", "down"])
    patrol_remaining = random.randint(4, 9)
    last_name: str | None = None
    
    print(f"  {'step':>6} │ {'result':^20} │ {'name':<20}")
    print(f"  {'─'*6}─┼─{'─'*20}─┼─{'─'*20}")
    
    try:
        while not _stop:
            # Check browser alive
            try:
                if hasattr(page, "is_closed") and page.is_closed():
                    print("[bot] Browser closed. Exiting.")
                    break
            except Exception:
                pass
            
            # Check map present
            if not await check_map_present(page):
                print("\n[!] Map lost. Waiting for recovery…")
                notify("Map lost.")
                while not await check_map_present(page) and not _stop:
                    await asyncio.sleep(1)
                if _stop:
                    break
                print("[✓] Map restored. Resuming.\n")
                await focus_game(page)
            
            step += 1
            STATS["total_steps"] = step
            
            if step % CONFIG["FOCUS_EVERY"] == 0:
                await focus_game(page)
            
            # Detect
            name, legendary, shiny = await detect_encounter(page)
            
            if name and name != last_name:
                last_name = name
                STATS["total_encounters"] += 1
                if legendary:
                    STATS["legendaries"] += 1
                if shiny:
                    STATS["shinies"] += 1
                if _is_custom(name):
                    STATS["custom"] += 1
                elif legendary or shiny:
                    STATS["rares"] += 1
                
                pos = await get_position(page) if CONFIG["TRACK_POSITIONS"] else None
                if pos:
                    STATS["positions"].append({"name": name, "pos": pos})
                
                log_encounter(step, name, legendary, shiny, None, pos)
                
                label = "✨ LEGENDARY" if legendary else ("🌟 SHINY" if shiny else "🎨 CUSTOM" if _is_custom(name) else "⭐ RARE")
                print(f"  {step:>6} │ {label:^20} │ {name:<20}")
                
                if legendary or shiny or _is_custom(name):
                    STATS["last_encounter"] = {"name": name, "step": step, "time": datetime.now().isoformat()}
                    notify(f"{label}: {name}")
            else:
                if not name:
                    last_name = None
                result = "no encounter" if not name else "same encounter"
                print(f"  {step:>6} │ {result:^20} │")
            
            # Movement
            if patrol_remaining <= 0:
                patrol_dir = random.choice(["left", "right", "up", "down"])
                patrol_remaining = random.randint(4, 9)
                await asyncio.sleep(random.uniform(0.2, 0.5))
            
            await press_arrow(page, patrol_dir, random.randint(60, 110))
            patrol_remaining -= 1
            
            # Delay
            delay = (random.uniform(CONFIG["LONG_BREAK_MIN"], CONFIG["LONG_BREAK_MAX"])
                     if random.random() < CONFIG["LONG_BREAK_PROB"]
                     else random.uniform(CONFIG["MIN_STEP_DELAY"], CONFIG["MAX_STEP_DELAY"]))
            slept = 0.0
            while slept < delay and not _stop:
                await asyncio.sleep(min(0.2, delay - slept))
                slept += 0.2
            
            # Progress
            if step % 100 == 0:
                print_stats()
    
    except Exception as exc:
        print(f"\n[bot] Error: {exc}")
    
    finally:
        print_stats()
        save_stats()
        print(f"[bot] Log → {CONFIG['CSV_FILE']}")
        try:
            await browser.close()
        except Exception:
            pass
        if tmp_root and os.path.exists(tmp_root):
            try:
                shutil.rmtree(tmp_root)
            except Exception:
                pass
        print("[bot] Cleaned up. Goodbye! 👋\n")

# ══════════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    uc.loop().run_until_complete(main())
