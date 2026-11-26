"""
Online Royalty-Free & Unlicensed Music Catalog
Curated collection of Creative Commons (CC0 and CC-BY 4.0) tracks across:
- Street Boom-Bap & 90s Urban Hip-Hop
- Viral Phonk / Drift & Bass Trap
- Lo-Fi Chill & Vinyl Beats
- Cinematic Reveal & Dramatic Art
- Viral TikTok / Meme & Fast Paced
- Cyberpunk & Synthwave
"""

import os
import re
import urllib.request
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

ONLINE_MUSIC_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "funkorama",
        "name": "Funkorama",
        "artist": "Kevin MacLeod",
        "genre": "STREET BOOM-BAP",
        "genre_key": "boombap",
        "genre_class": "music-tag-boombap",
        "duration_sec": 201,
        "duration": "03:21",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Heavy 90s street bassline and vinyl funk groove for graffiti and art timelapses.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Funkorama.mp3",
        "filename": "funkorama.mp3"
    },
    {
        "id": "groove_grove",
        "name": "Groove Grove",
        "artist": "Kevin MacLeod",
        "genre": "STREET BOOM-BAP",
        "genre_key": "boombap",
        "genre_class": "music-tag-boombap",
        "duration_sec": 205,
        "duration": "03:25",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Chill upbeat urban boom-bap, smooth electric piano and rhodes.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Groove%20Grove.mp3",
        "filename": "groove_grove.mp3"
    },
    {
        "id": "district_four",
        "name": "District Four",
        "artist": "Kevin MacLeod",
        "genre": "STREET BOOM-BAP",
        "genre_key": "boombap",
        "genre_class": "music-tag-boombap",
        "duration_sec": 198,
        "duration": "03:18",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Gritty urban hip-hop beat with vinyl scratch and sub-bass.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/District%20Four.mp3",
        "filename": "district_four.mp3"
    },
    {
        "id": "who_likes_to_party",
        "name": "Who Likes to Party",
        "artist": "Kevin MacLeod",
        "genre": "STREET GROOVE",
        "genre_key": "boombap",
        "genre_class": "music-tag-boombap",
        "duration_sec": 257,
        "duration": "04:17",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Energetic funk dance rhythm with bouncy bass for quick cuts.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Who%20Likes%20to%20Party.mp3",
        "filename": "who_likes_to_party.mp3"
    },
    {
        "id": "volatile_reaction",
        "name": "Volatile Reaction",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL PHONK",
        "genre_key": "phonk",
        "genre_class": "music-tag-phonk",
        "duration_sec": 132,
        "duration": "02:12",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Aggressive heavy electronic bass drops and industrial distortion.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Volatile%20Reaction.mp3",
        "filename": "volatile_reaction.mp3"
    },
    {
        "id": "severe_tire_damage",
        "name": "Severe Tire Damage",
        "artist": "Kevin MacLeod",
        "genre": "DRIFT PHONK",
        "genre_key": "phonk",
        "genre_class": "music-tag-phonk",
        "duration_sec": 329,
        "duration": "05:29",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Fast-paced electronic drift music with distorted synths.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Severe%20Tire%20Damage.mp3",
        "filename": "severe_tire_damage.mp3"
    },
    {
        "id": "hitman",
        "name": "Hitman",
        "artist": "Kevin MacLeod",
        "genre": "DARK TRAP",
        "genre_key": "phonk",
        "genre_class": "music-tag-phonk",
        "duration_sec": 200,
        "duration": "03:20",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Dark stealth sub-bass, industrial percussion, tense cinematic drops.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Hitman.mp3",
        "filename": "hitman.mp3"
    },
    {
        "id": "cut_and_run",
        "name": "Cut and Run",
        "artist": "Kevin MacLeod",
        "genre": "FAST BREAKBEAT",
        "genre_key": "phonk",
        "genre_class": "music-tag-phonk",
        "duration_sec": 214,
        "duration": "03:34",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Relentless drum and bass rhythm, high tempo street pace.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Cut%20and%20Run.mp3",
        "filename": "cut_and_run.mp3"
    },
    {
        "id": "aggressive_phonk_2025",
        "name": "Aggressive Phonk 2025",
        "artist": "AI Phonk Lab",
        "genre": "MEMPHIS DRIFT",
        "genre_key": "phonk",
        "genre_class": "music-tag-phonk",
        "duration_sec": 50,
        "duration": "00:50",
        "license": "CC0 Public Domain (Unlicensed)",
        "description": "Memphis cowbell, distorted 808 sub-bass and phonk drift beat.",
        "download_url": "/music/aggressive_phonk_2025.mp3",
        "filename": "aggressive_phonk_2025.mp3"
    },
    {
        "id": "chill_wave",
        "name": "Chill Wave",
        "artist": "Kevin MacLeod",
        "genre": "LO-FI CHILL",
        "genre_key": "lofi",
        "genre_class": "music-tag-lofi",
        "duration_sec": 192,
        "duration": "03:12",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Relaxed synthesizer pads, vinyl crackle, atmospheric art creation.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Chill%20Wave.mp3",
        "filename": "chill_wave.mp3"
    },
    {
        "id": "local_forecast",
        "name": "Local Forecast - Elevator",
        "artist": "Kevin MacLeod",
        "genre": "LO-FI JAZZ",
        "genre_key": "lofi",
        "genre_class": "music-tag-lofi",
        "duration_sec": 189,
        "duration": "03:09",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Ultra-chill smooth jazz vibes, laid back aesthetic.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Local%20Forecast%20-%20Elevator.mp3",
        "filename": "local_forecast.mp3"
    },
    {
        "id": "airport_lounge",
        "name": "Airport Lounge",
        "artist": "Kevin MacLeod",
        "genre": "CHILL LOUNGE",
        "genre_key": "lofi",
        "genre_class": "music-tag-lofi",
        "duration_sec": 307,
        "duration": "05:07",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Smooth late-night jazz piano and upright bass.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Airport%20Lounge.mp3",
        "filename": "airport_lounge.mp3"
    },
    {
        "id": "modern_jazz_samba",
        "name": "Modern Jazz Samba",
        "artist": "Kevin MacLeod",
        "genre": "BOSSA LO-FI",
        "genre_key": "lofi",
        "genre_class": "music-tag-lofi",
        "duration_sec": 151,
        "duration": "02:31",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Bossa nova urban coffeehouse vibe, clean guitar and percussion.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Modern%20Jazz%20Samba.mp3",
        "filename": "modern_jazz_samba.mp3"
    },
    {
        "id": "lofi_chill_vibe",
        "name": "Lofi Chill Vibe",
        "artist": "Studio LoFi",
        "genre": "VINYL CHILL",
        "genre_key": "lofi",
        "genre_class": "music-tag-lofi",
        "duration_sec": 60,
        "duration": "01:00",
        "license": "CC0 Public Domain (Unlicensed)",
        "description": "Warm vinyl dust, soft piano chords, relaxed painting background.",
        "download_url": "/music/lofi_chill_vibe.mp3",
        "filename": "lofi_chill_vibe.mp3"
    },
    {
        "id": "call_to_adventure",
        "name": "Call to Adventure",
        "artist": "Kevin MacLeod",
        "genre": "CINEMATIC REVEAL",
        "genre_key": "cinematic",
        "genre_class": "music-tag-cinema",
        "duration_sec": 247,
        "duration": "04:07",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Heroic brass fanfare, epic climax for the final art reveal.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Call%20to%20Adventure.mp3",
        "filename": "call_to_adventure.mp3"
    },
    {
        "id": "investigations",
        "name": "Investigations",
        "artist": "Kevin MacLeod",
        "genre": "CINEMATIC MYSTERY",
        "genre_key": "cinematic",
        "genre_class": "music-tag-cinema",
        "duration_sec": 93,
        "duration": "01:33",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Pizzicato strings, building intrigue as the artwork develops.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Investigations.mp3",
        "filename": "investigations.mp3"
    },
    {
        "id": "echoes_of_time",
        "name": "Echoes of Time",
        "artist": "Kevin MacLeod",
        "genre": "CINEMATIC AMBIENT",
        "genre_key": "cinematic",
        "genre_class": "music-tag-cinema",
        "duration_sec": 285,
        "duration": "04:45",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Deep atmospheric wonder and emotional resonance.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Echoes%20of%20Time.mp3",
        "filename": "echoes_of_time.mp3"
    },
    {
        "id": "wallpaper",
        "name": "Wallpaper",
        "artist": "Kevin MacLeod",
        "genre": "CINEMATIC MODERN",
        "genre_key": "cinematic",
        "genre_class": "music-tag-cinema",
        "duration_sec": 220,
        "duration": "03:40",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Contemporary minimal orchestral background, great for storytelling.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Wallpaper.mp3",
        "filename": "wallpaper.mp3"
    },
    {
        "id": "danse_macabre",
        "name": "Danse Macabre",
        "artist": "Kevin MacLeod",
        "genre": "DRAMATIC STRINGS",
        "genre_key": "cinematic",
        "genre_class": "music-tag-cinema",
        "duration_sec": 408,
        "duration": "06:48",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Intense classical orchestral tension and drama.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Danse%20Macabre.mp3",
        "filename": "danse_macabre.mp3"
    },
    {
        "id": "cinematic_ambient",
        "name": "Cinematic Ambient",
        "artist": "Audio Drone",
        "genre": "AMBIENT REVEAL",
        "genre_key": "cinematic",
        "genre_class": "music-tag-cinema",
        "duration_sec": 60,
        "duration": "01:00",
        "license": "CC0 Public Domain (Unlicensed)",
        "description": "Ethereal atmospheric soundscapes with slow crescendo.",
        "download_url": "/music/cinematic_ambient.mp3",
        "filename": "cinematic_ambient.mp3"
    },
    {
        "id": "monkeys_spinning",
        "name": "Monkeys Spinning Monkeys",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL TIKTOK",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 125,
        "duration": "02:05",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "The viral short-form anthem, fast playful comedy and pacing.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Monkeys%20Spinning%20Monkeys.mp3",
        "filename": "monkeys_spinning.mp3"
    },
    {
        "id": "sneaky_snitch",
        "name": "Sneaky Snitch",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL TIKTOK",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 136,
        "duration": "02:16",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Mischievous pizzicato and clarinet, viral anticipation.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Sneaky%20Snitch.mp3",
        "filename": "sneaky_snitch.mp3"
    },
    {
        "id": "scheming_weasel",
        "name": "Scheming Weasel",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL TIKTOK",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 91,
        "duration": "01:31",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Fast paced comic energy, rapid edits and cuts.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Scheming%20Weasel%20faster.mp3",
        "filename": "scheming_weasel.mp3"
    },
    {
        "id": "carefree",
        "name": "Carefree",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL ACOUSTIC",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 164,
        "duration": "02:44",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Sunny upbeat ukulele, cheerful street vlog energy.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Carefree.mp3",
        "filename": "carefree.mp3"
    },
    {
        "id": "fluffing_a_duck",
        "name": "Fluffing a Duck",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL COMEDY",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 67,
        "duration": "01:07",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Classic quirky internet short-form tune.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Fluffing%20a%20Duck.mp3",
        "filename": "fluffing_a_duck.mp3"
    },
    {
        "id": "run_amok",
        "name": "Run Amok",
        "artist": "Kevin MacLeod",
        "genre": "VIRAL CHASE",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 85,
        "duration": "01:25",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Whimsical high-speed slapstick chase theme.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Run%20Amok.mp3",
        "filename": "run_amok.mp3"
    },
    {
        "id": "viral_hype_beat",
        "name": "Viral Hype Beat",
        "artist": "Slum Beatmaker",
        "genre": "HYPE TRAP",
        "genre_key": "tiktok",
        "genre_class": "music-tag-viral",
        "duration_sec": 60,
        "duration": "01:00",
        "license": "CC0 Public Domain (Unlicensed)",
        "description": "Fast high-hats and punchy 808 kicks for hype edits.",
        "download_url": "/music/viral_hype_beat.mp3",
        "filename": "viral_hype_beat.mp3"
    },
    {
        "id": "electro_cabello",
        "name": "Electro Cabello",
        "artist": "Kevin MacLeod",
        "genre": "CYBER SYNTH",
        "genre_key": "cyber",
        "genre_class": "music-tag-cyber",
        "duration_sec": 190,
        "duration": "03:10",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "80s neon synthwave, retro-futuristic bass and pads.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Electro%20Cabello.mp3",
        "filename": "electro_cabello.mp3"
    },
    {
        "id": "the_builder",
        "name": "The Builder",
        "artist": "Kevin MacLeod",
        "genre": "TECH MINIMAL",
        "genre_key": "cyber",
        "genre_class": "music-tag-cyber",
        "duration_sec": 117,
        "duration": "01:57",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Energetic electronic rhythm, construction and progress feel.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/The%20Builder.mp3",
        "filename": "the_builder.mp3"
    },
    {
        "id": "pixel_peeker_polka",
        "name": "Pixel Peeker Polka",
        "artist": "Kevin MacLeod",
        "genre": "8-BIT ARCADE",
        "genre_key": "cyber",
        "genre_class": "music-tag-cyber",
        "duration_sec": 202,
        "duration": "03:22",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Fast arcade retro videogame energy.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Pixel%20Peeker%20Polka%20-%20faster.mp3",
        "filename": "pixel_peeker_polka.mp3"
    },
    {
        "id": "disco_medusae",
        "name": "Disco Medusae",
        "artist": "Kevin MacLeod",
        "genre": "RETRO DISCO",
        "genre_key": "cyber",
        "genre_class": "music-tag-cyber",
        "duration_sec": 177,
        "duration": "02:57",
        "license": "CC-BY 4.0 / Royalty-Free (No Copyright)",
        "description": "Funky 70s and 80s synth disco with slap bass.",
        "download_url": "https://incompetech.com/music/royalty-free/mp3-royaltyfree/Disco%20Medusae.mp3",
        "filename": "disco_medusae.mp3"
    }
]

