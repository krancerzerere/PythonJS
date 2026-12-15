// LAST LIGHT: a deterministic lunar outpost survival strategy game.
//
// Run with: pythonjs run examples/last_light.js
// Change COMMANDS below to try a different 12-day survival plan.

const DAYS = 12;
const COMMANDS = [
    "repair", "scout", "build_solar", "gather",
    "research", "farm", "gather", "build_purifier",
    "repair", "research", "farm", "gather",
    "research", "repair", "gather", "rest",
    "build_solar", "research", "farm", "gather",
    "repair", "research", "gather", "rest"
];

const CRISES = [
    { title: "Dust front", text: "Fine regolith eats into the solar array.", power: -2, hull: -4 },
    { title: "Comms static", text: "A burst of radiation knocks out the relay.", power: 0, hull: 0 },
    { title: "Cold night", text: "The habitat heaters draw more power than planned.", power: -3, hull: 0 },
    { title: "Micrometeorites", text: "A tiny impact punctures the outer shield.", power: 0, hull: -8 },
    { title: "Clear skies", text: "The ridge catches a full day of sunlight.", power: 3, hull: 0 },
    { title: "Water leak", text: "A cracked coupling sends precious water into the dust.", power: 0, hull: 0 },
    { title: "Radio window", text: "Mission Control answers with a faint, hopeful signal.", power: 0, hull: 0 },
    { title: "Solar flare", text: "The crew shutters the instruments against charged particles.", power: -2, hull: 0 },
    { title: "Quiet shift", text: "For once, nothing breaks. The crew sleeps deeply.", power: 1, hull: 2 },
    { title: "Rockslide", text: "A slope collapses near the old antenna mast.", power: 0, hull: -5 },
    { title: "Ice prospect", text: "The scout finds a fresh vein of subsurface ice.", power: 0, hull: 0 },
    { title: "Dawn on Shackleton", text: "The horizon glows. The rescue craft is almost here.", power: 2, hull: 0 }
];

const CREW = [
    { name: "Mara", job: "engineer", health: 100, morale: 76 },
    { name: "Ivo", job: "botanist", health: 100, morale: 68 },
    { name: "Sana", job: "pilot", health: 100, morale: 72 },
    { name: "Omar", job: "medic", health: 100, morale: 81 }
];

const OUTPOST = {
    day: 0,
    hull: 72,
    signal: 0,
    rescue: 0,
    food: 34,
    water: 30,
    scrap: 18,
    power: 16,
    solar: 1,
    farms: 0,
    purifiers: 0,
    research: 0,
    morale: 74,
    crew: CREW,
    log: [],
    commandIndex: 0,
    alive: true,
    rescued: false
};

function clamp(value, low, high) {
    return Math.max(low, Math.min(high, value));
}

function note(message) {
    OUTPOST.log.push(message);
}

function crewByJob(job) {
    let count = 0;
    for (const person of OUTPOST.crew) {
        if (person.job === job && person.health > 0) count++;
    }
    return count;
}

function spend(resource, amount) {
    if (OUTPOST[resource] < amount) return false;
    OUTPOST[resource] -= amount;
    return true;
}

function assign(command) {
    if (command === "repair") {
        if (spend("scrap", 2)) {
            const fixed = Math.min(16, 100 - OUTPOST.hull);
            OUTPOST.hull += fixed;
            note(`Repair team patches ${fixed} hull points.`);
        } else {
            note("Repair order cancelled: not enough scrap.");
        }
        return;
    }
    if (command === "scout") {
        if (spend("power", 2)) {
            OUTPOST.scrap += 5;
            OUTPOST.water += 2;
            OUTPOST.signal += 1;
            note("The rover returns with 5 scrap, 2 water, and a signal fragment.");
        } else {
            note("Rover stays docked: the batteries are too low.");
        }
        return;
    }
    if (command === "gather") {
        OUTPOST.scrap += 4 + crewByJob("engineer");
        OUTPOST.food += 2;
        note("A surface team gathers salvage and emergency ration packs.");
        return;
    }
    if (command === "build_solar") {
        if (spend("scrap", 7)) {
            OUTPOST.solar++;
            note("A new solar mast is bolted into the ridge.");
        } else {
            note("Solar mast construction cancelled: not enough scrap.");
        }
        return;
    }
    if (command === "build_purifier") {
        if (OUTPOST.scrap >= 8 && OUTPOST.power >= 2) {
            spend("scrap", 8);
            spend("power", 2);
            OUTPOST.purifiers++;
            note("A reclaim unit comes online in the lower habitat.");
        } else {
            note("Reclaim unit construction cancelled: missing scrap or power.");
        }
        return;
    }
    if (command === "farm") {
        if (OUTPOST.power >= 2 && OUTPOST.water >= 2) {
            spend("power", 2);
            spend("water", 2);
            OUTPOST.farms++;
            note("Hydroponics trays are seeded under the grow lights.");
        } else {
            note("Farm expansion cancelled: missing power or water.");
        }
        return;
    }
    if (command === "research") {
        if (spend("power", 1)) {
            const insight = 1 + crewByJob("pilot");
            OUTPOST.research += insight;
            OUTPOST.signal += 1;
            note(`The crew makes ${insight} research progress and strengthens the rescue beacon.`);
        } else {
            note("Research shift cancelled: the lab has no power.");
        }
        return;
    }
    if (command === "rest") {
        for (const person of OUTPOST.crew) {
            if (person.health > 0) person.morale = clamp(person.morale + 5, 0, 100);
        }
        note("The crew takes a protected rest shift.");
        return;
    }
    note(`Unknown command ignored: ${command}`);
}

