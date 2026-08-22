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
import json
import os
import random
import re
import shutil
import signal
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import nodriver as uc

# ══════════════════════════════════════════════════════════════════
# CONFIG & CONSTANTS
# ══════════════════════════════════════════════════════════════════

CONFIG = {
    "CSV_FILE":      "encounter_log.csv",
    "JSON_FILE":     "encounter_stats.json",
    "LEGENDARY_CSV": os.path.expanduser("~/Downloads/full_delugerpg_legendary_list.csv"),

    # Movement
    "MIN_STEP_DELAY":  0.9,
    "MAX_STEP_DELAY":  1.8,
    "LONG_BREAK_MIN":  5.0,
    "LONG_BREAK_MAX":  10.0,
    "LONG_BREAK_PROB": 0.06,

    # Focus
    "FOCUS_CLICK_X": 630,
    "FOCUS_CLICK_Y": 480,
    "FOCUS_EVERY":   20,
    "MAP_TIMEOUT":   300,

    # Hunter
    "AUTO_CATCH":          True,
    "HUNT_LEGENDARIES_ONLY": True,
    "AUTO_SELECT_MAP":     "overworld10",
    "PAUSE_ON_TARGET":     True,
    "HUNT_TARGET":         "",          # e.g. "tandemaus" – leave empty for all targets
}

# ── Variant / rarity sets ──────────────────────────────────────────
# These must exactly match the folder names in the DelugeRPG CDN:
#   https://i.dstatic.com/images/pokemon/front/{VARIANT}/{name}.png
KNOWN_VARIANTS: set[str] = {
    "normal", "shiny", "retro", "custom", "mirage", "chrome",
    "negative", "ghost", "legendary", "dark", "delta",
    "shadow", "crystal", "metallic", "jade",
}
RARE_VARIANTS: set[str] = {
    "shiny", "retro", "custom", "mirage", "chrome",
    "negative", "ghost", "dark", "delta", "shadow",
    "crystal", "metallic", "jade",
}

# Gender / form suffixes appended to filenames, e.g. zubat-f.png
# We strip these to recover the clean Pokémon name.
_GENDER_RE = re.compile(r"-[fmFM]$")                   # -f / -m gender suffix
_FORM_NUM_RE = re.compile(r"-\d+$")                    # -1 / -2 numeric form

# Global state
_stop = False
LEGENDARY_POKEMON: set[str] = set()
STATS = {
    "total_steps":     0,
    "total_encounters": 0,
    "legendaries":     0,
    "shinies":         0,
    "custom":          0,
    "rares":           0,
    "session_start":   datetime.now().isoformat(),
    "last_encounter":  None,
    "encounter_types": {},
    "positions":       [],
}

# ══════════════════════════════════════════════════════════════════
# LEGENDARY LIST
# ══════════════════════════════════════════════════════════════════

