import gc
import json
import math
import os
import subprocess

ASPECT = os.environ.get("ASPECT", "9x16")
AI_STEPS = int(os.environ.get("AI_STEPS", "30"))
FORCE_REGEN = os.environ.get("FORCE_REGEN_SHOTS", "")  # ej. "shot1_macro,shot3_trout" o "all"

WIDTH, HEIGHT = (1080, 1920) if ASPECT == "9x16" else (1920, 1080)

with open("clock.json", "r", encoding="utf-8") as f:
    CLOCK = json.load(f)

FPS = int(CLOCK["fps"])
SHOTS = CLOCK["shots"]
os.makedirs("build/shots", exist_ok=True)

SHOT_CONFIG = {
    "shot1_macro": {
        "raw": f"build/shots/shot1_macro_raw_{ASPECT}.mp4",
        "prepared": f"build/shots/shot1_macro_prep_{ASPECT}.mp4",
        "real_env": "SHOT1_REAL_VIDEO",
        "seed": int(os.environ.get("SEED_SHOT1", "1014")),
        "slowmo": 1.15,
        "prompt": (
            "Extreme macro cinematography close-up of a realistic hand-tied Parachute Adams dry fly fishing lure "
            "with white calf-tail parachute post, delicate grizzly hackle feathers, and grey fur body, "
            "tied neatly to a fine clear nylon monofilament tippet line, held gently above a rushing Patagonian mountain river. "
            "Ultra-shallow depth of field, soft golden forest bokeh and glistening moving river water softly blurred in background, "
            "BBC Earth and Patagonia Films documentary style, 100mm macro lens on RED V-Raptor, crisp natural droplets, "
            "organic film grain, photorealistic, slow gentle breathing motion, no text, no watermark."
        ),
    },
    "shot2_river": {
        "raw": f"build/bg_ai_raw_{ASPECT}.mp4",  # Reutiliza automáticamente el río patagónico ya generado en Drive!
        "prepared": f"build/shots/shot2_river_prep_{ASPECT}.mp4",
        "real_env": "SHOT2_REAL_VIDEO",
        "seed": int(os.environ.get("SEED_SHOT2", "2026")),
        "slowmo": 1.35,
        "brightness": 0.02,
        "gamma": 1.05,
        "vignette": "PI/7",
        "prompt": (
            "Static top-down drone cinematography of a crystal-clear Patagonian mountain trout river flowing downward from top to bottom, "
            "BBC Earth nature documentary film style, shot on RED V-Raptor with polarizing filter. "
            "Left side has faster flowing deep emerald-slate water with natural ripples and white water riffles; "
            "right side has a darker, slower calm eddy behind submerged wet mossy boulders over dark basalt river cobbles. "
            "Soft late-afternoon golden sunlight glinting off water ripples, rich dark cinema shadows, locked-off steady camera, "
            "photorealistic 35mm film grain, no people, no boats, no text."
        ),
    },
    "shot3_trout": {
        "raw": f"build/shots/shot3_trout_raw_{ASPECT}.mp4",
        "prepared": f"build/shots/shot3_trout_prep_{ASPECT}.mp4",
        "real_env": "SHOT3_REAL_VIDEO",
        "seed": int(os.environ.get("SEED_SHOT3", "3088")),
        "slowmo": 1.55,
        # Segundo del clip crudo en que la trucha abre la boca: se alinea con el evento trout_take.
        # Depende de la toma: si cambias SEED_SHOT3 o usas un clip real, ajústalo ("" = sin alinear).
        "take_raw": os.environ.get("SHOT3_TAKE_RAW", "3.9"),
        "prompt": (
            "Immersive underwater river cinematography from inside a crystal-clear Patagonian mountain stream, "
            "looking slightly upward at a real wild brown trout with golden flanks, olive spotted back, and translucent fins "
            "holding steady in the calm current behind a dark mossy boulder, fins gently undulating against the flow. "
            "Silvery shimmering water surface overhead pierced by golden sunbeams and light caustics dancing on river cobbles. "
            "The brown trout smoothly tilts upward and glides slowly toward a tiny dry fly floating on the surface film above. "
            "BBC Earth Planet Earth underwater documentary footage, shot on underwater housing cinema camera, natural murky depth, "
            "photorealistic, organic water particles drifting past, no cartoon, no cgi, no text."
        ),
    },
}