function reportCrisis(crisis) {
    OUTPOST.power = Math.max(0, OUTPOST.power + crisis.power);
    OUTPOST.hull = clamp(OUTPOST.hull + crisis.hull, 0, 100);
    note(`${crisis.title}: ${crisis.text}`);

    if (crisis.title === "Comms static") {
        OUTPOST.signal = Math.max(0, OUTPOST.signal - 2);
    } else if (crisis.title === "Water leak") {
        OUTPOST.water = Math.max(0, OUTPOST.water - 6);
    } else if (crisis.title === "Radio window") {
        OUTPOST.signal += 2;
        OUTPOST.rescue += 1;
    } else if (crisis.title === "Ice prospect") {
        OUTPOST.water += 8;
        OUTPOST.research += 1;
    }
}

function produce() {
    OUTPOST.power += OUTPOST.solar * 3;
    OUTPOST.food += OUTPOST.farms * (2 + crewByJob("botanist"));
    OUTPOST.water += OUTPOST.purifiers * 3;

    const activeCrew = OUTPOST.crew.filter(person => person.health > 0).length;
    const foodNeed = activeCrew;
    const waterNeed = activeCrew;
    OUTPOST.food -= foodNeed;
    OUTPOST.water -= waterNeed;
    OUTPOST.power = Math.max(0, OUTPOST.power - 3);

    if (OUTPOST.food < 0 || OUTPOST.water < 0) {
        for (const person of OUTPOST.crew) {
            if (person.health > 0) person.health = Math.max(0, person.health - 12);
        }
        OUTPOST.morale = Math.max(0, OUTPOST.morale - 12);
        note("Rations run short. Every crew member loses health and morale.");
    } else {
        OUTPOST.morale = clamp(OUTPOST.morale + 1, 0, 100);
    }
    if (OUTPOST.hull <= 0 || OUTPOST.crew.every(person => person.health <= 0)) {
        OUTPOST.alive = false;
    }
}

function beginDay(day) {
    OUTPOST.day = day;
    note(`\nDAY ${day} — Shackleton Ridge`);
    const crisis = CRISES[day - 1];
    if (crisis) reportCrisis(crisis);

    const first = COMMANDS[OUTPOST.commandIndex] || "gather";
    OUTPOST.commandIndex++;
    const second = COMMANDS[OUTPOST.commandIndex] || "gather";
    OUTPOST.commandIndex++;
    note(`Orders: ${first} / ${second}`);
    assign(first);
    assign(second);
    produce();

    if (OUTPOST.research >= 8) OUTPOST.rescue += 1;
    if (OUTPOST.day >= DAYS && OUTPOST.signal >= 6 && OUTPOST.rescue >= 4 && OUTPOST.hull >= 35) {
        OUTPOST.rescued = true;
    }
    if (OUTPOST.day % 3 === 0 || OUTPOST.rescued || !OUTPOST.alive) {
        note(
            `Status | hull ${OUTPOST.hull}% | food ${OUTPOST.food} | water ${OUTPOST.water}` +
            ` | power ${OUTPOST.power} | signal ${OUTPOST.signal} | rescue ${OUTPOST.rescue}/4`
        );
    }
}

function showCrew() {
    for (const person of OUTPOST.crew) {
        console.log(`  ${person.name} — ${person.job}, health ${person.health}, morale ${person.morale}`);
    }
}

function showDebrief() {
    console.log("\nMission timeline:");
    for (const entry of OUTPOST.log) {
        console.log(entry);
    }
    console.log("\n╔══════════════════════════════════════════╗");
    console.log("║          LAST LIGHT — MISSION LOG        ║");
    console.log("╚══════════════════════════════════════════╝");
    console.log(`Days survived: ${OUTPOST.day}/${DAYS}`);
    console.log(`Hull integrity: ${OUTPOST.hull}%`);
    console.log(`Beacon signal: ${OUTPOST.signal}`);
    console.log(`Research: ${OUTPOST.research}`);
    console.log(`Crew morale: ${OUTPOST.morale}`);
    console.log(`Outcome: ${OUTPOST.rescued ? "RESCUE CONFIRMED" : (OUTPOST.alive ? "SIGNAL LOST — CREW HOLDS ON" : "OUTPOST LOST")}`);
    console.log("Crew manifest:");
    showCrew();
    console.log("\nFinal orders executed:", OUTPOST.commandIndex);
}

function launch() {
    console.log("╔══════════════════════════════════════════╗");
    console.log("║         LAST LIGHT: SHACKLETON           ║");
    console.log("║    Lunar outpost survival simulation     ║");
    console.log("╚══════════════════════════════════════════╝");
    console.log("Mission: survive 12 days and bring the rescue beacon online.");
    console.log("Each day allows two orders. Edit COMMANDS to change your strategy.\n");

    for (let day = 1; day <= DAYS && OUTPOST.alive && !OUTPOST.rescued; day++) {
        beginDay(day);
    }

    if (!OUTPOST.alive) note("\nMission control: life signs have ceased.");
    if (OUTPOST.rescued) note("\nMission control: beacon locked. Rescue vehicle inbound!");
    showDebrief();
}

launch();
