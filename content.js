/**
 * DELUGE GHOST-ENGINE v7
 * Mimics Hardware-level interrupts and Human Latency
 */

const LEGENDARIES = ["articuno", "zapdos", "moltres", "mewtwo", "mew", "raikou", "entei", "suicune", "lugia", "ho-oh", "celebi", "regirock", "regice", "registeel", "latias", "latios", "kyogre", "groudon", "rayquaza", "jirachi", "deoxys", "uxie", "mesprit", "azelf", "dialga", "palkia", "heatran", "regigigas", "giratina", "cresselia", "phione", "manaphy", "darkrai", "shaymin", "arceus", "victini", "cobalion", "terrakion", "virizion", "tornadus", "thundurus", "landorus", "reshiram", "zekrom", "kyurem", "keldeo", "meloetta", "genesect", "xerneas", "yveltal", "zygarde", "diancie", "hoopa", "volcanion", "null", "silvally", "tapu", "cosmog", "cosmoem", "solgaleo", "lunala", "necrozma", "magearna", "marshadow", "zeraora", "zacian", "zamazenta", "eternatus", "kubfu", "urshifu", "zarude", "regieleki", "regidrago", "glastrier", "spectrier", "calyrex", "enamorus", "wo-chien", "chien-pao", "ting-lu", "chi-yu", "koraidon", "miraidon", "wake", "leaves", "iron", "terapagos", "pecharunt"];
const RARITIES = ["shiny", "retro", "custom", "mirage", "chrome", "negative", "ghost"];

class GhostEngine {
    constructor() {
        this.active = true;
        this.lastCoords = "";
        this.init();
    }

    // Mimics human "Key Down" and "Key Up" timing variance
    async humanPress(key) {
        const keyCode = { 'ArrowUp': 38, 'ArrowDown': 40, 'ArrowLeft': 37, 'ArrowRight': 39 }[key];
        
        const down = new KeyboardEvent('keydown', {
            key: key,
            keyCode: keyCode,
            which: keyCode,
            code: key,
            bubbles: true,
            cancelable: true,
            view: window
        });

        // Injecting a slight "human" delay between keydown and keyup
        window.dispatchEvent(down);
        
        // Random "hold" time between 65ms and 145ms (Human average)
        const holdTime = Math.floor(Math.random() * 80) + 65;
        await new Promise(r => setTimeout(r, holdTime));

        const up = new KeyboardEvent('keyup', {
            key: key,
            keyCode: keyCode,
            which: keyCode,
            code: key,
            bubbles: true,
            cancelable: true,
            view: window
        });
        window.dispatchEvent(up);
    }

    async scan() {
        const pkmnElement = document.querySelector('#pkmnappeared');
        if (!pkmnElement) return;

        const name = pkmnElement.innerText.toLowerCase();
        if (name.includes("appeared")) {
            const cleanName = name.replace("appeared!", "").trim();
            
            // Checking both list and rare keywords
            const isLegendary = LEGENDARIES.some(l => cleanName.includes(l));
            const isRare = RARITIES.some(r => cleanName.includes(r));

            if (isLegendary || isRare) {
                this.active = false;
                this.alertUser(cleanName);
            }
        }
    }

    alertUser(name) {
        console.warn(`%c TARGET LOCKED: ${name} `, "font-size: 20px; background: red; color: white;");
        const msg = new SpeechSynthesisUtterance(`Target spotted. It is a ${name}`);
        window.speechSynthesis.speak(msg);
        alert(`BOT HALTED: ${name} detected. Capture it now!`);
    }

    async loop() {
        while (this.active) {
            // 1. Random Direction (Weighted toward staying in a general area)
            const dirs = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];
            const move = dirs[Math.floor(Math.random() * dirs.length)];

            await this.humanPress(move);
            await this.scan();

            // 2. Behavioral Latency (Random delay between 1.1s and 2.8s)
            // This prevents "perfect rhythm" detection
            const sleepTime = Math.floor(Math.random() * 1700) + 1100;
            await new Promise(r => setTimeout(r, sleepTime));

            // 3. Micro-break Logic (Every ~50 steps, take a longer pause)
            if (Math.random() < 0.02) {
                console.log("Taking human-like micro-break...");
                await new Promise(r => setTimeout(r, 5000 + Math.random() * 5000));
            }
        }
    }

    init() {
        console.log("%c Ghost Engine v7 Activated ", "color: cyan; font-weight: bold;");
        // Wait for map focus
        setTimeout(() => this.loop(), 3000);
    }
}

new GhostEngine();