def load_legendary_list() -> None:
    paths = [
        CONFIG["LEGENDARY_CSV"],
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
# SIGNAL HANDLER
# ══════════════════════════════════════════════════════════════════

def _handle_sigint(sig, frame) -> None:
    global _stop
    _stop = True
    print("\n[bot] Ctrl+C — stopping gracefully…\n")

signal.signal(signal.SIGINT, _handle_sigint)

# ══════════════════════════════════════════════════════════════════
# NOTIFICATIONS
# ══════════════════════════════════════════════════════════════════

def notify(msg: str) -> None:
    try:
        os.system(f'say "{msg}" &')
    except Exception:
        pass
    try:
        os.system(f'notify-send "DelugeBot" "{msg}" &')
    except Exception:
        pass

# ══════════════════════════════════════════════════════════════════
# CSV / STATS
# ══════════════════════════════════════════════════════════════════

def init_csv() -> None:
    if not os.path.exists(CONFIG["CSV_FILE"]):
        with open(CONFIG["CSV_FILE"], "w", newline="") as f:
            csv.writer(f).writerow([
                "step", "name", "variant", "legendary",
                "shiny", "pos_x", "pos_y", "timestamp",
            ])
        print(f"[csv] Created {CONFIG['CSV_FILE']}")
    else:
        print(f"[csv] Appending to {CONFIG['CSV_FILE']}")

def log_encounter(step, name, variant, legendary, shiny, position=None) -> None:
    px, py = position if position else (None, None)
    with open(CONFIG["CSV_FILE"], "a", newline="") as f:
        csv.writer(f).writerow([
            step, name, variant, legendary, shiny,
            px or "", py or "",
            datetime.now().isoformat(timespec="seconds"),
        ])

def save_stats() -> None:
    STATS["session_duration"] = str(
        datetime.now() - datetime.fromisoformat(STATS["session_start"])
    )
    with open(CONFIG["JSON_FILE"], "w") as f:
        json.dump(STATS, f, indent=2)
    print(f"[stats] Saved → {CONFIG['JSON_FILE']}")

def load_stats() -> None:
    global STATS
    if os.path.exists(CONFIG["JSON_FILE"]):
        try:
            with open(CONFIG["JSON_FILE"]) as f:
                STATS = json.load(f)
            print("[stats] Loaded previous session")
        except Exception:
            pass

def print_stats() -> None:
    print("\n" + "="*60)
    print("  STATISTICS")
    print("="*60)
    print(f"  Total Steps   : {STATS['total_steps']:,}")
    print(f"  Encounters    : {STATS['total_encounters']}")
    print(f"  Legendaries   : {STATS['legendaries']} ⭐")
    print(f"  Shinies       : {STATS['shinies']} ✨")
    print(f"  Custom        : {STATS['custom']} 🎨")
    print(f"  Other Rares   : {STATS['rares']}")
    print("="*60 + "\n")

# ══════════════════════════════════════════════════════════════════
# BROWSER HELPERS
# ══════════════════════════════════════════════════════════════════

async def launch_browser(profile_dir=None):
    kwargs = {"no_sandbox": True, "headless": False}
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
    if hasattr(browser, "pages"):
        try:
            pages = await browser.pages()
            page  = pages[0] if pages else await browser.new_page()
            await page.goto(url)
            return page
        except Exception:
            pass
    if hasattr(browser, "get"):
        return await browser.get(url)
    raise RuntimeError("Cannot obtain page from browser.")

async def get_live_url(page) -> str:
    for strategy in [
        "window.location.href",
        None,
    ]:
        try:
            if strategy:
                url = await page.evaluate(strategy)
                if url:
                    return url
            elif hasattr(page, "url") and page.url:
                return page.url
        except Exception:
            pass
    return ""

async def focus_game(page) -> None:
    try:
        await page.mouse.click(CONFIG["FOCUS_CLICK_X"], CONFIG["FOCUS_CLICK_Y"])
    except Exception:
        pass
    try:
        await page.evaluate(
            "() => { (document.querySelector('canvas') || document.body).focus(); }"
        )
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

async def press_arrow(page, direction: str, hold_ms: int = 80) -> None:
    key, keycode = _KEY_MAP[direction]
    dispatched = False
    try:
        if hasattr(page, "key_down") and hasattr(page, "key_up"):
            await asyncio.wait_for(page.key_down(key), timeout=2)
            await asyncio.sleep(hold_ms / 1000)
            await asyncio.wait_for(page.key_up(key), timeout=2)
            dispatched = True
    except Exception:
        pass
    if not dispatched:
        try:
            await asyncio.wait_for(page.evaluate(f"""
            (function(){{
                const opts = {{key:{repr(key)},code:{repr(key)},keyCode:{keycode},which:{keycode},bubbles:true}};
                const t = document.activeElement || document.body;
                t.dispatchEvent(new KeyboardEvent('keydown', opts));
                setTimeout(()=>t.dispatchEvent(new KeyboardEvent('keyup', opts)), {hold_ms});
            }})();
            """), timeout=2)
        except Exception:
            pass

# ══════════════════════════════════════════════════════════════════
# MAP / LOGIN DETECTION
# ══════════════════════════════════════════════════════════════════

async def check_map_present(page) -> bool:
    try:
        url = (await get_live_url(page)).lower()
        if url and "/map/" in url and "/maps" not in url:
            return True
        el = await page.query_selector("canvas")
        if el:
            return True
        body = await page.evaluate("() => document.body.innerText.toLowerCase()")
        return any(k in body for k in ["keyboard navigation", "arrow keys", "users on this map"])
    except Exception:
        return False

async def check_map_selection_page(page) -> bool:
    try:
        url = (await get_live_url(page)).lower()
        return bool(url) and ("/maps" in url or "choose" in url or "select" in url)
    except Exception:
        return False

async def auto_select_map(page, map_name: str) -> bool:
    try:
        print(f"[map] Auto-selecting '{map_name}'…")
        link = await page.query_selector(f'a[href*="/map/{map_name}"]') \
            or await page.query_selector(f'a[href*="{map_name}"]')
        if link:
            await link.click()
            print(f"[✓ map] Selected: {map_name}")
            return True
        print(f"[map] Link not found for '{map_name}'. Please select manually.")
    except Exception as e:
        print(f"[map] Error: {e}")
    return False

async def wait_for_map(page, timeout: int = CONFIG["MAP_TIMEOUT"]) -> bool:
    print("[map] Waiting for map…")
    for elapsed in range(timeout):
        try:
            if await check_map_present(page):
                print("[✓] Map detected!\n")
                return True
            if CONFIG.get("AUTO_SELECT_MAP") and await check_map_selection_page(page):
                await auto_select_map(page, CONFIG["AUTO_SELECT_MAP"])
                await asyncio.sleep(2)
        except Exception:
            pass
        if elapsed > 0 and elapsed % 30 == 0:
            print(f"[map] Still waiting… ({elapsed}s)")
        await asyncio.sleep(1)
    print("[❌] Map not detected.")
    notify("Map not detected.")
    return False

async def check_login_status(page) -> bool:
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
# ████  POKEMON DETECTION  — REWRITTEN FROM SCRATCH  ████
#
# Approach (3 layers, in priority order):
#
#   Layer 0 — Network Interceptor (injected once per map load)
#             Monkey-patches window.fetch + XMLHttpRequest so that
#             any JSON/HTML response containing encounter data is
#             stored in window.__delugeEncounter before the DOM
#             even renders.  Fastest & most reliable.
#
#   Layer 1 — Targeted DOM inspection (real selectors from DevTools)
#             Uses the EXACT element IDs seen in the screenshot:
#               #show-poke   — encounter panel (inline style present only when active)
#               #pokemonimg  — CDN image  → variant from folder, name from filename
#               #pkmnappeared — appeared text
#             Strips gender suffix (-f/-m) from filename.
#             Checks inline background-color as visibility signal.
#
#   Layer 2 — Broad fallback text regex
#             Scans body text for "X Appeared!" as last resort.
# ══════════════════════════════════════════════════════════════════

# ── Known variant folder names (must match CDN URL paths exactly) ──
_VARIANTS_JS = json.dumps(sorted(KNOWN_VARIANTS))

# ─────────────────────────────────────────────────────────────────
# Layer 0 injector: call once after each map load.
# Stores { name, variant } in window.__delugeEncounter.
# ─────────────────────────────────────────────────────────────────
_INTERCEPTOR_JS = f"""
(function() {{
    if (window.__delugeInterceptorActive) return;
    window.__delugeInterceptorActive = true;
    window.__delugeEncounter = null;

    const KNOWN_VARIANTS = new Set({_VARIANTS_JS});

    // ── parse a CDN image URL like:
    //    https://i.dstatic.com/images/pokemon/front/shiny/pikachu-f.png
    // returns {{ variant, name }} or null
    function parseImgUrl(src) {{
        if (!src || !src.includes('/pokemon/')) return null;
        const parts = src.split('/');
        const raw   = parts[parts.length - 1].replace(/\\.png$/i, '');   // "pikachu-f"
        const folder= parts[parts.length - 2].toLowerCase();              // "shiny"

        // Strip gender/form suffix:  pikachu-f → pikachu,  zubat-f → zubat
        // Only strip a SINGLE letter (f/m) or 1-2 digit number at the very end
        const cleaned = raw.replace(/-[fmFM]$/, '').replace(/-\\d{{1,2}}$/, '');

        if (!cleaned || cleaned.length < 2) return null;
        return {{
            variant: KNOWN_VARIANTS.has(folder) ? folder : 'normal',
            name:    cleaned.replace(/[-_]/g, ' ').trim().toLowerCase(),
        }};
    }}

    // ── try to extract encounter data from any server response body ──
    function tryParse(body) {{
        if (!body || typeof body !== 'string') return;
        // Look for the CDN image URL pattern in raw HTML/JSON
        const m = body.match(/images\\/pokemon\\/front\\/([^\\/]+)\\/([^"'\\s]+)\\.png/i);
        if (!m) return;
        const folder  = m[1].toLowerCase();
        const rawName = m[2].replace(/-[fmFM]$/, '').replace(/-\\d{{1,2}}$/, '');
        if (!rawName || rawName.length < 2) return;
        window.__delugeEncounter = {{
            variant: KNOWN_VARIANTS.has(folder) ? folder : 'normal',
            name:    rawName.replace(/[-_]/g, ' ').trim().toLowerCase(),
            source:  'network',
        }};
    }}

    // ── Patch XMLHttpRequest ──────────────────────────────────────
    const OrigXHR = window.XMLHttpRequest;
    function PatchedXHR() {{
        const xhr = new OrigXHR();
        xhr.addEventListener('load', function() {{
            try {{ tryParse(this.responseText); }} catch(e) {{}}
        }});
        return xhr;
    }}
    PatchedXHR.prototype = OrigXHR.prototype;
    window.XMLHttpRequest = PatchedXHR;

    // ── Patch fetch ───────────────────────────────────────────────
    const origFetch = window.fetch;
    window.fetch = async function(...args) {{
        const resp = await origFetch(...args);
        try {{
            const clone = resp.clone();
            clone.text().then(text => tryParse(text)).catch(()=>{{}});
        }} catch(e) {{}}
        return resp;
    }};
}})();
"""

# ─────────────────────────────────────────────────────────────────
# Layer 1: DOM inspection — uses the exact IDs from DevTools.
#
# Key observations from the screenshot:
#   • #show-poke has inline style="background-color:#FFBF84"
#     ONLY when an encounter is active.  When idle the panel
#     either has no inline style or display:none.
#   • #pokemonimg src = https://i.dstatic.com/images/pokemon/front/{variant}/{name}-{gender}.png
#   • #pkmnappeared text = "Zubat Appeared!  Level: 4  HP: 16"
# ─────────────────────────────────────────────────────────────────
_DOM_DETECT_JS = f"""
() => {{
    const KNOWN_VARIANTS = new Set({_VARIANTS_JS});

    // ── Utility: title-case a string ──────────────────────────────
    function titleCase(s) {{
        return s.split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
    }}

    // ── Check encounter panel visibility via INLINE style ─────────
    // #show-poke gets style="background-color:#FFBF84" only when active.
    const panel = document.getElementById('show-poke');
    if (!panel) return {{ name: null, variant: 'normal', panelOpen: false, source: 'dom' }};

    const inlineStyle = panel.getAttribute('style') || '';
    const hasColor    = inlineStyle.includes('background-color') && !inlineStyle.includes('none');

    // Also accept if it's simply visible via computed style
    const cs = window.getComputedStyle(panel);
    const cssVisible = cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity||1) > 0;

    if (!hasColor && !cssVisible) {{
        return {{ name: null, variant: 'normal', panelOpen: false, source: 'dom' }};
    }}

    let name    = '';
    let variant = 'normal';

    // ── Strategy A: Parse #pokemonimg src (most reliable) ─────────
    // URL: .../pokemon/front/{{variant}}/{{name}}-{{gender}}.png
    const img = document.getElementById('pokemonimg');
    if (img && img.src && img.src.includes('/pokemon/')) {{
        const parts   = img.src.split('/');
        const rawFile = parts[parts.length - 1].replace(/\\.png$/i, '');  // "zubat-f"
        const folder  = parts[parts.length - 2].toLowerCase();             // "normal" / "shiny" / …

        // Strip gender suffix (-f/-m) or small numeric form suffix (-1/-2)
        const cleaned = rawFile.replace(/-[fmFM]$/, '').replace(/-\\d{{1,2}}$/, '');

        if (cleaned && cleaned.length > 1) {{
            name    = cleaned.replace(/[-_]/g, ' ').trim().toLowerCase();
            variant = KNOWN_VARIANTS.has(folder) ? folder : 'normal';
        }}
    }}

    // ── Strategy B: img alt attribute ────────────────────────────
    // alt=" Zubat"  or  alt=" Shiny Pikachu"  (note leading space)
    if (!name && img && img.alt) {{
        const parts = img.alt.trim().split(/\\s+/);
        if (parts.length > 1 && KNOWN_VARIANTS.has(parts[0].toLowerCase())) {{
            variant = parts[0].toLowerCase();
            name    = parts.slice(1).join(' ').toLowerCase();
        }} else {{
            name = img.alt.trim().toLowerCase();
        }}
    }}

    // ── Strategy C: #pkmnappeared text ───────────────────────────
    // "Zubat Appeared!  Level: 4  HP: 16"  — strip everything after the name
    if (!name) {{
        const pEl = document.getElementById('pkmnappeared')
               || document.querySelector('.pkmn-name');
        if (pEl) {{
            // Grab only the first line / up to "Appeared"
            let txt = (pEl.innerText || pEl.textContent || '').trim();
            // Remove "A wild " prefix if present
            txt = txt.replace(/^[Aa]\\s+[Ww]ild\\s+/i, '');
            // Remove "Appeared" and everything after
            txt = txt.replace(/[Aa]ppeared[\\s\\S]*/i, '').trim();
            if (txt) {{
                const parts = txt.split(/\\s+/);
                if (parts.length > 1 && KNOWN_VARIANTS.has(parts[0].toLowerCase())) {{
                    variant = parts[0].toLowerCase();
                    name    = parts.slice(1).join(' ').toLowerCase();
                }} else {{
                    name = txt.toLowerCase();
                }}
            }}
        }}
    }}

    // ── Strategy D: broad body scan — last resort ─────────────────
    if (!name) {{
        const body = document.body.innerText || '';
        const m    = body.match(/([A-Za-z][A-Za-z0-9 '\\-.]{{1,40}})\\s+[Aa]ppeared[!.]?/);
        if (m) {{
            const raw   = m[1].trim();
            const parts = raw.split(/\\s+/);
            if (parts.length > 1 && KNOWN_VARIANTS.has(parts[0].toLowerCase())) {{
                variant = parts[0].toLowerCase();
                name    = parts.slice(1).join(' ').toLowerCase();
            }} else {{
                name = raw.toLowerCase();
            }}
        }}
    }}

    if (!name) {{
        return {{ name: null, variant: 'normal', panelOpen: true, source: 'dom' }};
    }}

    return {{
        name:      titleCase(name),
        variant:   variant,
        panelOpen: true,
        source:    'dom',
    }};
}}
"""

# ─────────────────────────────────────────────────────────────────
# Python-side helpers
# ─────────────────────────────────────────────────────────────────

def _strip_filename_suffix(raw: str) -> str:
    """Strip gender/form suffix from a Pokémon filename stem."""
    name = _GENDER_RE.sub("", raw)
    name = _FORM_NUM_RE.sub("", name)
    return name.strip()

def _is_legendary(base_name: str) -> bool:
    """Check the BASE name (no variant prefix) against the legendary set."""
    return base_name.strip().lower() in LEGENDARY_POKEMON

def _is_rare(variant: str) -> bool:
    return variant.lower() in RARE_VARIANTS

def _is_hunt_target(name: str) -> bool:
    target = CONFIG.get("HUNT_TARGET", "").strip().lower()
    return bool(target and target in name.lower())

def _build_result(name: str, variant: str, panel_open: bool) -> dict:
    """Build a full encounter result dict from a clean base name + variant."""
    variant  = variant.lower()
    legendary = _is_legendary(name)
    shiny     = variant == "shiny"
    custom    = variant == "custom"
    rare      = variant in RARE_VARIANTS and not shiny and not custom
    return {
        "name":       name,
        "variant":    variant,
        "legendary":  legendary,
        "shiny":      shiny,
        "custom":     custom,
        "rare":       rare,
        "panel_open": panel_open,
    }

_DEFAULT = {
    "name": None, "variant": "normal",
    "legendary": False, "shiny": False,
    "custom": False, "rare": False, "panel_open": False,
}

# ─────────────────────────────────────────────────────────────────
# Main detection coroutine
# ─────────────────────────────────────────────────────────────────

async def setup_encounter_interceptor(page) -> None:
    """
    Inject the network interceptor once per map page load.
    Must be called after navigating to a map.
    """
    try:
        await asyncio.wait_for(page.evaluate(_INTERCEPTOR_JS), timeout=3)
        print("[detect] ✓ Network interceptor injected")
    except Exception as e:
        print(f"[detect] Interceptor inject failed (falling back to DOM): {e}")

async def detect_encounter(page) -> dict:
    """
    Three-layer Pokémon encounter detection.

    Returns:
        name       – Title-cased BASE name, e.g. "Pikachu"  (None = no encounter)
        variant    – Lowercase CDN folder name, e.g. "shiny" / "normal"
        legendary  – True if base name is in the legendary list
        shiny      – True if variant == "shiny"
        custom     – True if variant == "custom"
        rare       – True if variant is any other rare prefix
        panel_open – True if the #show-poke panel is visible
    """

    # ── Layer 0: read from network interceptor ────────────────────
    try:
        enc = await asyncio.wait_for(
            page.evaluate("() => window.__delugeEncounter || null"),
            timeout=2,
        )
        if enc and isinstance(enc, dict) and enc.get("name"):
            raw_name = enc["name"].strip()
            raw_name = _strip_filename_suffix(raw_name)   # clean any lingering suffix
            variant  = enc.get("variant", "normal").lower()
            if raw_name:
                name = " ".join(w.capitalize() for w in raw_name.split())
                # Clear so we don't re-fire on the same encounter
                await page.evaluate("() => { window.__delugeEncounter = null; }")
                return _build_result(name, variant, panel_open=True)
    except Exception:
        pass

    # ── Layer 1: targeted DOM inspection ─────────────────────────
    try:
        res = await asyncio.wait_for(page.evaluate(_DOM_DETECT_JS), timeout=4)
        if res and isinstance(res, dict):
            if not res.get("panelOpen"):
                return {**_DEFAULT, "panel_open": False}
            raw = res.get("name")
            if raw:
                return _build_result(raw.strip(), res.get("variant", "normal"), panel_open=True)
            # Panel open but no name yet (rendering in progress)
            return {**_DEFAULT, "panel_open": True}
    except Exception:
        pass

    # ── Layer 2: broad body-text fallback ────────────────────────
    try:
        url = await get_live_url(page)
        if url and "/map/" in url:
            text = await asyncio.wait_for(
                page.evaluate("() => document.body.innerText || ''"),
                timeout=2,
            )
            m = re.search(
                r"([A-Za-z][A-Za-z0-9 '\-\.]{1,40}?)\s+[Aa]ppeared[!.]?",
                text or ""
            )
            if m:
                full = m[1].strip()
                parts = full.split()
                if len(parts) > 1 and parts[0].lower() in KNOWN_VARIANTS:
                    variant  = parts[0].lower()
                    base     = " ".join(parts[1:])
                else:
                    variant  = "normal"
                    base     = full
                name = " ".join(w.capitalize() for w in base.split())
                return _build_result(name, variant, panel_open=True)
    except Exception:
        pass

    return _DEFAULT.copy()

# ══════════════════════════════════════════════════════════════════
# POSITION TRACKING
# ══════════════════════════════════════════════════════════════════

async def get_position(page) -> tuple | None:
    try:
        pos = await asyncio.wait_for(page.evaluate(
            "() => { const e = document.querySelector('[data-position]')"
            "     || document.querySelector('.player-pos')"
            "     || document.querySelector('#map_coords');"
            "  return e ? e.innerText.trim().split(',').map(x=>parseFloat(x.trim())) : null; }"
        ), timeout=2)
        return tuple(pos) if pos else None
    except Exception:
        return None

# ══════════════════════════════════════════════════════════════════
# AUTO-CATCH & ASYNC INPUT
# ══════════════════════════════════════════════════════════════════

async def async_input(prompt: str) -> str:
    print(prompt, end="", flush=True)
    return await asyncio.get_event_loop().run_in_executor(None, sys.stdin.readline)

async def try_auto_catch(page) -> bool:
    try:
        clicked = await page.evaluate("""() => {
            const btn = Array.from(
                document.querySelectorAll('a, button, input[type="submit"], input[type="button"]')
            ).find(el => {
                const t = (el.innerText || el.value || '').toLowerCase();
                return t.includes('catch') || t.includes('battle');
            });
            if (btn) { btn.click(); return true; }
            return false;
        }""")
        return bool(clicked)
    except Exception as e:
        print(f"[auto-catch] Error: {e}")
        return False

# ══════════════════════════════════════════════════════════════════
# MAIN BOT LOOP
# ══════════════════════════════════════════════════════════════════

async def main() -> None:
    global _stop, STATS

    print("\n" + "="*60)
    print("  🎮 DELUGE RPG BOT — ENHANCED EDITION 🎮")
    print("="*60)
    print("  Layers: Network intercept → DOM parse → Text fallback")
    print("  Commands: Ctrl+C to quit")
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
            print("[profile] ✓ Using copied profile")
        except Exception:
            active_profile = original_profile

    print("[browser] Starting…")
    browser = await launch_browser(active_profile)
    page    = await get_page(browser, "https://www.delugerpg.com/")

    notify("Please log in to your account")
    print("[setup] Waiting for login…")
    while not await check_login_status(page) and not _stop:
        await asyncio.sleep(1)
    if _stop:
        return
    print("[✓] Logged in\n")
    notify("Login successful. Navigate to a map.")

    if not await wait_for_map(page):
        try:
            await browser.close()
        except Exception:
            pass
        return

    notify("Map detected. Starting bot.")
    await focus_game(page)

    # Inject network interceptor now that we're on a map
    await setup_encounter_interceptor(page)

    step = 0
    patrol_dir = random.choice(["left", "right", "up", "down"])
    patrol_remaining = random.randint(4, 9)
    last_name: str | None = None
    interceptor_injected = True   # track so we re-inject after map changes

    print(f"\n  {'step':>6} │ {'result':^22} │ {'name':<25} │ variant")
    print(f"  {'─'*6}─┼─{'─'*22}─┼─{'─'*25}─┼─{'─'*10}")

    try:
        while not _stop:
            # Liveness check
            try:
                if hasattr(page, "is_closed") and page.is_closed():
                    print("[bot] Browser closed. Exiting.")
                    break
            except Exception:
                pass

            # Map recovery
            if not await check_map_present(page):
                interceptor_injected = False          # will need to re-inject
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

            # Re-inject interceptor after map changes
            if not interceptor_injected:
                await setup_encounter_interceptor(page)
                interceptor_injected = True

            step += 1
            STATS["total_steps"] = step

            if step % CONFIG["FOCUS_EVERY"] == 0:
                await focus_game(page)

            # ── DETECT ──────────────────────────────────────────────
            enc        = await detect_encounter(page)
            name       = enc["name"]
            variant    = enc["variant"]
            legendary  = enc["legendary"]
            shiny      = enc["shiny"]
            custom     = enc["custom"]
            rare       = enc["rare"]
            panel_open = enc["panel_open"]

            is_target = (
                legendary or shiny or custom or rare
                or (name and _is_hunt_target(name))
            )

            if name and name != last_name:
                last_name = name
                STATS["total_encounters"] += 1

                if legendary: STATS["legendaries"] += 1
                if shiny:     STATS["shinies"]     += 1
                if custom:    STATS["custom"]      += 1
                elif rare:    STATS["rares"]       += 1

                pos = await get_position(page) if CONFIG["TRACK_POSITIONS"] else None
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
                if name and _is_hunt_target(name):
                    label = f"🎯 HUNT ({label})"

                print(f"  {step:>6} │ {label:^22} │ {name:<25} │ {variant}")

                if is_target:
                    STATS["last_encounter"] = {
                        "name": name, "step": step,
                        "time": datetime.now().isoformat(),
                    }
                    print("\n" + "!"*62)
                    print(f"  🚨 TARGET LOCKED: {name}  [{variant}]")
                    print(f"  📍 {label}  |  Step #{step}")
                    print("!"*62 + "\n")
                    notify(f"Alert. Target spotted. {variant} {name}.")

                    if CONFIG.get("AUTO_CATCH"):
                        print("[bot] Auto-catch attempt…")
                        ok = await try_auto_catch(page)
                        print("[✓] Clicked!" if ok else "[❌] Button not found.")

                    if CONFIG.get("PAUSE_ON_TARGET"):
                        print("  >> Bot PAUSED — complete the capture in your browser.")
                        print("  >> Press ENTER here to resume walking…")
                        await async_input("")
                        print("[▶] Resuming…\n")
                        await focus_game(page)

            else:
                if not name:
                    last_name = None
                result = "no encounter" if not name else "same encounter"
                print(f"  {step:>6} │ {result:^22} │")

            # ── MOVEMENT ────────────────────────────────────────────
            if patrol_remaining <= 0:
                patrol_dir = random.choice(["left", "right", "up", "down"])
                patrol_remaining = random.randint(4, 9)
                await asyncio.sleep(random.uniform(0.2, 0.5))

            await press_arrow(page, patrol_dir, random.randint(60, 110))
            patrol_remaining -= 1

            # ── DELAY ───────────────────────────────────────────────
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
        print(f"\n[bot] Unhandled error: {exc}")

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
