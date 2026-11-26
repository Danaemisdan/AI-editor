"""
Sound Effects (SFX) & Foley Catalog for Short-Form Viral Editing
Curated library of CC0 / royalty-free sound effects across:
- Transitions & Movement (Fast Whoosh, Whip Pan Swish, Cinema Riser)
- Hits & Impacts (Sub Boom Impact, Bass Drop Thud)
- Street Art & Graffiti Foley (Spray Can Shake, Spray Can Hiss, Stencil Slap)
- Viral Word Pops & UI (Bubble Word Pop, Clean UI Click, Cash Register Ding, Glass Ding)
- Urban & Street Culture (Vinyl Scratch Stop, Tape Rewind, Phonk 808 Cowbell)
- Camera & Reveal (Camera Shutter Snap)
"""

import os
from typing import List, Dict, Any, Optional

SFX_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "whoosh_fast",
        "name": "Fast Transition Whoosh",
        "category": "Transitions",
        "category_key": "transitions",
        "duration": "0.35s",
        "duration_sec": 0.35,
        "description": "Aerodynamic high-speed sweep for punchy cuts, scene transitions, and b-roll shifts.",
        "filename": "whoosh_fast.mp3"
    },
    {
        "id": "whip_pan_swish",
        "name": "Whip Pan Swish",
        "category": "Transitions",
        "category_key": "transitions",
        "duration": "0.20s",
        "duration_sec": 0.20,
        "description": "Snappy air displacement whoosh for whip-pans, push transitions, and fast zooms.",
        "filename": "whip_pan_swish.mp3"
    },
    {
        "id": "cinema_riser",
        "name": "Cinema Tension Riser",
        "category": "Transitions",
        "category_key": "transitions",
        "duration": "2.00s",
        "duration_sec": 2.00,
        "description": "Low-to-high tension swell building anticipation right before the mural reveal climax.",
        "filename": "cinema_riser.mp3"
    },
    {
        "id": "sub_boom_impact",
        "name": "Sub Boom Impact",
        "category": "Impacts & Booms",
        "category_key": "impacts",
        "duration": "1.20s",
        "duration_sec": 1.20,
        "description": "Deep 50Hz sub-bass impact for climactic reveals, big hook drops, and beat drops.",
        "filename": "sub_boom_impact.mp3"
    },
    {
        "id": "bass_drop_thud",
        "name": "Bass Drop Thud",
        "category": "Impacts & Booms",
        "category_key": "impacts",
        "duration": "0.75s",
        "duration_sec": 0.75,
        "description": "Heavy 808 pitch-drop thump for dramatic pauses and emphasis moments.",
        "filename": "bass_drop_thud.mp3"
    },
    {
        "id": "spray_can_shake",
        "name": "Spray Can Shake & Agitate",
        "category": "Street Art Foley",
        "category_key": "foley",
        "duration": "0.65s",
        "duration_sec": 0.65,
        "description": "Authentic Montana/Ironlak pea rattle marble impulses shaking a spray paint can.",
        "filename": "spray_can_shake.mp3"
    },
    {
        "id": "spray_can_hiss",
        "name": "Spray Can Nozzle Hiss",
        "category": "Street Art Foley",
        "category_key": "foley",
        "duration": "0.50s",
        "duration_sec": 0.50,
        "description": "Pressurized aerosol nozzle spray burst onto wall/canvas for live painting action.",
        "filename": "spray_can_hiss.mp3"
    },
    {
        "id": "stencil_slap",
        "name": "Cardboard Stencil Slap",
        "category": "Street Art Foley",
        "category_key": "foley",
        "duration": "0.16s",
        "duration_sec": 0.16,
        "description": "Crisp paper and cardboard slap impact against the surface.",
        "filename": "stencil_slap.mp3"
    },
    {
        "id": "bubble_word_pop",
        "name": "Viral Bubble Word Pop",
        "category": "Word Pops & UI",
        "category_key": "pops",
        "duration": "0.08s",
        "duration_sec": 0.08,
        "description": "Bubbly resonant pitch chirp for Hormozi viral text word appearances.",
        "filename": "bubble_word_pop.mp3"
    },
    {
        "id": "clean_ui_click",
        "name": "Modern UI Click",
        "category": "Word Pops & UI",
        "category_key": "pops",
        "duration": "0.04s",
        "duration_sec": 0.04,
        "description": "Clean mechanical click for micro-animations, counters, and stickers.",
        "filename": "clean_ui_click.mp3"
    },
    {
        "id": "cash_register_ding",
        "name": "Cash Register Ka-Ching",
        "category": "Word Pops & UI",
        "category_key": "pops",
        "duration": "1.10s",
        "duration_sec": 1.10,
        "description": "Bright harmonic metallic value bell for pricing, numbers, and stats.",
        "filename": "cash_register_ding.mp3"
    },
    {
        "id": "notification_ding",
        "name": "Modern Glass Ding",
        "category": "Word Pops & UI",
        "category_key": "pops",
        "duration": "0.85s",
        "duration_sec": 0.85,
        "description": "Pristine iOS/Apple-style dual-tone glass notification chime.",
        "filename": "notification_ding.mp3"
    },
    {
        "id": "vinyl_scratch_stop",
        "name": "Vinyl Scratch Backcue",
        "category": "Urban & Vinyl",
        "category_key": "urban",
        "duration": "0.42s",
        "duration_sec": 0.42,
        "description": "90s boom-bap turntable needle stop and scratch for sudden beat cuts.",
        "filename": "vinyl_scratch_stop.mp3"
    },
    {
        "id": "tape_rewind",
        "name": "Cassette Tape Rewind",
        "category": "Urban & Vinyl",
        "category_key": "urban",
        "duration": "0.50s",
        "duration_sec": 0.50,
        "description": "High-speed cassette tape whir and spool for retro rewind transitions.",
        "filename": "tape_rewind.mp3"
    },
    {
        "id": "cowbell_accent",
        "name": "Phonk 808 Cowbell",
        "category": "Urban & Vinyl",
        "category_key": "urban",
        "duration": "0.30s",
        "duration_sec": 0.30,
        "description": "Classic Memphis phonk analog cowbell hit for beat accents.",
        "filename": "cowbell_accent.mp3"
    },
    {
        "id": "camera_shutter_snap",
        "name": "Camera Shutter & Flash",
        "category": "Camera & Reveal",
        "category_key": "camera",
        "duration": "0.18s",
        "duration_sec": 0.18,
        "description": "DSLR mechanical shutter curtain snap for detail shots and freeze-frames.",
        "filename": "camera_shutter_snap.mp3"
    }
]

def get_sfx_catalog(sounds_dir: str) -> List[Dict[str, Any]]:
    result = []
    for item in SFX_CATALOG:
        entry = dict(item)
        target = os.path.join(sounds_dir, entry["filename"])
        entry["is_available"] = os.path.exists(target)
        entry["url"] = f"/sounds/{entry['filename']}"
        entry["path"] = target
        result.append(entry)
    return result

def find_sfx_item(sfx_id: str) -> Optional[Dict[str, Any]]:
    for item in SFX_CATALOG:
        if item["id"] == sfx_id or item["filename"] == sfx_id:
            return item
    return None
