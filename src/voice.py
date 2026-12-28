import asyncio
import json
import os
import subprocess
import wave
import edge_tts
import numpy as np

VOICE_EN = os.environ.get("TTS_VOICE", "en-GB-RyanNeural")
RATE_EN = os.environ.get("TTS_RATE", "-9%")
PITCH_EN = os.environ.get("TTS_PITCH", "-4Hz")

EXPORT_ES_DUB = os.environ.get("EXPORT_ES_DUB", "1") == "1"
VOICE_ES = os.environ.get("TTS_VOICE_ES", "es-MX-JorgeNeural")

# Guion "Dead drift vs drag en 30 s": un momento = una imagen, un texto grande y una frase.
#   lead    : aire antes de la voz dentro del momento (s)
#   min_dur : duración mínima del momento (s); si la voz EN o ES no cabe, el momento se alarga
GAP_AFTER = 0.30  # silencio mínimo tras la voz más larga (EN o ES) antes del momento siguiente
BEATS = [
    {
        "id": "skating_hook", "shot": "shot2_river", "lead": 0.12, "min_dur": 3.0,
        "en": "Your fly is skating. Trout notice.",
        "es": "Tu mosca patina. La trucha lo nota.",
    },
    {
        "id": "rewind_currents", "shot": "shot2_river", "lead": 0.10, "min_dur": 4.0,
        "en": "Rewind. Fast water here, slow water there.",
        "es": "Retrocedamos. Aquí agua rápida, allá lenta.",
    },
    {
        "id": "line_bows", "shot": "shot2_river", "lead": 0.25, "min_dur": 4.0,
        "en": "The fast current catches your line and bows it.",
        "es": "La corriente rápida toma tu línea y la curva.",
    },
    {
        "id": "drag", "shot": "shot2_river", "lead": 0.10, "min_dur": 3.5,
        "en": "That bow tows your fly. That's drag.",
        "es": "Esa panza remolca tu mosca. Eso es drag.",
    },
    {
        "id": "mend", "shot": "shot2_river", "lead": 0.25, "min_dur": 4.5,
        "en": "Cast again, and mend upstream before drag starts.",
        "es": "Lanza de nuevo y corrige aguas arriba antes del drag.",
    },
    {
        "id": "dead_drift", "shot": "shot2_river", "lead": 0.30, "min_dur": 5.0,
        "en": "Now your fly rides with the water. Dead drift.",
        "es": "Ahora tu mosca viaja con el agua. Dead drift.",
    },
    {
        "id": "take", "shot": "shot3_trout", "lead": 1.35, "min_dur": 4.4,
        "en": "And the trout takes.",
        "es": "Y la trucha toma.",
    },
]

def trim_silence(src: str, out_wav: str, sr: int = 48000) -> float:
    """Quita el silencio que edge-tts agrega al inicio y al final (~0.2 s y ~0.9 s). Devuelve la duración."""
    raw = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-i", src, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"
    ])
    x = np.frombuffer(raw, dtype=np.int16)
    hop = sr // 100
    n = len(x) // hop
    rms = np.sqrt(np.mean((x[:n * hop].reshape(n, hop) / 32768.0) ** 2, axis=1))
    voiced = np.flatnonzero(rms > 10 ** (-45 / 20))
    if len(voiced) == 0:
        raise RuntimeError(f"La síntesis de {src} no contiene voz.")
    i0 = max(0, (voiced[0] - 3) * hop)
    i1 = min(len(x), (voiced[-1] + 10) * hop)
    seg = x[i0:i1]
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(seg.tobytes())
    return round(len(seg) / sr, 3)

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

def mix_beats_to_wav(voice_paths, starts, total_duration, out_wav):
    concat_inputs, filter_parts = [], []
    for idx, (p, st) in enumerate(zip(voice_paths, starts), start=1):
        concat_inputs.extend(["-i", p])
        delay_ms = int(round(st * 1000))
        filter_parts.append(f"[{idx-1}:a]adelay={delay_ms}|{delay_ms},aresample=48000[a{idx}]")
    mix_inputs = "".join(f"[a{i}]" for i in range(1, len(voice_paths) + 1))
    filter_complex = (
        ";".join(filter_parts)
        + f";{mix_inputs}amix=inputs={len(voice_paths)}:duration=longest:normalize=0,"
        + f"highpass=f=65,equalizer=f=135:t=q:w=1.2:g=2.2,apad=whole_dur={total_duration}[vout]"
    )
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", *concat_inputs,
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-ac", "2", "-ar", "48000",
        out_wav
    ], check=True)

async def synth_track(lang: str, voice: str, rate: str, pitch: str):
    """Sintetiza los 7 momentos en paralelo y devuelve (rutas, duraciones) ya sin silencios."""
    mp3s = [f"build/voice/v3_beat_{i}_{b['id']}_{lang}.mp3" for i, b in enumerate(BEATS, start=1)]
    await asyncio.gather(*(synth_beat(b[lang], voice, rate, pitch, p) for b, p in zip(BEATS, mp3s)))
    wavs = [p.replace(".mp3", ".wav") for p in mp3s]
    return wavs, [trim_silence(m, w) for m, w in zip(mp3s, wavs)]

