import json
import os
import subprocess

ASPECT = os.environ.get("ASPECT", "9x16")

def has_nvenc() -> bool:
    try:
        out = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], stderr=subprocess.DEVNULL).decode()
        return "h264_nvenc" in out
    except Exception:
        return False

def main():
    with open("clock.json", "r", encoding="utf-8") as f:
        clock = json.load(f)

    fps = int(clock["fps"])
    out_mp4 = f"mad_trout_lab_ep01_cinema_v2_{ASPECT}_en.mp4"
    preview_mp4 = f"build/preview_mobile_v2_{ASPECT}.mp4"

    # Subtítulos ya fueron renderizados con nitidez total en Pillow (sin libass), así que FFmpeg solo mezcla audio + video!
    fc = "[1:a]volume=1.18[vo];[2:a]volume=0.88[fx];[vo][fx]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"

    def run_encode(use_nvenc: bool):
        vcodec = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19"] if use_nvenc else ["-c:v", "libx264", "-crf", "18", "-preset", "fast"]
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-framerate", str(fps),
            "-i", f"build/v2_frames_{ASPECT}/frame_%05d.png",
            "-i", "build/voice.wav",
            "-i", "build/sfx.wav",
            "-filter_complex", fc,
            "-map", "0:v", "-map", "[a]",
            *vcodec, "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            out_mp4
        ], check=True)

    use_gpu_enc = has_nvenc()
    print(f"Compilando MP4 HD ({'GPU NVENC' if use_gpu_enc else 'CPU libx264'})...", flush=True)
    try:
        run_encode(use_gpu_enc)
    except subprocess.CalledProcessError:
        if use_gpu_enc:
            print("NVENC no disponible en este runtime, cambiando a libx264...", flush=True)
            run_encode(False)
        else:
            raise

    scale_expr = "480:-2" if ASPECT == "9x16" else "854:-2"
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", out_mp4,
        "-vf", f"scale={scale_expr}",
        "-c:v", "libx264", "-crf", "26", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        preview_mp4
    ], check=True)

    if os.path.exists("build/voice_es.wav"):
        out_es_audio = "mad_trout_lab_ep01_cinema_v2_audio_es.m4a"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", "build/voice_es.wav",
            "-i", "build/sfx.wav",
            "-filter_complex", "[0:a]volume=1.18[vo];[1:a]volume=0.88[fx];[vo][fx]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "192k",
            out_es_audio
        ], check=True)
        print(f"OK -> Pista de audio ES para YouTube Multi-language Audio: {out_es_audio}", flush=True)

    sz_mb = os.path.getsize(out_mp4) / (1024 * 1024)
    print(f"OK -> Video HD 3-planos listo: {out_mp4} ({sz_mb:.1f} MB)", flush=True)

if __name__ == "__main__":
    main()
