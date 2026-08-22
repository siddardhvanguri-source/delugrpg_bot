import asyncio
import random
import os
import csv
import sys
import time
import json
import logging
import numpy as np
import nodriver as uc
from datetime import datetime
from typing import List, Set, Tuple, Optional, Dict

# ==============================================================================
# 1. CORE LOGGING & AUDIT TRAIL
# ==============================================================================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[logging.FileHandler("phantom_audit.log"), logging.StreamHandler()]
)
logger = logging.getLogger("PhantomEngine")

# ==============================================================================
# 2. CONFIGURATION & HEURISTICS (THE BRAIN)
# ==============================================================================
class Config:
    TARGET_URL = "https://www.delugerpg.com/map/overworld10"
    CSV_LOG = "phantom_session_results.csv"
    LEGENDARY_DATABASE = "/Users/siddardh/Downloads/full_delugerpg_legendary_list.csv"
    
    # Test mode: Set to a specific Pokémon name to hunt for (e.g., "zubat", "pikachu")
    # Leave empty ("") for normal mode (hunt legendaries only)
    HUNT_TARGET = "zubat"
    
    # Live page inspection mode: use DOM state and element data instead of guessing
    LIVE_DOM_READ = True
    SCREEN_CAPTURE_ON_FAIL = True
    
    # Behavioral mode: reduce artificial breaks when live state is available
    ENABLE_BREAKS = False
    
    # Rarity definitions for the bypass algorithm
    RARE_KEYWORDS = ["shiny", "retro", "custom", "mirage", "chrome", "negative", "ghost", "legendary"]
    
    # Gaussian Behavioral Constants (mimics human nerve response)
    MU = 0.6             # Median response time for live analysis
    SIGMA = 0.2          # Standard deviation
    MIN_SLEEP = 0.35     # Hardware floor
    
    # Probability Matrix
    PROB_MICRO_BREAK = 0.00   # 0% chance of a look-away by default
    PROB_MOUSE_JIGGLE = 0.00  # 0% chance of moving cursor randomly by default
    PROB_DIR_CHANGE = 0.12    # 12% chance to change patrol direction
    
    # CDP Constants
    KEY_MAP = {"up": 38, "down": 40, "left": 37, "right": 39}

# ==============================================================================
# 3. BEHAVIORAL SIMULATION (ALGORITHM BYPASS)
# ==============================================================================
class BehaviorModule:
    """Handles timing and optional movement patterns when live DOM access is unavailable."""
    
    @staticmethod
    async def human_delay():
        """Applies a delay calibrated for live analysis."""
        delay = np.random.normal(Config.MU, Config.SIGMA)
        delay = max(Config.MIN_SLEEP, delay)
        await asyncio.sleep(delay)

    @staticmethod
    async def perform_micro_break():
        """Simulates a human being distracted or checking a phone."""
        if Config.ENABLE_BREAKS and random.random() < Config.PROB_MICRO_BREAK:
            duration = random.uniform(2.0, 8.0)
            logger.info(f"Behavioral Simulation: Taking a {duration:.2f}s distraction break.")
            await asyncio.sleep(duration)

    @staticmethod
    async def jiggle_mouse(page):
        """Simulates human hand micro-movements on the map."""
        if Config.ENABLE_BREAKS and random.random() < Config.PROB_MOUSE_JIGGLE:
            x, y = random.randint(100, 700), random.randint(100, 700)
            await page.mouse_move(x, y)

# ==============================================================================
# 4. DATA ENGINE (DATABASE INTEGRATION)
# ==============================================================================
class DataModule:
    def __init__(self):
        self.legendaries = self.load_db()

    def load_db(self) -> Set[str]:
        db = set()
        try:
            if os.path.exists(Config.LEGENDARY_DATABASE):
                with open(Config.LEGENDARY_DATABASE, 'r') as f:
                    reader = csv.reader(f)
                    next(reader)
                    for row in reader:
                        if row: db.add(row[0].strip().lower())
                logger.info(f"Database: Loaded {len(db)} legendaries.")
            else:
                logger.error("Database: CSV NOT FOUND at path provided.")
        except Exception as e:
            logger.error(f"Database: Error loading data: {e}")
        return db

    def log_result(self, step, pos, name, status):
        file_exists = os.path.isfile(Config.CSV_LOG)
        with open(Config.CSV_LOG, 'a', newline='') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Timestamp", "Step", "Position", "Species", "Status"])
            writer.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), step, pos, name, status])