NEG_PROMPT = (
    "cartoon, anime, 3d render, cgi, video game, plastic, bright neon, overexposed, "
    "text, watermark, logo, distorted anatomy, shaky camera, low quality, artifacts"
)

def get_duration(path: str) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]).decode().strip()
    return float(out)

def build_xfade_chain(n_copies: int, step: float, fade: float):
    fc = []
    prev = "[0:v]"
    for idx in range(1, n_copies):
        offset = idx * step
        out_lbl = f"[v{idx}]"
        fc.append(f"{prev}[{idx}:v]xfade=transition=fade:duration={fade:.3f}:offset={offset:.3f}{out_lbl}")
        prev = out_lbl
    return ";".join(fc), prev

def grade_and_fit(src_path: str, out_path: str, target_dur: float, slowmo: float,
                  brightness: float = -0.03, gamma: float = 0.95, vignette: str = "PI/5",
                  trim: float = 0.0, hold_last: bool = False):
    tmp = out_path.replace(".mp4", "_tmp.mp4")
    vf = [
        f"setpts={slowmo:.2f}*(PTS-STARTPTS)",
        f"framerate=fps={FPS}",
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={WIDTH}:{HEIGHT}",
        f"eq=contrast=1.07:brightness={brightness}:saturation=0.94:gamma={gamma}",
        "colorbalance=rs=-0.025:gs=0.01:bs=0.035:rm=-0.015:gm=0.008:bm=0.018",
        f"vignette=angle={vignette}",
    ]
    if hold_last:  # sostener el último cuadro en vez de repetir la acción en bucle
        vf.append(f"tpad=stop_mode=clone:stop_duration={target_dur:.3f}")
    vf.append("noise=alls=3:allf=t+u")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{trim:.3f}", "-i", src_path, "-an",
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
        tmp
    ], check=True)

    clip_dur = get_duration(tmp)
    if clip_dur >= target_dur:
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", tmp, "-t", f"{target_dur:.3f}", "-c", "copy", out_path
        ], check=True)
    else:
        fade = min(1.0, clip_dur * 0.28)
        step = max(0.5, clip_dur - fade)
        n_copies = int(math.ceil((target_dur - fade) / step)) + 1
        inputs = []
        for _ in range(n_copies):
            inputs.extend(["-i", tmp])
        fc_str, final_lbl = build_xfade_chain(n_copies, step, fade)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            *inputs, "-filter_complex", fc_str, "-map", final_lbl,
            "-t", f"{target_dur:.3f}", "-r", str(FPS),
            "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
            out_path
        ], check=True)
    if os.path.exists(tmp):
        os.remove(tmp)

