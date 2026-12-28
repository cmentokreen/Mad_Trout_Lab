import asyncio
import json
import os
import subprocess
import edge_tts

VOICE_EN = os.environ.get("TTS_VOICE", "en-GB-RyanNeural")
RATE_EN = os.environ.get("TTS_RATE", "-9%")
PITCH_EN = os.environ.get("TTS_PITCH", "-4Hz")

EXPORT_ES_DUB = os.environ.get("EXPORT_ES_DUB", "1") == "1"
VOICE_ES = os.environ.get("TTS_VOICE_ES", "es-MX-JorgeNeural")

BEATS = [
    {
        "id": "macro_fly",
        "shot": "shot1_macro",
        "pause_before": 0.45,
        "en": "A size fourteen Parachute Adams, tied to five-X fluorocarbon... weightless, yet governed by river hydraulics.",
        "es": "Una Parachute Adams número catorce, atada a fluorocarbono cinco X... sin peso, pero gobernada por la hidráulica del río.",
    },
    {
        "id": "hydraulics",
        "shot": "shot2_river",
        "pause_before": 0.55,
        "en": "In a Patagonian stream, flow is never uniform. The fast thalweg brushes a submerged boulder, carving a calm velocity shelter.",
        "es": "En un río patagónico, el flujo nunca es uniforme. El thalweg rápido roza una roca sumergida, creando un refugio de velocidad.",
    },
    {
        "id": "cast_drag",
        "shot": "shot2_river",
        "pause_before": 0.55,
        "en": "Cast six meters across the shear zone, and faster water bows the line—creating hydraulic drag. The fly skates... and the trout refuses.",
        "es": "Al lanzar seis metros cruzando la zona de cizalladura, el agua rápida curva la línea generando arrastre hidráulico. La mosca patina... y la trucha desconfía.",
    },
    {
        "id": "mend_drift",
        "shot": "shot2_river",
        "pause_before": 0.55,
        "en": "One subtle upstream mend resets the line above the seam. Freed from tension, the fly enters a true dead drift.",
        "es": "Un leve mend aguas arriba reposiciona la línea sobre la costura. Sin tensión, la mosca entra en deriva libre.",
    },
    {
        "id": "underwater_rise",
        "shot": "shot3_trout",
        "pause_before": 0.50,
        "en": "At the exact velocity of the pocket... the brown trout lifts from the cushion—and takes.",
        "es": "A la velocidad exacta del remanso... la trucha marrón asciende desde el colchón hidráulico—y toma.",
    },
]

def get_duration(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]).decode().strip()
    return float(out)

def fmt_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"

async def synth_beat(text: str, voice: str, rate: str, pitch: str, out_mp3: str):
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await communicate.save(out_mp3)

def mix_beats_to_wav(mp3_paths, starts, total_duration, out_wav):
    concat_inputs, filter_parts = [], []
    for idx, (p, st) in enumerate(zip(mp3_paths, starts), start=1):
        concat_inputs.extend(["-i", p])
        delay_ms = int(round(st * 1000))
        filter_parts.append(f"[{idx-1}:a]adelay={delay_ms}|{delay_ms},aresample=48000[a{idx}]")
    mix_inputs = "".join(f"[a{i}]" for i in range(1, len(mp3_paths) + 1))
    filter_complex = (
        ";".join(filter_parts)
        + f";{mix_inputs}amix=inputs={len(mp3_paths)}:duration=longest:normalize=0,"
        + f"highpass=f=65,equalizer=f=135:t=q:w=1.2:g=2.2,apad=whole_dur={total_duration}[vout]"
    )
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", *concat_inputs,
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-ac", "2", "-ar", "48000",
        out_wav
    ], check=True)

