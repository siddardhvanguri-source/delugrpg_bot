import csv
import time
import random
import threading
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
import json
import os
import platform
import subprocess

# ------------------------------
# Config Module
# ------------------------------
class Config:
    def __init__(self):
        self.target_url = "https://www.delugerpg.com/map/overworld10"
        self.legendary_csv_path = "legendary.csv"
        self.hunt_target = "zubat"
        self.detection_flags = {
            "detect_rare": True,
            "detect_shiny": True,
            "detect_mirage": False,
        }
        self.behavior_timing = {
            "human_delay_min": 0.5,
            "human_delay_max": 2.0,
            "micro_breaks": True,
            "micro_break_interval": (300, 600),  # seconds
        }
        self.key_mappings = {
            "move_up": "w",
            "move_down": "s",
            "move_left": "a",
            "move_right": "d",
            "pause": "p",
        }
        self.browser_profile_path = "profile"
        self.headless = False

# ------------------------------
# Data Module
# ------------------------------
class DataModule:
    def __init__(self, csv_path):
        self.csv_path = csv_path
        self.legendary_data = {}
        self.load_legendary()

    def load_legendary(self):
        if not os.path.exists(self.csv_path):
            print(f"Legendary CSV not found at {self.csv_path}")
            return
        with open(self.csv_path, newline='', encoding='utf-8') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                key = row['name'].lower()
                self.legendary_data[key] = row

    def log_encounter(self, encounter_info):
        file_exists = os.path.isfile("phantom_session_results.csv")
        with open("phantom_session_results.csv", 'a', newline='', encoding='utf-8') as csvfile:
            fieldnames = ['timestamp', 'name', 'variant', 'coords', 'map']
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()
            writer.writerow(encounter_info)

    def is_legendary(self, name):
        return name.lower() in self.legendary_data

# ------------------------------
# Behavior Module
# ------------------------------
class BehaviorModule:
    def __init__(self, config):
        self.config = config
        self.last_break_time = time.time()

    def human_delay(self):
        delay = random.uniform(self.config.behavior_timing['human_delay_min'], self.config.behavior_timing['human_delay_max'])
        time.sleep(delay)

    def micro_break(self):
        if self.config.behavior_timing['micro_breaks']:
            current_time = time.time()
            interval = random.uniform(*self.config.behavior_timing['micro_break_interval'])
            if current_time - self.last_break_time > interval:
                print("Taking micro break...")
                time.sleep(random.uniform(30, 120))
                self.last_break_time = current_time

# ------------------------------
# Phantom Engine (Main Monitoring Engine)
# ------------------------------
class PhantomEngine:
    def __init__(self, config, data_module, behavior_module):
        self.config = config
        self.data_module = data_module
        self.behavior_module = behavior_module
        self.last_detected = None
        self.encounter_active = False
        self.setup_browser()

    def setup_browser(self):
        options = Options()
        options.add_argument(f"user-data-dir={self.config.browser_profile_path}")
        if self.config.headless:
            options.add_argument("--headless")
        self.driver = webdriver.Chrome(options=options)

    def load_game(self):
        self.driver.get(self.config.target_url)
        time.sleep(5)  # Wait for page to load

    def get_pokemon_info(self):
        try:
            img_element = self.driver.find_element(By.ID, "pokemonimg")
            src = img_element.get_attribute("src")
            alt_text = img_element.get_attribute("alt")
            coords_element = self.driver.find_element(By.ID, "map-coords")
            coords = coords_element.text
            return src, alt_text, coords
        except Exception:
            return None, None, None

    def parse_pokemon(self, src, alt_text):
        if src:
            # pattern: https://i.dstatic.com/images/pokemon/front/[variant]/[name].png
            parts = src.split('/')
            if len(parts) >= 7:
                variant = parts[-2]
                name_with_extension = parts[-1]
                name = name_with_extension.split('.')[0]
                return name, variant
        if alt_text:
            return alt_text.lower(), "unknown"
        return None, None

    def detect_pokemon(self):
        src, alt_text, coords = self.get_pokemon_info()
        if not src and not alt_text:
            return None
        name, variant = self.parse_pokemon(src, alt_text)
        return {
            "name": name,
            "variant": variant,
            "coords": coords
        }

    def check_encounter(self, pokemon_info):
        if not pokemon_info:
            return False
        name = pokemon_info['name']
        variant = pokemon_info['variant']
        coords = pokemon_info['coords']
        encounter_id = f"{name}-{variant}-{coords}"

        if self.last_detected != encounter_id:
            self.last_detected = encounter_id
            # Log encounter
            log_data = {
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "name": name,
                "variant": variant,
                "coords": coords,
                "map": self.config.target_url
            }
            self.data_module.log_encounter(log_data)
            return True
        return False

    def alert_user(self, message):
        # macOS say alert
        if platform.system() == "Darwin":
            subprocess.call(['say', message])
        else:
            print(f"ALERT: {message}")

    def main_loop(self):
        self.load_game()
        try:
            while True:
                self.behavior_module.micro_break()
                pokemon_info = self.detect_pokemon()
                if pokemon_info:
                    is_target = (pokemon_info['name'].lower() == self.config.hunt_target.lower())
                    if is_target:
                        self.alert_user(f"Target Pokémon {pokemon_info['name']} appeared!")
                        # Optional: pause script or implement catch logic
                    if self.check_encounter(pokemon_info):
                        print(f"Detected Pokémon: {pokemon_info['name']} at {pokemon_info['coords']}")
                self.behavior_module.human_delay()
                time.sleep(1)  # Poll interval
        except KeyboardInterrupt:
            print("Stopping bot.")
        finally:
            self.driver.quit()

# ------------------------------
# Main execution
# ------------------------------
if __name__ == "__main__":
    config = Config()
    data_module = DataModule(config.legendary_csv_path)
    behavior_module = BehaviorModule(config)
    engine = PhantomEngine(config, data_module, behavior_module)
    engine.main_loop()