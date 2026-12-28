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

    # 1. Silbido sutil del lance (cast) + caída delicada de la mosca seca
    tc = np.arange(int(0.55 * SR)) / SR
    cast_swish = np.convolve(rng.standard_normal(len(tc)), np.ones(28) / 28.0, mode="same")
    cast_swish *= np.exp(-((tc - 0.22) / 0.12) ** 2)
    add_event(buf_l, buf_r, ev["cast_start"], cast_swish, pan=-0.15, gain=0.18)

    td = np.arange(int(0.24 * SR)) / SR
    f_drop = 520.0 + 440.0 * np.exp(-td / 0.038)
    s_drop = np.sin(2 * np.pi * np.cumsum(f_drop) / SR) * np.exp(-td / 0.035)
    add_event(buf_l, buf_r, ev["fly_drop"], s_drop, pan=0.28, gain=0.18)

    # Segundo lance: la mosca se posa en mend_start
    add_event(buf_l, buf_r, ev["mend_start"] - (ev["fly_drop"] - ev["cast_start"]), cast_swish, pan=-0.15, gain=0.18)
    add_event(buf_l, buf_r, ev["mend_start"], s_drop, pan=0.28, gain=0.18)

    # 2. Mend aéreo aguas arriba
    tm = np.arange(int(0.75 * SR)) / SR
    mend_swish = np.convolve(rng.standard_normal(len(tm)), np.ones(32) / 32.0, mode="same")
    mend_swish *= np.exp(-((tm - 0.18) / 0.10) ** 2)
    add_event(buf_l, buf_r, ev["mend_start"], mend_swish, pan=-0.22, gain=0.22)

    # 3. Inmersión subacuática suave en el corte al Shot 3
    tu = np.arange(int(0.65 * SR)) / SR
    sub_boom = np.sin(2 * np.pi * (88.0 * np.exp(-tu / 0.25) + 42.0) * tu) * np.exp(-tu / 0.22)
    add_event(buf_l, buf_r, uw_cut, sub_boom, pan=0.0, gain=0.20)

    # 4. Tomada en superficie vista desde abajo (plop grave orgánico)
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