async def main():
    os.makedirs("build/voice", exist_ok=True)
    fps = int(os.environ.get("VIDEO_FPS", "24"))
    timeline = {}
    srt_en, srt_es = [], []
    en_paths, en_starts = [], []

    cursor = 0.0
    for idx, beat in enumerate(BEATS, start=1):
        mp3_path = f"build/voice/v2_beat_{idx}_{beat['id']}_en.mp3"
        await synth_beat(beat["en"], VOICE_EN, RATE_EN, PITCH_EN, mp3_path)
        dur = get_duration(mp3_path)

        start = round(cursor + beat["pause_before"], 3)
        end = round(start + dur, 3)
        timeline[beat["id"]] = {
            "shot": beat["shot"],
            "start": start,
            "end": end,
            "duration": round(dur, 3),
            "en": beat["en"],
            "es": beat["es"],
        }
        srt_en.append(f"{idx}\n{fmt_srt_time(start)} --> {fmt_srt_time(end)}\n{beat['en']}\n")
        srt_es.append(f"{idx}\n{fmt_srt_time(start)} --> {fmt_srt_time(end)}\n{beat['es']}\n")
        en_paths.append(mp3_path)
        en_starts.append(start)
        cursor = end

    tail_hold = 1.6
    total_duration = round(cursor + tail_hold, 3)
    mix_beats_to_wav(en_paths, en_starts, total_duration, "build/voice.wav")

    if EXPORT_ES_DUB:
        es_paths = []
        for idx, beat in enumerate(BEATS, start=1):
            p_es = f"build/voice/v2_beat_{idx}_{beat['id']}_es.mp3"
            await synth_beat(beat["es"], VOICE_ES, "-9%", "-4Hz", p_es)
            es_paths.append(p_es)
        mix_beats_to_wav(es_paths, en_starts, total_duration, "build/voice_es.wav")
        print(f"OK -> Pista secundaria ES generada: build/voice_es.wav ({VOICE_ES})")

    # Límites exactos de los 3 planos cinematográficos
    s1_end = round((timeline["macro_fly"]["end"] + timeline["hydraulics"]["start"]) * 0.5, 3)
    s2_end = round((timeline["mend_drift"]["end"] + timeline["underwater_rise"]["start"]) * 0.5, 3)

    shots = {
        "shot1_macro": {"start": 0.0, "end": s1_end, "duration": round(s1_end, 3)},
        "shot2_river": {"start": s1_end, "end": s2_end, "duration": round(s2_end - s1_end, 3)},
        "shot3_trout": {"start": s2_end, "end": total_duration, "duration": round(total_duration - s2_end, 3)},
    }

    cd = timeline["cast_drag"]
    md = timeline["mend_drift"]
    ur = timeline["underwater_rise"]
    events = {
        "cast_start": round(cd["start"] + 0.05, 3),
        "fly_drop": round(cd["start"] + 0.55, 3),
        "drag_peak": round(cd["start"] + cd["duration"] * 0.54, 3),
        "mend_start": round(md["start"] + 0.35, 3),
        "mend_peak": round(md["start"] + 1.35, 3),
        "dead_drift_start": round(md["start"] + 1.55, 3),
        "underwater_cut": s2_end,
        "trout_take": round(ur["end"] - 0.35, 3),
    }

    clock = {
        "brand": "Mad Trout Lab",
        "title": "Pilot 1 v2 (3-Shot Cinema Hydrology): Dead Drift vs. Drag",
        "fps": fps,
        "duration": total_duration,
        "voice": {"lang": "en", "name": VOICE_EN, "rate": RATE_EN, "pitch": PITCH_EN},
        "shots": shots,
        "beats": timeline,
        "events": events,
    }

    with open("clock.json", "w", encoding="utf-8") as f:
        json.dump(clock, f, indent=2, ensure_ascii=False)
    with open("build/subtitles_en.srt", "w", encoding="utf-8") as f:
        f.write("\n".join(srt_en))
    with open("build/subtitles_es.srt", "w", encoding="utf-8") as f:
        f.write("\n".join(srt_es))

    print(f"OK -> {VOICE_EN} | Total: {total_duration}s ({int(round(total_duration*fps))} frames @ {fps} fps)")
    for sname, sinfo in shots.items():
        print(f"  plano {sname:14s}: {sinfo['start']:5.2f}s -> {sinfo['end']:5.2f}s ({sinfo['duration']:.2f}s)")

if __name__ == "__main__":
    asyncio.run(main())