def check_no_overlap(lang: str, starts, durs, total: float):
    """Falla si una frase pisa a la siguiente o se sale del video."""
    for i, (st, d) in enumerate(zip(starts, durs)):
        limit = starts[i + 1] if i + 1 < len(starts) else total
        margin = limit - (st + d)
        print(f"  voz {lang} {BEATS[i]['id']:16s}: {st:6.2f}s -> {st + d:6.2f}s | margen {margin:.2f}s")
        if margin < 0.10:
            raise RuntimeError(f"La voz {lang} de '{BEATS[i]['id']}' se solapa con lo que sigue ({margin:.2f}s).")

async def main():
    os.makedirs("build/voice", exist_ok=True)
    fps = int(os.environ.get("VIDEO_FPS", "24"))

    en_paths, en_durs = await synth_track("en", VOICE_EN, RATE_EN, PITCH_EN)
    es_paths, es_durs = None, None
    if EXPORT_ES_DUB:
        es_paths, es_durs = await synth_track("es", VOICE_ES, "-9%", "-4Hz")

    # Ambos idiomas comparten imagen e inicios: cada momento dura lo que pida la voz más larga
    timeline, starts, cursor = {}, [], 0.0
    for i, beat in enumerate(BEATS):
        longest = max(en_durs[i], es_durs[i] if es_durs else 0.0)
        begin = cursor
        start = round(begin + beat["lead"], 3)
        finish = round(begin + max(beat["min_dur"], beat["lead"] + longest + GAP_AFTER), 3)
        timeline[beat["id"]] = {
            "shot": beat["shot"],
            "begin": begin, "finish": finish,      # ventana visual del momento
            "start": start, "end": round(start + en_durs[i], 3),  # voz EN
            "end_es": round(start + es_durs[i], 3) if es_durs else None,
            "duration": en_durs[i],
            "en": beat["en"], "es": beat["es"],
        }
        starts.append(start)
        cursor = finish
    total_duration = cursor

    check_no_overlap("EN", starts, en_durs, total_duration)
    mix_beats_to_wav(en_paths, starts, total_duration, "build/voice.wav")
    if es_paths:
        check_no_overlap("ES", starts, es_durs, total_duration)
        mix_beats_to_wav(es_paths, starts, total_duration, "build/voice_es.wav")
        print(f"OK -> Pista secundaria ES generada: build/voice_es.wav ({VOICE_ES})")

    def srt(lang, end_key):
        return [
            f"{i}\n{fmt_srt_time(b['start'])} --> {fmt_srt_time(b[end_key] or b['end'])}\n{b[lang]}\n"
            for i, b in enumerate(timeline.values(), start=1)
        ]
    srt_en, srt_es = srt("en", "end"), srt("es", "end_es")

    # Este corto usa 2 planos: el río (apertura en acercamiento + plano abierto) y el subacuático
    s2_end = timeline["take"]["begin"]
    shots = {
        "shot2_river": {"start": 0.0, "end": s2_end, "duration": s2_end},
        "shot3_trout": {"start": s2_end, "end": total_duration, "duration": round(total_duration - s2_end, 3)},
    }

    rw, lb, dg = timeline["rewind_currents"], timeline["line_bows"], timeline["drag"]
    md, dd, tk = timeline["mend"], timeline["dead_drift"], timeline["take"]
    cast_time = 0.50  # del inicio del lance a la mosca posada
    ev = {
        "rewind_start": rw["begin"],
        "rewind_end": rw["begin"] + 1.10,
        "cast1_start": rw["begin"] + 1.10,
        "fly_drop1": rw["begin"] + 1.10 + cast_time,
        "fast_cue": rw["start"] + rw["duration"] * 0.44,   # "Fast water here"
        "slow_cue": rw["start"] + rw["duration"] * 0.75,   # "slow water there"
        "bow_start": lb["begin"] + 0.10,
        "bow_end": lb["finish"] - 0.25,
        "skate_start": dg["begin"] + 0.10,
        "skate_end": dg["finish"] - 0.35,
        "cast2_start": md["begin"],
        "fly_drop2": md["begin"] + cast_time,
        "mend_start": md["start"] + md["duration"] * 0.30,  # "mend upstream"
        "mend_peak": md["start"] + md["duration"] * 0.30 + 1.10,
        "dead_drift_start": dd["begin"],
        "underwater_cut": s2_end,
        "trout_take": tk["end"] - 0.35,                     # "takes"
        "closing_start": tk["end"] + 0.45,
    }
    events = {k: round(v, 3) for k, v in ev.items()}

    clock = {
        "brand": "Mad Trout Lab",
        "title": "Dead Drift vs. Drag (30 s)",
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