# ==============================================================================
# 5. PROTOCOL ENGINE (CORE EXECUTION)
# ==============================================================================
class PhantomEngine:
    def __init__(self):
        self.browser = None
        self.page = None
        self.data = DataModule()
        self.step_count = 0
        self.last_encounter = {
            "name": "",
            "variant": "",
            "coords": "",
            "timestamp": 0.0
        }
        self.patrol_dir = "right"
        self.patrol_remaining = 0

    async def initialize(self):
        """Launches a persistent browser session with protocol-level controls."""
        logger.info("Engine: Initializing Protocol-Level Automation...")
        
        # Isolated profile to keep you logged in permanently
        profile = os.path.join(os.getcwd(), "phantom_profile_v2")
        self.browser = await uc.start(user_data_dir=profile, headless=False, no_sandbox=True)
        self.page = await self.browser.get(Config.TARGET_URL)
        
        # Wait for map load
        await asyncio.sleep(5)
        logger.info("Engine: Systems Online. Monitoring Map Grid.")

    async def capture_display(self, path: str = "screen_capture.png"):
        """Capture the current browser display when DOM extraction fails."""
        try:
            await self.page.screenshot(path=path, full_page=False)
            logger.info(f"Screen captured to {path}")
        except Exception as e:
            logger.debug(f"Screen capture failed: {e}")

    def is_new_encounter(self, coords: str, name: str, variant: str) -> bool:
        """Detect whether the current appearance is a new Pokémon encounter."""
        now = time.time()
        prev = self.last_encounter
        if name != prev["name"] or variant != prev["variant"] or coords != prev["coords"]:
            return True
        if now - prev["timestamp"] > 20.0:
            return True
        return False

    def clear_encounter_if_needed(self):
        """Reset the encounter state once the panel has disappeared."""
        prev = self.last_encounter
        if prev["name"]:
            logger.debug("Encounter cleared: the Pokémon panel is gone.")
            self.last_encounter = {"name": "", "variant": "", "coords": "", "timestamp": 0.0}

    async def get_secure_state(self) -> Tuple[str, str, str, bool]:
        """
        IMPROVED: Extracts Pokémon state from page DOM and image metadata.
        Returns: (coords, pokemon_name, variant_type, panel_open)
        """
        try:
            result = await self.page.evaluate("""() => {
                const cEl = document.querySelector('#map_coords');
                const pEl = document.querySelector('#pkmnappeared');
                const imgEl = document.querySelector('#pokemonimg');
                const infoPanel = document.querySelector('#show-poke');

                let coords = cEl ? cEl.innerText.trim() : "0,0";
                let name = "";
                let variant = "";
                let panelOpen = false;

                if (imgEl || pEl || infoPanel) {
                    panelOpen = true;
                }

                if (imgEl && imgEl.src) {
                    const parts = imgEl.src.split('/');
                    if (parts.length >= 6) {
                        variant = parts[parts.length - 2].toLowerCase();
                        name = parts[parts.length - 1].replace('.png', '').toLowerCase();
                    }
                }

                if (!name && imgEl && imgEl.alt) {
                    const altParts = imgEl.alt.trim().split(/\\s+/);
                    if (altParts.length > 1) {
                        variant = altParts[0].toLowerCase();
                        name = altParts.slice(1).join(' ').toLowerCase();
                    } else {
                        name = imgEl.alt.trim().toLowerCase();
                    }
                }

                if (!name && pEl) {
                    name = pEl.innerText.replace('Appeared!', '').trim().toLowerCase();
                }

                return {
                    coords: coords,
                    name: name,
                    variant: variant,
                    panelOpen: panelOpen
                };
            }""")

            if not result:
                if Config.SCREEN_CAPTURE_ON_FAIL:
                    await self.capture_display()
                return "0,0", "", "", False

            return (
                result['coords'],
                result['name'],
                result['variant'],
                bool(result.get('panelOpen', False))
            )
        except Exception as e:
            logger.debug(f"State Sync Warning: {e}")
            if Config.SCREEN_CAPTURE_ON_FAIL:
                await self.capture_display()
            return "0,0", "", "", False

    async def hardware_press(self, direction: str):
        """Mimics physical hardware interrupts using CDP (Bypasses 'isTrusted' checks)."""
        v_key = Config.KEY_MAP[direction]
        
        # Key Down
        await self.page.send(uc.cdp.input_.dispatch_key_event(
            type_='keyDown', windows_virtual_key_code=v_key))
        
        # Human hold duration (jittery)
        await asyncio.sleep(random.randint(65, 135) / 1000)
        
        # Key Up
        await self.page.send(uc.cdp.input_.dispatch_key_event(
            type_='keyUp', windows_virtual_key_code=v_key))

    def audio_notify(self, name: str):
        """Voice engine to keep you informed while offline."""
        os.system(f'say "{name}"') # macOS native voice

    async def main_loop(self):
        await self.initialize()

        while True:
            self.step_count += 1
            
            # 1. SCAN PHASE (Improved Image-Based Detection)
            coords, pkmn, variant, panel_open = await self.get_secure_state()

            if panel_open and pkmn:
                if self.is_new_encounter(coords, pkmn, variant):
                    self.last_encounter = {
                        "name": pkmn,
                        "variant": variant,
                        "coords": coords,
                        "timestamp": time.time()
                    }
                    logger.info(f"[Step {self.step_count}] POS: {coords} | FOUND: {pkmn} ({variant})")
                    self.audio_notify(pkmn)

                    is_leg = pkmn.lower() in self.data.legendaries
                    variant_lower = variant.lower()
                    is_rare_variant = variant_lower in ["shiny", "retro", "custom", "mirage", "chrome", "negative", "ghost"]
                    is_hunt_target = Config.HUNT_TARGET and pkmn.lower() == Config.HUNT_TARGET.lower()

                    if is_hunt_target:
                        status = f"HUNT_TARGET ({variant})"
                    elif is_leg:
                        status = "LEGENDARY"
                    elif is_rare_variant:
                        status = f"RARE ({variant})"
                    else:
                        status = "Common"

                    self.data.log_result(self.step_count, coords, pkmn, status)

                    if is_leg or is_rare_variant or is_hunt_target:
                        alert_reason = "HUNT TARGET" if is_hunt_target else ("LEGENDARY" if is_leg else f"RARE ({variant})")
                        logger.warning(f"!!! CRITICAL TARGET DETECTED: {pkmn} [{variant}] - {alert_reason} !!!")
                        os.system('say "Alert. Target spotted."')
                        input("\n>>> BOT PAUSED FOR CAPTURE. Press Enter in this window to resume...\n")
            else:
                self.clear_encounter_if_needed()

            if not panel_open:
                if self.patrol_remaining <= 0 or random.random() < Config.PROB_DIR_CHANGE:
                    self.patrol_dir = random.choice(["up", "down", "left", "right"])
                    self.patrol_remaining = random.randint(4, 10)

                await self.hardware_press(self.patrol_dir)
                self.patrol_remaining -= 1

            await BehaviorModule.human_delay()
            await BehaviorModule.perform_micro_break()
            await BehaviorModule.jiggle_mouse(self.page)

            if self.step_count % 30 == 0:
                await self.page.mouse_click(400, 400) # Re-focus map

# ==============================================================================
# 6. EXECUTION ENTRY POINT
# ==============================================================================
if __name__ == "__main__":
    phantom = PhantomEngine()
    try:
        asyncio.run(phantom.main_loop())
    except KeyboardInterrupt:
        logger.info("Shutdown: Ghost Engine safely terminated by user.")
    except Exception as e:
        logger.critical(f"FATAL ERROR: {e}")
        input("The engine crashed. Press Enter to close the browser...")