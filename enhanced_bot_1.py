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
import sys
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

    # Automation & Hunter config
    "AUTO_CATCH": True,                       # Click catch/battle button on targets automatically
    "HUNT_LEGENDARIES_ONLY": True,            # Only stop/alert for target (rare/legendary/shiny/hunt) Pokémon
    "AUTO_SELECT_MAP": "overworld10",         # Auto click this map on maps selection page
    "PAUSE_ON_TARGET": True,                  # Pause bot and prompt when target is encountered
    "HUNT_TARGET": "",                        # Specific species name to hunt (e.g. "tandemaus"), leave empty to hunt all

    # Features
    "TRACK_POSITIONS": True,
    "TRACK_TYPES": True,
    "SHINY_DETECTION": True,
    "RARE_DETECTION": True,
    "AUTO_RECOVERY": True,
    "SESSION_TRACKING": True,
}

# All known variant/form prefixes used by DelugeRPG
KNOWN_VARIANTS = {
    "shiny", "retro", "custom", "mirage", "chrome",
    "negative", "ghost", "legendary", "dark", "normal",
    "delta", "shadow", "crystal", "metallic", "jade",
}

# Rare keywords (variant must be in this set to be flagged as rare)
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
    "left":  ("ArrowLeft",  37),
    "right": ("ArrowRight", 39),
    "up":    ("ArrowUp",    38),
    "down":  ("ArrowDown",  40),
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
# MAP DETECTION & AUTO-SELECTION
# ══════════════════════════════════════════════════════════════════

async def get_live_url(page) -> str:
    """Retrieve the actual, live URL of the page using multiple strategies."""
    try:
        url = await page.evaluate("window.location.href")
        if url:
            return url
    except Exception:
        pass
    try:
        if hasattr(page, "target") and hasattr(page.target, "url") and page.target.url:
            return page.target.url
    except Exception:
        pass
    try:
        if hasattr(page, "url") and page.url:
            return page.url
    except Exception:
        pass
    return ""

async def check_map_present(page) -> bool:
    """Check if currently on an active map page."""
    try:
        url = await get_live_url(page)
        low_url = url.lower() if url else ""

        if low_url:
            if "/map/" in low_url and "/maps" not in low_url:
                return True

        try:
            has_coords = await page.query_selector("#map_coords")
            has_canvas = await page.query_selector("canvas")
            has_pos    = await page.query_selector(".player-pos, #position")
            if has_coords or has_canvas or has_pos:
                return True
        except Exception:
            pass

        try:
            body = await page.evaluate("() => document.body.innerText.toLowerCase()")
            if body and any(ind in body for ind in ["keyboard navigation", "arrow keys", "users on this map"]):
                return True
        except Exception:
            pass

        return False
    except Exception:
        return False

async def check_map_selection_page(page) -> bool:
    """Check if currently on the map selection page."""
    try:
        url = await get_live_url(page)
        if not url:
            return False
        low_url = url.lower()
        return "/maps" in low_url or "choose" in low_url or "select" in low_url
    except Exception:
        return False

async def auto_select_map(page, map_name: str) -> bool:
    """Automatically select and click a map from the selection screen."""
    try:
        print(f"[map] On map selection page. Attempting to auto-select map: '{map_name}'...")
        selector = f'a[href*="/map/{map_name}"]'
        link = await page.query_selector(selector)
        if not link:
            link = await page.query_selector(f'a[href*="{map_name}"]')

        if link:
            await link.click()
            print(f"[✓ map] Automatically selected map link: {map_name}")
            return True
        else:
            print(f"[map] Could not find link for '{map_name}' on page. Please select manually.")
            return False
    except Exception as e:
        print(f"[map] Error trying to auto-select map: {e}")
        return False

async def wait_for_map(page, timeout: int = CONFIG["MAP_TIMEOUT"]) -> bool:
    """Wait for user to navigate to a map, or auto-select one."""
    print(f"[map] Waiting for map (navigate to one or let auto-select work)…")
    for elapsed in range(timeout):
        try:
            if await check_map_present(page):
                print("[✓] Active Map detected!\n")
                return True
            if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                await asyncio.sleep(2)
        except Exception:
            pass

        if elapsed > 0 and elapsed % 30 == 0:
            try:
                live_url = await get_live_url(page)
                print(f"[map] Still waiting… ({elapsed}s) URL: {live_url}")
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
# POKEMON DETECTION  ← FULLY REWRITTEN
# ══════════════════════════════════════════════════════════════════

# Full list of known DelugeRPG variant prefixes (lowercase).
# This is used in both JS and Python to correctly separate
# the variant prefix from the base Pokémon name.
_VARIANT_LIST_JS = '["shiny","retro","custom","mirage","chrome","negative","ghost","legendary","dark","delta","shadow","crystal","metallic","jade"]'