def main():
    force_set = {x.strip() for x in FORCE_REGEN.split(",") if x.strip()}
    need_ai = []

    # Revisar qué planos ya existen en caché o vienen de video real
    active = [name for name in SHOT_CONFIG if name in SHOTS]  # solo los planos que usa este corto
    for sname in active:
        cfg = SHOT_CONFIG[sname]
        real_path = os.environ.get(cfg["real_env"], "").strip()
        if real_path and os.path.exists(real_path):
            print(f"[{sname}] Usando clip real proporcionado: {real_path}", flush=True)
            continue
        must_regen = ("all" in force_set) or (sname in force_set)
        if not os.path.exists(cfg["raw"]) or must_regen:
            need_ai.append(sname)
        else:
            print(f"[{sname}] Reutilizando clip base en caché: {cfg['raw']}", flush=True)

    # Cargar Wan 2.1 UNA sola vez para generar los planos que falten
    if need_ai:
        import torch
        from diffusers import AutoencoderKLWan, WanPipeline
        from diffusers.utils import export_to_video

        if not torch.cuda.is_available():
            raise RuntimeError("No se detectó GPU CUDA. Cambia el entorno en Colab a GPU L4 o A100.")
        vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        print(f"[AI] Cargando Wan 2.1 (1.3B) en {torch.cuda.get_device_name(0)} ({vram_gb:.1f} GB) para generar: {need_ai}", flush=True)

        model_id = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
        vae = AutoencoderKLWan.from_pretrained(model_id, subfolder="vae", torch_dtype=torch.float32)
        pipe = WanPipeline.from_pretrained(model_id, vae=vae, torch_dtype=torch.bfloat16)
        pipe.enable_model_cpu_offload()
        pipe.vae.enable_tiling()

        gen_w, gen_h = (480, 832) if ASPECT == "9x16" else (832, 480)
        for sname in need_ai:
            cfg = SHOT_CONFIG[sname]
            print(f"[AI] Generando {sname} ({gen_w}x{gen_h}, 81 frames, {AI_STEPS} steps, seed={cfg['seed']})...", flush=True)
            gen = torch.Generator(device="cuda").manual_seed(cfg["seed"])
            frames = pipe(
                prompt=cfg["prompt"],
                negative_prompt=NEG_PROMPT,
                height=gen_h,
                width=gen_w,
                num_frames=81,
                num_inference_steps=AI_STEPS,
                guidance_scale=5.2,
                generator=gen,
            ).frames[0]
            export_to_video(frames, cfg["raw"], fps=16)
            print(f"[AI] Guardado: {cfg['raw']} ({get_duration(cfg['raw']):.2f}s)", flush=True)

        del pipe, vae
        gc.collect()
        torch.cuda.empty_cache()

    # Etalonar, ajustar duración y ensamblar la pista maestra continua con crossfades suaves (0.40s)
    fade = 0.40
    prepped = []
    for idx, sname in enumerate(active):
        cfg = SHOT_CONFIG[sname]
        real_path = os.environ.get(cfg["real_env"], "").strip()
        src = real_path if (real_path and os.path.exists(real_path)) else cfg["raw"]
        # Agregar solapamiento para crossfade entre planos
        extra = fade if idx < len(active) - 1 else 0.45
        target_d = float(SHOTS[sname]["duration"]) + extra
        slowmo = 1.0 if (real_path and os.path.exists(real_path)) else cfg["slowmo"]
        print(f"[GRADE] Preparando {sname} ({target_d:.2f}s)...", flush=True)
        look = {k: cfg[k] for k in ("brightness", "gamma", "vignette") if k in cfg}
        if cfg.get("take_raw"):
            take_rel = float(CLOCK["events"]["trout_take"]) - float(SHOTS[sname]["start"])
            look.update(trim=max(0.0, float(cfg["take_raw"]) - take_rel / slowmo), hold_last=True)
        grade_and_fit(src, cfg["prepared"], target_d, slowmo, **look)
        prepped.append(cfg["prepared"])

    master_bg = f"build/master_bg_v2_{ASPECT}.mp4"
    fc, prev = [], "[0:v]"
    for idx in range(1, len(active)):
        offset = float(SHOTS[active[idx]]["start"])
        fc.append(f"{prev}[{idx}:v]xfade=transition=fade:duration={fade:.2f}:offset={offset:.3f}[x{idx}]")
        prev = f"[x{idx}]"
    inputs = [arg for path in prepped for arg in ("-i", path)]
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        *inputs, "-filter_complex", ";".join(fc), "-map", prev,
        "-t", f"{float(CLOCK['duration']) + 0.2:.3f}",
        "-r", str(FPS),
        "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
        master_bg
    ], check=True)
    print(f"OK -> Pista maestra lista: {master_bg} ({get_duration(master_bg):.2f}s)", flush=True)

if __name__ == "__main__":
    main()
