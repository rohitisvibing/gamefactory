"""Theme knowledge base used by the deterministic (no-LLM) strategies."""

from __future__ import annotations

THEMES: dict[str, dict] = {
    "underwater": {
        "keywords": ["underwater", "ocean", "sea", "reef", "coral", "aquatic", "marine", "fish", "mermaid", "deep"],
        "label": "underwater coral reef",
        "palette": {"background_top": "#0a5c8a", "background_bottom": "#03203a", "ui_panel": "#06344f",
                    "ui_text": "#e6fbff", "accent": "#ff8a5c",
                    "bubble_colors": ["#ff5d73", "#ffb547", "#ffe156", "#3ddc97", "#38b6ff", "#b07cff"],
                    "bubble_color_names": ["coral pink", "sunset orange", "sand yellow", "seaweed green",
                                           "lagoon blue", "anemone purple"]},
        "font": "Fredoka",
        "motifs": ["light rays", "kelp", "coral", "ambient bubbles"],
        "level_names": ["Shallow Shoals", "Kelp Forest", "Coral Garden", "Turtle Cove", "Sunken Ship",
                        "Jellyfish Drift", "Pearl Grotto", "Manta Pass", "Abyssal Trench", "Leviathan's Lair"],
    },
    "space": {
        "keywords": ["space", "galaxy", "star", "cosmic", "planet", "alien", "nebula", "astro", "rocket"],
        "label": "deep space nebula",
        "palette": {"background_top": "#1b1040", "background_bottom": "#05030f", "ui_panel": "#20154d",
                    "ui_text": "#f1ecff", "accent": "#9d4edd",
                    "bubble_colors": ["#ff4f81", "#ff9f1c", "#fff05a", "#2ef2b2", "#4cc9f0", "#c77dff"],
                    "bubble_color_names": ["pulsar pink", "solar orange", "comet yellow", "aurora green",
                                           "ion blue", "nebula violet"]},
        "font": "Orbitron",
        "motifs": ["stars", "nebula clouds"],
        "level_names": ["Launch Pad", "Moon Orbit", "Asteroid Belt", "Red Planet", "Ring World", "Comet Tail",
                        "Nebula Core", "Star Forge", "Black Hole Edge", "Galactic Throne"],
    },
    "forest": {
        "keywords": ["forest", "jungle", "woods", "garden", "meadow", "nature", "fairy", "elf", "leaf"],
        "label": "enchanted forest",
        "palette": {"background_top": "#2d6a4f", "background_bottom": "#081c15", "ui_panel": "#1b4332",
                    "ui_text": "#f1faee", "accent": "#ffd166",
                    "bubble_colors": ["#ef476f", "#f78c6b", "#ffd166", "#06d6a0", "#118ab2", "#9b5de5"],
                    "bubble_color_names": ["berry red", "mushroom orange", "firefly yellow", "moss green",
                                           "brook blue", "violet bloom"]},
        "font": "Baloo 2",
        "motifs": ["hills", "trees"],
        "level_names": ["Mossy Path", "Fern Hollow", "Mushroom Ring", "Owl Tree", "Fairy Pond", "Thorn Thicket",
                        "Ancient Oak", "Moonlit Glade", "Bramble Maze", "Heartwood"],
    },
    "candy": {
        "keywords": ["candy", "sweet", "sugar", "dessert", "cake", "chocolate", "lollipop", "bakery"],
        "label": "candy land",
        "palette": {"background_top": "#ffafcc", "background_bottom": "#7b2cbf", "ui_panel": "#5a189a",
                    "ui_text": "#fff0f6", "accent": "#ffd6a5",
                    "bubble_colors": ["#ff006e", "#fb5607", "#ffbe0b", "#8ac926", "#3a86ff", "#8338ec"],
                    "bubble_color_names": ["strawberry", "orange drop", "lemon", "lime", "blueberry", "grape"]},
        "font": "Fredoka",
        "motifs": ["bokeh"],
        "level_names": ["Gumdrop Lane", "Lollipop Hill", "Toffee Falls", "Cupcake Castle", "Jelly Bay",
                        "Cocoa Canyon", "Marshmallow Peak", "Licorice Loop", "Caramel Keep", "Sugar Summit"],
    },
    "neon": {
        "keywords": ["neon", "cyber", "synthwave", "retro", "arcade", "futuristic", "tron", "glow"],
        "label": "neon synthwave grid",
        "palette": {"background_top": "#240046", "background_bottom": "#03001c", "ui_panel": "#10002b",
                    "ui_text": "#e0aaff", "accent": "#00f5d4",
                    "bubble_colors": ["#ff0a54", "#ff8500", "#f9f871", "#00f5d4", "#00bbf9", "#c86bfa"],
                    "bubble_color_names": ["hot pink", "laser orange", "volt yellow", "cyan", "electric blue",
                                           "ultraviolet"]},
        "font": "Press Start 2P",
        "motifs": ["stars", "grid"],
        "level_names": ["Boot Sequence", "Pixel Plaza", "Laser Alley", "Arcade Row", "Turbo Tunnel",
                        "Glitch City", "Mainframe", "Overdrive", "Hyperloop", "Final Boss"],
    },
    "arctic": {
        "keywords": ["ice", "snow", "arctic", "frozen", "winter", "penguin", "polar", "christmas"],
        "label": "frozen arctic tundra",
        "palette": {"background_top": "#a9def9", "background_bottom": "#1d3557", "ui_panel": "#1d3557",
                    "ui_text": "#f1faee", "accent": "#e4c1f9",
                    "bubble_colors": ["#e63946", "#f4a261", "#e9c46a", "#2a9d8f", "#4895ef", "#9d4edd"],
                    "bubble_color_names": ["holly red", "amber", "aurora gold", "pine teal", "glacier blue",
                                           "twilight purple"]},
        "font": "Quicksand",
        "motifs": ["bokeh"],
        "level_names": ["First Frost", "Snowdrift", "Penguin Point", "Ice Caves", "Glacier Bay", "Aurora Field",
                        "Blizzard Pass", "Frozen Lake", "Crystal Spire", "Polar Crown"],
    },
}

DEFAULT_THEME = {
    "keywords": [],
    "label": "colorful fantasy",
    "palette": {"background_top": "#3a0ca3", "background_bottom": "#10002b", "ui_panel": "#240046",
                "ui_text": "#f8f9fa", "accent": "#f72585",
                "bubble_colors": ["#f72585", "#ff9e00", "#ffd60a", "#38b000", "#4361ee", "#b5179e"],
                "bubble_color_names": ["magenta", "amber", "gold", "emerald", "sapphire", "plum"]},
    "font": "Fredoka",
    "motifs": ["bokeh"],
    "level_names": ["Warm Up", "First Steps", "Rising Tide", "Color Storm", "Tricky Turns", "Pressure Point",
                    "High Stakes", "Gauntlet", "Last Stand", "Grand Finale"],
}


def detect_theme(text: str) -> tuple[str, dict]:
    t = text.lower()
    best, best_score = "default", 0
    for key, th in THEMES.items():
        score = sum(1 for k in th["keywords"] if k in t)
        if score > best_score:
            best, best_score = key, score
    return best, THEMES.get(best, DEFAULT_THEME)