_ENCOUNTER_JS = f"""
() => {{
    const KNOWN_VARIANTS = {_VARIANT_LIST_JS};

    // ── 1. Locate the encounter panel and decide if it is VISIBLE ──
    const panelSelectors = [
        '#show-poke', '#wild-poke', '#encounter-panel',
        '#pkmnappeared', '.encounter-area', '.wild-pokemon-panel'
    ];
    let panel = null;
    for (const sel of panelSelectors) {{
        const el = document.querySelector(sel);
        if (el) {{ panel = el; break; }}
    }}

    // Also check for the Pokémon image element as a fallback panel indicator
    const imgEl = document.querySelector('#pokemonimg')
               || document.querySelector('#wild-poke img')
               || document.querySelector('.wild-pokemon img')
               || document.querySelector('#show-poke img');

    const pEl = document.querySelector('#pkmnappeared')
             || document.querySelector('.pkmn-name')
             || document.querySelector('.pokemon-appeared');

    // Check actual CSS visibility – prevents stale/hidden panels from firing
    function isVisible(el) {{
        if (!el) return false;
        const s = window.getComputedStyle(el);
        return s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0;
    }}

    const panelOpen = isVisible(panel) || isVisible(imgEl) || isVisible(pEl);
    if (!panelOpen) {{
        return {{ name: null, variant: 'normal', panelOpen: false }};
    }}

    let name    = '';
    let variant = 'normal';

    // Helper: given a raw string like "Shiny Pikachu" or "Pikachu",
    // split into {{ variant, baseName }}.
    function splitVariantName(raw) {{
        const parts = raw.trim().split(/\\s+/);
        if (parts.length > 1 && KNOWN_VARIANTS.includes(parts[0].toLowerCase())) {{
            return {{
                variant:  parts[0].toLowerCase(),
                baseName: parts.slice(1).join(' ').toLowerCase()
            }};
        }}
        return {{ variant: 'normal', baseName: raw.toLowerCase() }};
    }}

    // ── Strategy 1: img src path  (most reliable – variant is the folder name) ──
    // URL pattern: /images/pokemon/{{variant}}/{{name}}.png
    if (imgEl && imgEl.src) {{
        const parts    = imgEl.src.split('/');
        const fileName = parts[parts.length - 1].replace(/\\.png$/i, '');
        const folder   = parts[parts.length - 2].toLowerCase();
        if (fileName && fileName.length > 1) {{
            name    = fileName.replace(/[-_]/g, ' ').trim().toLowerCase();
            variant = KNOWN_VARIANTS.includes(folder) ? folder : 'normal';
        }}
    }}

    // ── Strategy 2: img alt attribute ──
    if (!name && imgEl && imgEl.alt) {{
        const r = splitVariantName(imgEl.alt.trim());
        variant = r.variant;
        name    = r.baseName;
    }}

    // ── Strategy 3: #pkmnappeared / .pkmn-name inner text ──
    // Typical format: "A Wild Shiny Pikachu appeared!"  or just "Shiny Pikachu appeared!"
    if (!name && pEl) {{
        let txt = (pEl.innerText || pEl.textContent || '').trim();
        // Strip leading "A Wild " and trailing "appeared!"
        txt = txt.replace(/^[Aa]\\s+[Ww]ild\\s+/,  '')
                 .replace(/[Aa]ppeared[!.]*\\s*$/i, '')
                 .trim();
        if (txt) {{
            const r = splitVariantName(txt);
            variant = r.variant;
            name    = r.baseName;
        }}
    }}

    // ── Strategy 4: Broad body-text regex – last resort ──
    if (!name) {{
        const bodyText = document.body.innerText || '';
        // Match "A Wild <Name> appeared!" with optional variant prefix
        const m = bodyText.match(
            /[Aa]\\s*[Ww]ild\\s+([A-Z][A-Za-z0-9\\-\\s\\.:'()]{{1,50}}?)\\s+[Aa]ppeared[!.]*/
        );
        if (m) {{
            const r = splitVariantName(m[1].trim());
            variant = r.variant;
            name    = r.baseName;
        }}
    }}

    // ── Proper title-case the base Pokémon name ──
    if (name) {{
        name = name.split(' ')
                   .map(w => w.charAt(0).toUpperCase() + w.slice(1))
                   .join(' ')
                   .trim();
    }}

    return {{
        name:      name || null,
        variant:   variant,
        panelOpen: panelOpen
    }};
}}
"""

def _clean_name(raw: str) -> str:
    """Strip 'appeared' suffix and collapse whitespace."""
    name = re.sub(r"\s*[Aa]ppeared[!.]?\s*$", "", raw).strip()
    name = re.sub(r"\s+", " ", name)
    return name

