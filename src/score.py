import json
import wave
import numpy as np

SR = 48000

def make_river_ambience(n: int, seed: int, underwater_mask: np.ndarray) -> np.ndarray:
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    freqs[0] = 1.0

    # Río superficial (brillo de corriente + cuerpo medio)
    surf = (1.0 / np.power(freqs, 0.62)) * np.exp(-freqs / 1650.0) * (1.0 - np.exp(-freqs / 95.0))
    sparkle = 0.20 * np.exp(-((freqs - 2500.0) / 850.0) ** 2)
    sig_surf = np.fft.irfft(spec * (surf + sparkle), n=n)
    sig_surf /= (np.max(np.abs(sig_surf)) + 1e-9)

    # Río subacuático inmersivo (paso bajo profundo para Shot 3 "dentro del río")
    sub = (1.0 / np.power(freqs, 0.78)) * np.exp(-freqs / 340.0) * (1.0 - np.exp(-freqs / 45.0))
    sig_sub = np.fft.irfft(spec * sub, n=n)
    sig_sub /= (np.max(np.abs(sig_sub)) + 1e-9)

    return sig_surf * (1.0 - underwater_mask) + sig_sub * 1.15 * underwater_mask

def add_event(buf_l: np.ndarray, buf_r: np.ndarray, t0: float, sig: np.ndarray, pan: float = 0.0, gain: float = 1.0):
    i0 = int(t0 * SR)
    if i0 < 0 or i0 >= len(buf_l):
        return
    i1 = min(len(buf_l), i0 + len(sig))
    seg = sig[: i1 - i0] * gain
    gl = np.sqrt(0.5 * (1.0 - pan))
    gr = np.sqrt(0.5 * (1.0 + pan))
    buf_l[i0:i1] += seg * gl
    buf_r[i0:i1] += seg * gr