def get_annotated_catalog(music_dir: str) -> List[Dict[str, Any]]:
    """
    Returns copy of ONLINE_MUSIC_CATALOG with is_local flag dynamically checked.
    """
    result = []
    for item in ONLINE_MUSIC_CATALOG:
        entry = dict(item)
        target_path = os.path.join(music_dir, entry["filename"])
        entry["is_local"] = os.path.exists(target_path)
        if entry["is_local"]:
            entry["local_url"] = f"/music/{entry['filename']}"
        result.append(entry)
    return result

def find_catalog_track(track_id: str) -> Optional[Dict[str, Any]]:
    for item in ONLINE_MUSIC_CATALOG:
        if item["id"] == track_id or item["filename"] == track_id:
            return item
    return None

def download_catalog_track(track_id: str, music_dir: str) -> Dict[str, Any]:
    track = find_catalog_track(track_id)
    if not track:
        raise ValueError(f"Catalog track '{track_id}' not found.")

    os.makedirs(music_dir, exist_ok=True)
    target_path = os.path.join(music_dir, track["filename"])

    if os.path.exists(target_path) and os.path.getsize(target_path) > 1024:
        return {
            "id": track["filename"],
            "name": track["name"],
            "url": f"/music/{track['filename']}",
            "filename": track["filename"],
            "path": target_path,
            "genre": track["genre"],
            "genre_class": track["genre_class"],
            "duration": track["duration_sec"],
            "status": "cached"
        }

    # If it's already an internal relative URL (like /music/xyz.mp3)
    if track["download_url"].startswith("/"):
        return {
            "id": track["filename"],
            "name": track["name"],
            "url": f"/music/{track['filename']}",
            "filename": track["filename"],
            "path": target_path,
            "genre": track["genre"],
            "genre_class": track["genre_class"],
            "duration": track["duration_sec"],
            "status": "ready"
        }

    logger.info(f"Downloading online music track '{track['name']}' from {track['download_url']}...")
    req = urllib.request.Request(track["download_url"], headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        with open(target_path, "wb") as f:
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)

    logger.info(f"Downloaded {track['filename']} ({os.path.getsize(target_path)} bytes) to {target_path}")

    return {
        "id": track["filename"],
        "name": track["name"],
        "url": f"/music/{track['filename']}",
        "filename": track["filename"],
        "path": target_path,
        "genre": track["genre"],
        "genre_class": track["genre_class"],
        "duration": track["duration_sec"],
        "status": "downloaded"
    }