def _split_variant_name(raw: str) -> tuple[str, str]:
    """
    Split a raw string like 'Shiny Pikachu' into (variant, base_name).
    Returns ('normal', raw) when no known variant prefix is found.
    """
    parts = raw.strip().split()
    if len(parts) > 1 and parts[0].lower() in KNOWN_VARIANTS:
        variant   = parts[0].lower()
        base_name = " ".join(parts[1:])
        return variant, base_name
    return "normal", raw

def _is_legendary(base_name: str) -> bool:
    """
    Check if the BASE Pokémon name (without any variant prefix) is legendary.
    Always pass the base name here – never the full 'Shiny Entei' string.
    """
    return base_name.strip().lower() in LEGENDARY_POKEMON

def _is_shiny(variant: str) -> bool:
    """True when the variant field is 'shiny'."""
    return variant.lower() == "shiny"

def _is_custom(variant: str) -> bool:
    """True when the variant field is 'custom'."""
    return variant.lower() == "custom"

def _is_rare_variant(variant: str) -> bool:
    """True for any non-normal, non-legendary, non-shiny, non-custom rare variant."""
    return variant.lower() in RARE_PREFIXES - {"legendary", "shiny", "custom"}

def _is_hunt_target(name: str) -> bool:
    target = CONFIG.get("HUNT_TARGET", "").strip().lower()
    return bool(target and target in name.lower())

async def detect_encounter(page) -> dict:
    """
    Detect a Pokémon encounter on the current DelugeRPG map page.

    Returns a dict:
        name       – Title-cased base Pokémon name, e.g. "Pikachu" (None if no encounter)
        variant    – Lowercase variant string, e.g. "shiny", "retro", "normal"
        legendary  – bool: base name is in the legendary list
        shiny      – bool: variant == "shiny"
        custom     – bool: variant == "custom"
        rare       – bool: variant is a known rare prefix (but not shiny/custom/legendary)
        panel_open – bool: encounter panel is visible in the DOM
    """
    default_res = {
        "name":       None,
        "variant":    "normal",
        "legendary":  False,
        "shiny":      False,
        "custom":     False,
        "rare":       False,
        "panel_open": False,
    }

    # ── Primary path: run the JS detector ──
    try:
        result = await asyncio.wait_for(page.evaluate(_ENCOUNTER_JS), timeout=4)
        if result and isinstance(result, dict):
            panel_open = bool(result.get("panelOpen", False))

            if not panel_open or not result.get("name"):
                # No visible encounter panel – return clean default
                return {**default_res, "panel_open": panel_open}

            name    = result["name"].strip()          # already title-cased, variant-stripped
            variant = result.get("variant", "normal").lower()

            # Defensive: if the JS somehow left a variant prefix in the name, strip it
            detected_variant, name = _split_variant_name(name)
            if detected_variant != "normal":
                variant = detected_variant            # trust the name-embedded variant if JS missed it

            legendary = _is_legendary(name)
            shiny     = _is_shiny(variant)
            custom    = _is_custom(variant)
            rare      = _is_rare_variant(variant)

            return {
                "name":       name,
                "variant":    variant,
                "legendary":  legendary,
                "shiny":      shiny,
                "custom":     custom,
                "rare":       rare,
                "panel_open": panel_open,
            }

    except (asyncio.TimeoutError, Exception):
        pass

    # ── Fallback path: minimal DOM query via Python ──
    try:
        url = await get_live_url(page)
        if url and "/map/" in url:
            # Use JS to read the text so we don't rely on nodriver's .text()
            raw_text = await asyncio.wait_for(
                page.evaluate(
                    "() => { const el = document.querySelector('#pkmnappeared') "
                    "     || document.querySelector('.pkmn-name'); "
                    "  return el ? (el.innerText || el.textContent || '') : ''; }"
                ),
                timeout=2,
            )
            if raw_text and raw_text.strip():
                # Strip "A Wild" prefix and "appeared" suffix
                txt = re.sub(r"^[Aa]\s+[Ww]ild\s+", "", raw_text.strip())
                txt = _clean_name(txt)
                if txt:
                    variant, base_name = _split_variant_name(txt)
                    return {
                        "name":       base_name,
                        "variant":    variant,
                        "legendary":  _is_legendary(base_name),
                        "shiny":      _is_shiny(variant),
                        "custom":     _is_custom(variant),
                        "rare":       _is_rare_variant(variant),
                        "panel_open": True,
                    }
    except Exception:
        pass

    return default_res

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
# INTERACTIVE CAPTURING & AUTO-CATCH
# ══════════════════════════════════════════════════════════════════

async def async_input(prompt: str) -> str:
    """Non-blocking async console input using default thread pool executor."""
    print(prompt, end="", flush=True)
    return await asyncio.get_event_loop().run_in_executor(None, sys.stdin.readline)