def main():
    with open("clock.json", "r", encoding="utf-8") as f:
        clock = json.load(f)

    dur = float(clock["duration"])
    ev = clock["events"]
    n = int(round(dur * SR))
    t = np.arange(n) / SR

    # Transición suave hacia sonido subacuático al entrar al Shot 3
    uw_cut = float(ev["underwater_cut"])
    uw_mask = np.clip((t - (uw_cut - 0.15)) / 0.45, 0.0, 1.0)

    riv_l = make_river_ambience(n, seed=101, underwater_mask=uw_mask) * 0.115
    riv_r = make_river_ambience(n, seed=202, underwater_mask=uw_mask) * 0.088
    buf_l = riv_l * (0.88 + 0.12 * np.sin(2 * np.pi * 0.16 * t))
    buf_r = riv_r * (0.88 + 0.12 * np.sin(2 * np.pi * 0.21 * t + 1.1))

    # Cama documental cálida tipo chelo en Re
    fade_in = np.clip(t / 1.4, 0.0, 1.0)
    fade_out = np.clip((dur - t) / 1.6, 0.0, 1.0)
    env = fade_in * fade_out
    f0 = 73.42 * (1.0 + 0.0025 * np.sin(2 * np.pi * 4.0 * t))
    ph = 2 * np.pi * np.cumsum(f0) / SR
    cello = (0.52 * np.sin(ph) + 0.28 * np.sin(2 * ph) + 0.12 * np.sin(3 * ph)) * env * 0.052
    fifth = 0.030 * np.sin(2 * np.pi * 110.0 * t) * env
    buf_l += cello + fifth
    buf_r += cello * 0.92 + fifth * 1.04

    rng = np.random.default_rng(77)

    def band_noise(dur_s, lo, hi, env):
        """Ruido filtrado entre lo y hi (Hz) con envolvente env(x), x en 0..1."""
        m = int(dur_s * SR)
        spec = np.fft.rfft(rng.standard_normal(m))
        fr = np.fft.rfftfreq(m, 1.0 / SR)
        spec *= np.exp(-0.5 * (np.log(np.maximum(fr, 1.0) / np.sqrt(lo * hi)) / (0.5 * np.log(hi / lo))) ** 2)
        sig = np.fft.irfft(spec, n=m)
        return sig / (np.max(np.abs(sig)) + 1e-9) * env(np.linspace(0.0, 1.0, m))

    bump = lambda x: np.sin(np.pi * x) ** 2

    # 1. Mosca patinando: siseo de estela (gancho y drag) + ráfaga de viento suave en la apertura
    hook = ev["rewind_start"]
    add_event(buf_l, buf_r, 0.0, band_noise(hook, 1400, 4200, lambda x: np.clip(x / 0.06, 0, 1) * np.clip((1 - x) / 0.08, 0, 1)), pan=0.10, gain=0.075)
    add_event(buf_l, buf_r, 0.0, band_noise(hook, 220, 620, bump), pan=-0.25, gain=0.10)
    skate = ev["skate_end"] - ev["skate_start"]
    add_event(buf_l, buf_r, ev["skate_start"], band_noise(skate, 1400, 4200, lambda x: x ** 1.2 * np.clip((1 - x) / 0.10, 0, 1)), pan=0.10, gain=0.095)

    # 2. Rebobinado: barrido que crece y se corta en seco, como cinta hacia atrás
    rew = ev["rewind_end"] - ev["rewind_start"]
    trw = np.arange(int(rew * SR)) / SR
    rise = (trw / rew) ** 2 * np.clip((rew - trw) / 0.03, 0.0, 1.0)
    chirp = np.sin(2 * np.pi * np.cumsum(180.0 + 520.0 * (trw / rew) ** 2) / SR) * rise
    add_event(buf_l, buf_r, ev["rewind_start"], chirp, gain=0.045)
    add_event(buf_l, buf_r, ev["rewind_start"], band_noise(rew, 500, 3000, lambda x: x ** 2 * np.clip((1 - x) / 0.03, 0, 1)), gain=0.13)

    # 3. Dos lances: silbido de línea + caída delicada de la mosca seca
    td = np.arange(int(0.24 * SR)) / SR
    f_drop = 520.0 + 440.0 * np.exp(-td / 0.038)
    s_drop = np.sin(2 * np.pi * np.cumsum(f_drop) / SR) * np.exp(-td / 0.035)
    for start, drop in (("cast1_start", "fly_drop1"), ("cast2_start", "fly_drop2")):
        add_event(buf_l, buf_r, ev[start], band_noise(ev[drop] - ev[start], 700, 2600, bump), pan=-0.15, gain=0.15)
        add_event(buf_l, buf_r, ev[drop], s_drop, pan=0.28, gain=0.18)

    # 4. La panza se carga (cuerpo grave que crece) y luego se tensa y remolca la mosca (tono que sube)
    add_event(buf_l, buf_r, ev["bow_start"], band_noise(ev["skate_start"] - ev["bow_start"], 130, 420, lambda x: x * np.clip((1 - x) / 0.12, 0, 1)), pan=-0.20, gain=0.12)
    tt = np.arange(int(skate * SR)) / SR
    tension = np.sin(2 * np.pi * np.cumsum(146.8 + 28.0 * (tt / skate)) / SR) * (tt / skate) * np.clip((skate - tt) / 0.25, 0.0, 1.0)
    add_event(buf_l, buf_r, ev["skate_start"], tension, pan=-0.05, gain=0.050)

    # 5. Mend: la línea se levanta del agua y vuelve a posarse aguas arriba
    lift = ev["mend_peak"] - ev["mend_start"]
    add_event(buf_l, buf_r, ev["mend_start"], band_noise(lift, 600, 2400, lambda x: np.exp(-((x - 0.38) / 0.17) ** 2)), pan=-0.22, gain=0.19)
    add_event(buf_l, buf_r, ev["mend_peak"] - 0.12, band_noise(0.30, 300, 1200, lambda x: np.exp(-6 * x) * np.clip(x / 0.04, 0, 1)), pan=-0.22, gain=0.06)

    # 6. Dead drift: la tensión se resuelve en un acorde abierto y tranquilo (Re-La)
    dd = ev["underwater_cut"] - ev["dead_drift_start"]
    tq = np.arange(int(dd * SR)) / SR
    calm = (np.sin(2 * np.pi * 146.8 * tq) + 0.6 * np.sin(2 * np.pi * 220.0 * tq)) * np.sin(np.pi * tq / dd) ** 1.2
    add_event(buf_l, buf_r, ev["dead_drift_start"], calm, pan=0.05, gain=0.026)

    # 7. Inmersión subacuática suave en el corte al Shot 3
    tu = np.arange(int(0.65 * SR)) / SR
    sub_boom = np.sin(2 * np.pi * (88.0 * np.exp(-tu / 0.25) + 42.0) * tu) * np.exp(-tu / 0.22)
    add_event(buf_l, buf_r, uw_cut, sub_boom, pan=0.0, gain=0.20)

    # 8. Toma vista desde abajo (plop grave orgánico)
    tr = np.arange(int(0.95 * SR)) / SR
    f_plop = 165.0 + 360.0 * (1.0 - np.exp(-tr / 0.065))
    plop = np.sin(2 * np.pi * np.cumsum(f_plop) / SR) * np.exp(-tr / 0.085)
    add_event(buf_l, buf_r, ev["trout_take"], plop, pan=0.15, gain=0.30)

    stereo = np.stack([buf_l, buf_r], axis=1)
    peak = np.max(np.abs(stereo))
    if peak > 0.92:
        stereo *= 0.92 / peak

    pcm = (stereo * 32767.0).astype(np.int16)
    with wave.open("build/sfx.wav", "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    print(f"OK -> build/sfx.wav ({dur:.2f}s, incluye transición a audio subacuático en t={uw_cut:.2f}s).")

if __name__ == "__main__":
    main()