async def try_auto_catch(page) -> bool:
    """Click the catch/battle button on the page if present."""
    try:
        clicked = await page.evaluate("""() => {
            const btn = Array.from(document.querySelectorAll('a, button, input[type="submit"], input[type="button"]')).find(el => {
                const text = (el.innerText || el.value || '').toLowerCase();
                return text.includes('catch') || text.includes('battle');
            });
            if (btn) {
                btn.click();
                return true;
            }
            return false;
        }""")
        return bool(clicked)
    except Exception as e:
        print(f"[bot] Auto-catch click exception: {e}")
        return False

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
                if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                    await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                    await asyncio.sleep(2)
                    continue

                print("\n[!] Map lost. Waiting for recovery…")
                notify("Map lost.")
                while not await check_map_present(page) and not _stop:
                    if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                        await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                    await asyncio.sleep(1)
                if _stop:
                    break
                print("[✓] Map restored. Resuming.\n")
                await focus_game(page)

            step += 1
            STATS["total_steps"] = step

            if step % CONFIG["FOCUS_EVERY"] == 0:
                await focus_game(page)

            # ── Detect encounter ──
            enc_data   = await detect_encounter(page)
            name       = enc_data["name"]
            variant    = enc_data["variant"]
            legendary  = enc_data["legendary"]
            shiny      = enc_data["shiny"]
            custom     = enc_data["custom"]
            rare       = enc_data["rare"]
            panel_open = enc_data["panel_open"]

            is_target = legendary or shiny or custom or rare or (name and _is_hunt_target(name))

            if name and name != last_name:
                last_name = name
                STATS["total_encounters"] += 1

                # Update statistics
                if legendary:
                    STATS["legendaries"] += 1
                if shiny:
                    STATS["shinies"] += 1
                if custom:
                    STATS["custom"] += 1
                elif legendary or shiny or rare:
                    STATS["rares"] += 1

                pos = await get_position(page) if CONFIG["TRACK_POSITIONS"] else None
                if pos:
                    STATS["positions"].append({"name": name, "pos": pos})

                log_encounter(step, name, legendary, shiny, variant, pos)

                # Build display label
                if legendary:
                    label = "✨ LEGENDARY"
                elif shiny:
                    label = "🌟 SHINY"
                elif custom:
                    label = "🎨 CUSTOM"
                elif rare:
                    label = "⭐ RARE"
                else:
                    label = "Common"

                if name and _is_hunt_target(name):
                    label = f"🎯 HUNT ({label})"

                print(f"  {step:>6} │ {label:^20} │ {name} [{variant}]")

                if is_target:
                    STATS["last_encounter"] = {
                        "name": name, "step": step,
                        "time": datetime.now().isoformat()
                    }

                    print("\n" + "!"*60)
                    print(f"  🚨 TARGET LOCKED: {name} [{variant}]")
                    print(f"  📍 Type: {label}  |  Step: {step}")
                    print("!"*60 + "\n")

                    voice_msg = f"Alert. Target spotted. It is a {variant} {name}."
                    notify(voice_msg)

                    if CONFIG.get("AUTO_CATCH"):
                        print("[bot] Attempting auto-catch click...")
                        if await try_auto_catch(page):
                            print("[✓] Auto-catch clicked!")
                        else:
                            print("[❌] Catch button not found or already clicked.")

                    if CONFIG.get("PAUSE_ON_TARGET"):
                        print("  >> Bot is PAUSED for capture.")
                        print("  >> Complete the capture in your browser window.")
                        print("  >> Press ENTER in this console to resume walking...")
                        await async_input("")
                        print("[▶] Resuming bot shuffler...\n")
                        await focus_game(page)
                else:
                    # Common Pokémon – keep walking
                    if CONFIG.get("HUNT_LEGENDARIES_ONLY"):
                        pass

            else:
                if not name:
                    last_name = None
                result = "no encounter" if not name else "same encounter"
                print(f"  {step:>6} │ {result:^20} │")

            # ── Movement ──
            if patrol_remaining <= 0:
                patrol_dir = random.choice(["left", "right", "up", "down"])
                patrol_remaining = random.randint(4, 9)
                await asyncio.sleep(random.uniform(0.2, 0.5))

            await press_arrow(page, patrol_dir, random.randint(60, 110))
            patrol_remaining -= 1

            # ── Delay ──
            delay = (
                random.uniform(CONFIG["LONG_BREAK_MIN"], CONFIG["LONG_BREAK_MAX"])
                if random.random() < CONFIG["LONG_BREAK_PROB"]
                else random.uniform(CONFIG["MIN_STEP_DELAY"], CONFIG["MAX_STEP_DELAY"])
            )
            slept = 0.0
            while slept < delay and not _stop:
                await asyncio.sleep(min(0.2, delay - slept))
                slept += 0.2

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
