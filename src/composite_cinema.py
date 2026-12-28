import argparse
from concurrent.futures import ProcessPoolExecutor
import glob
import json
import math
import os
import shutil
import subprocess
import textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=["check", "full"], default="check")
parser.add_argument("--aspect", choices=["9x16", "16x9"], default=os.environ.get("ASPECT", "9x16"))
args = parser.parse_args()

with open("clock.json", "r", encoding="utf-8") as f:
    CLOCK = json.load(f)

EV = CLOCK["events"]
SHOTS = CLOCK["shots"]
BEATS = CLOCK["beats"]
FPS = int(CLOCK["fps"])
DURATION = float(CLOCK["duration"])
TOTAL_FRAMES = int(round(DURATION * FPS))
MASTER_BG = f"build/master_bg_v2_{args.aspect}.mp4"

BURN_SUBS = os.environ.get("BURN_SUBS", "none")  # "none" (subtítulos aparte en .srt), "en" o "es"
# Equipo / futuros auspicios: vacío = se omite; con texto aparece solo en el cierre de marca
ROD_PLACEMENT = os.environ.get("ROD_PLACEMENT", "")
# Lema bajo la firma MAD TROUT LAB en el cierre
CLOSING_LINE = os.environ.get("CLOSING_LINE", "KEEP RIVERS FREE")

WHITE = (246, 249, 250)
RED = (255, 112, 92)
CYAN = (125, 218, 248)
GREEN = (108, 232, 184)
GOLD = (248, 216, 124)

def clamp(x, a, b):
    return max(a, min(b, x))

def lerp(a, b, k):
    return a + (b - a) * k

def smoothstep(e0, e1, x):
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    k = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return k * k * (3.0 - 2.0 * k)

def load_font(size: int, weight: str = "regular"):
    size = max(10, int(round(size)))
    pools = {
        "light": [
            "/usr/share/fonts/truetype/lato/Lato-Light.ttf",
            "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Light.ttf",
            "/usr/share/fonts/truetype/inter/Inter-Light.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
        "regular": [
            "/usr/share/fonts/truetype/lato/Lato-Regular.ttf",
            "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Regular.ttf",
            "/usr/share/fonts/truetype/inter/Inter-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
        "medium": [
            "/usr/share/fonts/truetype/lato/Lato-Medium.ttf",
            "/usr/share/fonts/truetype/lato/Lato-Semibold.ttf",
            "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf",
            "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "bold": [
            "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
            "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Bold.ttf",
            "/usr/share/fonts/truetype/inter/Inter-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
    }
    for path in pools.get(weight, pools["regular"]):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def measure_tracked(draw: ImageDraw.ImageDraw, text: str, font, tracking: int):
    widths, max_h = [], 0
    for ch in text:
        bb = draw.textbbox((0, 0), ch, font=font)
        w_ch = bb[2] - bb[0] if ch != " " else int(font.size * 0.40)
        h_ch = bb[3] - bb[1]
        widths.append(w_ch)
        if h_ch > max_h:
            max_h = h_ch
    return sum(widths) + tracking * max(0, len(text) - 1), max_h

def draw_tracked_text(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, font, tracking: int, fill, shadow_alpha: int = 0):
    cx = x
    for ch in text:
        bb = draw.textbbox((0, 0), ch, font=font)
        w_ch = bb[2] - bb[0] if ch != " " else int(font.size * 0.40)
        if ch != " ":
            if shadow_alpha > 0:
                draw.text((cx + 1, y + 2), ch, font=font, fill=(3, 8, 10, shadow_alpha))
            draw.text((cx, y), ch, font=font, fill=fill)
        cx += w_ch + tracking

def apply_cinema_scrim(base_rgba: Image.Image) -> Image.Image:
    w, h = base_rgba.size
    grad = np.zeros((h, 1, 4), dtype=np.uint8)
    ys = np.linspace(0.0, 1.0, h)
    top_a = np.clip((0.34 - ys) / 0.34, 0.0, 1.0) ** 1.2 * 175.0
    bot_a = np.clip((ys - 0.74) / 0.26, 0.0, 1.0) ** 1.5 * 165.0
    grad[:, 0, 0] = 4
    grad[:, 0, 1] = 10
    grad[:, 0, 2] = 13
    grad[:, 0, 3] = np.clip(top_a + bot_a, 0, 255).astype(np.uint8)
    scrim = Image.fromarray(np.repeat(grad, w, axis=1), mode="RGBA")
    return Image.alpha_composite(base_rgba, scrim)

def draw_brand_mark(overlay: Image.Image, w: int, h: int, t: float, is_vertical: bool, s: float):
    # En el cierre cede el lugar a la firma grande
    alpha = smoothstep(0.15, 0.85, t) * (1.0 - smoothstep(EV["closing_start"] - 0.25, EV["closing_start"], t))
    if alpha <= 0.02:
        return
    draw = ImageDraw.Draw(overlay, "RGBA")
    brand = "MAD TROUT LAB"
    font = load_font((18 if is_vertical else 17) * s, weight="regular")
    tracking = max(3, int(round((7 if is_vertical else 6) * s)))
    tw, th = measure_tracked(draw, brand, font, tracking)

    txt_col = (244, 248, 249, int(218 * alpha))
    line_col = (228, 200, 132, int(175 * alpha))
    shadow_a = int(125 * alpha)

    if is_vertical:
        cx = w // 2
        y = int(h * 0.056)
        x0 = cx - tw // 2
        draw_tracked_text(draw, x0, y, brand, font, tracking, txt_col, shadow_alpha=shadow_a)
        cy_line = y + th // 2 + max(1, int(round(2 * s)))
        gap = int(round(18 * s))
        rule_len = int(round(44 * s))
        draw.line([(x0 - gap - rule_len, cy_line), (x0 - gap, cy_line)], fill=line_col, width=1)
        draw.line([(x0 + tw + gap, cy_line), (x0 + tw + gap + rule_len, cy_line)], fill=line_col, width=1)
    else:
        x0 = int(round(56 * s))
        y = int(round(42 * s))
        draw.rectangle([x0, y + 2, x0 + max(2, int(round(2 * s))), y + th + 2], fill=line_col)
        draw_tracked_text(draw, x0 + int(round(14 * s)), y, brand, font, tracking, txt_col, shadow_alpha=shadow_a)

def draw_cinematic_subtitles(base_rgba: Image.Image, t: float, is_vertical: bool, s: float) -> Image.Image:
    """Subtítulos elegantes y minimalistas estilo BBC Earth / Netflix (sin bugs de libass)."""
    if BURN_SUBS not in ("en", "es"):
        return base_rgba

    active_text = None
    alpha = 0.0
    for b in BEATS.values():
        if b["start"] <= t <= b["end"]:
            active_text = b[BURN_SUBS]
            a_in = smoothstep(b["start"], b["start"] + 0.16, t)
            a_out = 1.0 - smoothstep(b["end"] - 0.18, b["end"], t)
            alpha = min(a_in, a_out)
            break

    if not active_text or alpha <= 0.02:
        return base_rgba

    w, h = base_rgba.size
    font = load_font((31 if is_vertical else 28) * s, weight="regular")
    max_chars = 36 if is_vertical else 60
    lines = textwrap.wrap(active_text, width=max_chars)
    # Limitar a máximo 3 líneas finas para que jamás invada el centro
    if len(lines) > 3:
        lines = textwrap.wrap(active_text, width=max_chars + 10)

    sh_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    txt_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sh_layer, "RGBA")
    tdraw = ImageDraw.Draw(txt_layer, "RGBA")

    line_h = int(round(font.size * 1.38))
    total_h = line_h * len(lines)
    # Zona segura inferior elegante (~84% en 9:16, ~88% en 16:9)
    y_start = int(h * (0.855 if is_vertical else 0.885)) - total_h // 2

    # Sutil banda de respaldo translúcida solo detrás de las líneas (acabado limpio y legible)
    max_lw = 0
    lwidths = []
    for ln in lines:
        bb = tdraw.textbbox((0, 0), ln, font=font)
        lw = bb[2] - bb[0]
        lwidths.append(lw)
        max_lw = max(max_lw, lw)

    pad_x = int(round(24 * s))
    pad_y = int(round(12 * s))
    bx0 = w // 2 - max_lw // 2 - pad_x
    bx1 = w // 2 + max_lw // 2 + pad_x
    by0 = y_start - pad_y
    by1 = y_start + total_h + pad_y - int(round(6 * s))
    sdraw.rounded_rectangle([bx0, by0, bx1, by1], radius=int(round(10 * s)), fill=(5, 11, 14, int(115 * alpha)))

    for idx, (ln, lw) in enumerate(zip(lines, lwidths)):
        tx = w // 2 - lw // 2
        ty = y_start + idx * line_h
        sdraw.text((tx, ty + 2), ln, font=font, fill=(2, 6, 8, int(210 * alpha)))
        tdraw.text((tx, ty), ln, font=font, fill=(246, 249, 250, int(244 * alpha)))

    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=max(1.5, 2.8 * s)))
    out = Image.alpha_composite(base_rgba, sh_layer)
    return Image.alpha_composite(out, txt_layer)

# ==============================================================
# GEOMETRÍA DEL RÍO (coordenadas u, v normalizadas sobre el cauce)
# ==============================================================
# El agua baja en diagonal, de arriba-izquierda a abajo-derecha. El remanso queda bajo la roca de la orilla.
FAST_LANES = [
    [(0.03, 0.43), (0.20, 0.53), (0.38, 0.65), (0.56, 0.79)],
    [(0.17, 0.38), (0.31, 0.48), (0.46, 0.60), (0.63, 0.74)],
]
SLOW_LANES = [
    [(0.58, 0.41), (0.63, 0.48), (0.70, 0.56), (0.79, 0.64)],
    [(0.71, 0.40), (0.76, 0.46), (0.83, 0.53), (0.91, 0.60)],
]
ROD_BASE, ROD_TIP = (-0.06, 0.90), (0.16, 0.70)
FLY_LAND = (0.64, 0.43)               # donde se posa: agua lenta, bajo la roca
FLY_SKATE_CTRL, FLY_SKATE = (0.63, 0.53), (0.53, 0.60)  # remolcada por la panza
FLY_DRIFT = (0.745, 0.565)            # fin de la deriva libre, dentro del refugio
BELLY_DOWN = (0.19, 0.150)            # sentido de la corriente rápida
FAST_SPEED = 0.26                     # anchos de cuadro por segundo; la lenta es la de la deriva libre
_drift_t = EV["underwater_cut"] - EV["dead_drift_start"]

def catmull(points, n=24):
    """Curva suave que pasa por todos los puntos."""
    p = [points[0], *points, points[-1]]
    out = []
    for i in range(1, len(p) - 2):
        for k in range(n):
            x = k / n
            out.append(tuple(0.5 * (2 * p[i][c] + (p[i+1][c] - p[i-1][c]) * x
                                    + (2 * p[i-1][c] - 5 * p[i][c] + 4 * p[i+1][c] - p[i+2][c]) * x * x
                                    + (3 * p[i][c] - p[i-1][c] - 3 * p[i+1][c] + p[i+2][c]) * x ** 3) for c in (0, 1)))
    out.append(points[-1])
    return out

def mix_rgb(a, b, k):
    return tuple(int(round(lerp(a[i], b[i], k))) for i in range(3))

def quad(p0, p1, p2, k):
    return tuple((1 - k) ** 2 * p0[c] + 2 * (1 - k) * k * p1[c] + k * k * p2[c] for c in (0, 1))

def action_state(t: float) -> dict:
    """Estado físico de la escena en t: mosca, panza (+ corriente abajo / - aguas arriba) y color de línea."""
    st = {"fly": FLY_LAND, "bow": 0.0, "vis": 1.0, "cast": 1.0, "wake": 0.0, "rgb": GOLD, "flick": 0.0}
    if t < EV["rewind_start"]:
        # Gancho: la mosca ya va patinando (con un leve temblor de viento)
        k = lerp(0.30, 1.0, t / EV["rewind_start"])
        u, v = quad(FLY_LAND, FLY_SKATE_CTRL, FLY_SKATE, k)
        st.update(fly=(u + 0.0022 * math.sin(t * 11.0), v + 0.0012 * math.sin(t * 17.0)), bow=1.0, wake=1.0, rgb=RED)
    elif t < EV["rewind_end"]:
        # Rebobinado: deslizamiento, panza y lance ocurren al revés
        r = (t - EV["rewind_start"]) / (EV["rewind_end"] - EV["rewind_start"])
        k = 1.0 - smoothstep(0.0, 0.50, r)
        st.update(fly=quad(FLY_LAND, FLY_SKATE_CTRL, FLY_SKATE, k), bow=1.0 - smoothstep(0.10, 0.65, r),
                  wake=k, rgb=mix_rgb(GOLD, RED, k), cast=1.0 - smoothstep(0.65, 1.0, r))
    elif t < EV["bow_start"]:
        st.update(cast=smoothstep(EV["cast1_start"], EV["fly_drop1"], t))
    elif t < EV["skate_start"]:
        # La línea se curva y la mosca todavía no se mueve
        st.update(bow=smoothstep(EV["bow_start"], EV["bow_end"], t))
    elif t < EV["cast2_start"]:
        raw = clamp((t - EV["skate_start"]) / (EV["skate_end"] - EV["skate_start"]), 0.0, 1.0)
        k = raw ** 1.5
        hot = smoothstep(0.0, 0.18, raw)
        st.update(fly=quad(FLY_LAND, FLY_SKATE_CTRL, FLY_SKATE, k), bow=1.0, wake=smoothstep(0.08, 0.30, raw),
                  rgb=mix_rgb(GOLD, RED, hot), vis=1.0 - smoothstep(EV["cast2_start"] - 0.28, EV["cast2_start"], t))
    elif t < EV["dead_drift_start"]:
        m = smoothstep(EV["mend_start"], EV["mend_peak"], t)
        st.update(cast=smoothstep(EV["cast2_start"], EV["fly_drop2"], t),
                  # la corriente alcanza a insinuar una panza justo antes de corregir
                  bow=lerp(0.16 * smoothstep(EV["fly_drop2"], EV["mend_start"], t), -0.80, m),
                  flick=math.sin(math.pi * clamp((t - EV["mend_start"]) / (EV["mend_peak"] - EV["mend_start"]), 0, 1)))
    else:
        k = clamp((t - EV["dead_drift_start"]) / _drift_t, 0.0, 1.0)
        st.update(fly=(lerp(FLY_LAND[0], FLY_DRIFT[0], k), lerp(FLY_LAND[1], FLY_DRIFT[1], k)),
                  bow=lerp(-0.80, -0.12, k), rgb=mix_rgb(GOLD, GREEN, smoothstep(0.0, 0.10, k)))
    return st

def camera(t: float):
    """(zoom, u, v) del centro de cámara. Acercamiento al inicio y plano abierto tras el rebobinado."""
    wide = (1.0, 0.5, 0.5)
    hook = (2.0, 0.575, 0.535)
    drag = (1.22, 0.45, 0.56)
    drift = (1.38, 0.62, 0.50)
    keys = [
        (EV["rewind_start"] + 0.10, hook), (EV["rewind_end"], wide),
        (EV["skate_start"] - 0.3, wide), (EV["skate_start"] + 1.6, drag),
        (EV["cast2_start"] - 0.2, drag), (EV["cast2_start"] + 0.4, wide),
        (EV["dead_drift_start"] - 0.3, wide), (EV["dead_drift_start"] + 1.8, drift),
    ]
    cam = keys[0][1]
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t >= t0:
            k = smoothstep(t0, t1, t)
            cam = tuple(lerp(a[i], b[i], k) for i in range(3))
    z, cu, cv = cam
    half = 0.5 / z
    return z, clamp(cu, half, 1 - half), clamp(cv, half, 1 - half)

def draw_flow_arrows(draw, P, lane, t, speed, length, spacing, rgb, alpha, width):
    """Flechas curvas que viajan con el agua: largo y velocidad proporcionales a la corriente."""
    if alpha <= 0.02:
        return
    pts = catmull(lane)
    ratio = P.aspect                       # v se mide en altos: se pasa a anchos para medir largo real
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], (b[1] - a[1]) * ratio))
    total = cum[-1]
    us, vs = [p[0] for p in pts], [p[1] for p in pts]
    at = lambda d: P.xy((float(np.interp(d, cum, us)), float(np.interp(d, cum, vs))))
    d = (t * speed) % spacing
    while d + length <= total:
        edge = math.sin(math.pi * (d + length / 2) / total) ** 0.6
        a = int(235 * alpha * edge)
        body = [at(d + length * k / 10) for k in range(11)]
        draw.line([(x + 2 * P.s, y + 3 * P.s) for x, y in body], fill=(2, 10, 14, a // 2), width=int(width * 1.5), joint="curve")
        draw.line(body, fill=(*rgb, a), width=int(width), joint="curve")
        draw_head(draw, body[-2], body[-1], width * 2.3, (*rgb, a))
        d += spacing

def draw_head(draw, p0, p1, size, fill):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    n = math.hypot(dx, dy) + 1e-6
    ux, uy = dx / n, dy / n
    draw.polygon([(p1[0] + ux * size * 1.5, p1[1] + uy * size * 1.5),
                  (p1[0] - uy * size, p1[1] + ux * size), (p1[0] + uy * size, p1[1] - ux * size)], fill=fill)

def draw_wake(draw, gdraw, x, y, heading, size, alpha):
    """Estela en V: se abre por detrás de la mosca, en sentido contrario a su movimiento."""
    if alpha <= 0.02:
        return
    back = heading + math.pi
    half = 0.44
    # Dos brazos que nacen junto a la mosca y se afinan hacia atrás
    for side in (-1, 1):
        pts = []
        for k in range(17):
            q = 0.14 + 0.86 * k / 16
            ang = back + side * half * (1.0 - 0.12 * q)
            pts.append((x + math.cos(ang) * size * q, y + math.sin(ang) * size * q))
        for k in range(16):
            fade = 1.0 - k / 16
            gdraw.line([pts[k], pts[k + 1]], fill=(*RED, int(130 * alpha * fade)), width=max(2, int(size * (0.03 + 0.06 * fade))))
            draw.line([pts[k], pts[k + 1]], fill=(255, 240, 234, int(245 * alpha * fade ** 0.7)), width=max(2, int(size * (0.012 + 0.030 * fade))))

def draw_dry_fly(draw, gdraw, x, y, r, ang, alpha):
    """Parachute Adams vista desde arriba: hackle radial, poste blanco, cuerpo gris y cola."""
    if alpha <= 0.02:
        return
    a = lambda v: int(v * alpha)
    ux, uy = math.cos(ang), math.sin(ang)
    gdraw.ellipse([x - r * 1.5, y - r * 1.5, x + r * 1.5, y + r * 1.5], fill=(3, 10, 13, a(90)))
    for off in (-0.22, 0.0, 0.22):
        c, q = math.cos(ang + math.pi + off), math.sin(ang + math.pi + off)
        draw.line([(x - ux * r * 0.7, y - uy * r * 0.7), (x + c * r * 2.2, y + q * r * 2.2)], fill=(150, 116, 78, a(235)), width=max(2, int(r * 0.09)))
    draw.line([(x + ux * r * 0.7, y + uy * r * 0.7), (x - ux * r * 1.25, y - uy * r * 1.25)], fill=(98, 98, 94, a(255)), width=max(3, int(r * 0.46)), joint="curve")
    for k in range(30):
        th = k * math.tau / 30
        rr = r * (1.0 + 0.13 * math.sin(k * 2.7))
        col = (196, 164, 120) if k % 3 else (238, 228, 208)
        draw.line([(x, y), (x + math.cos(th) * rr, y + math.sin(th) * rr)], fill=(*col, a(215)), width=max(2, int(r * 0.075)))
    pr = r * 0.40
    draw.ellipse([x - pr, y - pr, x + pr, y + pr], fill=(252, 251, 244, a(255)), outline=(120, 104, 84, a(200)), width=max(1, int(r * 0.06)))

def draw_bubble(draw, gdraw, x, y, r, alpha):
    if alpha <= 0.02:
        return
    a = lambda v: int(v * alpha)
    gdraw.ellipse([x - r * 1.3, y - r * 1.3, x + r * 1.3, y + r * 1.3], fill=(190, 240, 230, a(70)))
    draw.ellipse([x - r, y - r, x + r, y + r], fill=(205, 238, 236, a(70)), outline=(240, 252, 252, a(240)), width=max(2, int(r * 0.13)))
    draw.arc([x - r * 0.66, y - r * 0.66, x + r * 0.66, y + r * 0.66], 190, 275, fill=(255, 255, 255, a(250)), width=max(2, int(r * 0.17)))

def draw_big_text(overlay, lines, w, h, is_vertical, s):
    """El único texto grande del momento. lines = [(texto, rgb, alfa)]."""
    if not any(a > 0.02 for _, _, a in lines):
        return overlay
    size = 104 if is_vertical else 78
    probe = ImageDraw.Draw(overlay)
    max_w = w * (0.86 if is_vertical else 0.46)
    font = load_font(size * s, "bold")
    while max(probe.textlength(txt, font=font) for txt, _, _ in lines) > max_w and size > 50:
        size -= 2
        font = load_font(size * s, "bold")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d, sd = ImageDraw.Draw(layer), ImageDraw.Draw(shadow)
    y = h * (0.105 if is_vertical else 0.13)
    for txt, rgb, a in lines:
        x = (w - d.textlength(txt, font=font)) / 2 if is_vertical else 56 * s
        if a > 0.02:
            sd.text((x, y + 4 * s), txt, font=font, fill=(2, 8, 10, int(235 * a)), stroke_width=int(5 * s), stroke_fill=(2, 8, 10, int(200 * a)))
            d.text((x, y), txt, font=font, fill=(*rgb, int(255 * a)))
        y += size * s * 1.16
    shadow = shadow.filter(ImageFilter.GaussianBlur(9 * s))
    return Image.alpha_composite(Image.alpha_composite(overlay, shadow), layer)

def moment_text(t: float):
    """Un texto por momento; desaparece antes de que entre el siguiente."""
    def win(t0, t1):
        return smoothstep(t0, t0 + 0.22, t) * (1.0 - smoothstep(t1 - 0.22, t1, t))
    b = BEATS
    if t < EV["rewind_start"]:
        a = 1.0 - smoothstep(EV["rewind_start"] - 0.2, EV["rewind_start"], t)  # visible desde el cuadro 0
        return [("WHY IS IT", WHITE, a), ("SKATING?", RED, a)]
    if t < b["rewind_currents"]["finish"]:
        end = b["rewind_currents"]["finish"]
        return [("FAST HERE.", CYAN, win(EV["fast_cue"] - 0.15, end)), ("SLOW THERE.", GREEN, win(EV["slow_cue"] - 0.15, end))]
    if t < b["line_bows"]["finish"]:
        a = win(b["line_bows"]["begin"], b["line_bows"]["finish"])
        return [("FAST WATER", CYAN, a), ("BOWS THE LINE", WHITE, a)]
    if t < b["drag"]["finish"]:
        a = win(b["drag"]["begin"], b["drag"]["finish"])
        return [("THE LINE DRAGS", WHITE, a), ("THE FLY = DRAG", RED, a)]
    if t < b["mend"]["finish"]:
        a = win(b["mend"]["begin"], b["mend"]["finish"])
        return [("MEND EARLY:", GOLD, a), ("MOVE THE LINE,", WHITE, a), ("NOT THE FLY", WHITE, a)]
    if t < b["dead_drift"]["finish"]:
        a = win(b["dead_drift"]["begin"], b["dead_drift"]["finish"])
        return [("SAME SPEED AS", WHITE, a), ("THE WATER =", WHITE, a), ("DEAD DRIFT", GREEN, a)]
    return [("TAKE.", GOLD, win(EV["trout_take"] - 0.10, DURATION + 1.0))]

def draw_closing_brand(overlay, w, h, t, s, is_vertical):
    a = smoothstep(EV["closing_start"], EV["closing_start"] + 0.45, t)
    if a <= 0.02:
        return
    d = ImageDraw.Draw(overlay, "RGBA")
    font = load_font(46 * s, "regular")
    tracking = int(round(15 * s))
    tw, th = measure_tracked(d, "MAD TROUT LAB", font, tracking)
    y = int(h * (0.62 if is_vertical else 0.80))
    x0 = (w - tw) // 2
    draw_tracked_text(d, x0, y, "MAD TROUT LAB", font, tracking, (244, 248, 249, int(235 * a)), shadow_alpha=int(170 * a))
    rule = int(150 * s)
    for ry in (y - int(30 * s), y + int(84 * s)):
        d.line([(w // 2 - rule, ry), (w // 2 + rule, ry)], fill=(232, 206, 140, int(200 * a)), width=max(1, int(2 * s)))
    y2 = y + int(108 * s)
    if CLOSING_LINE:
        f1, tr1 = load_font(34 * s, "bold"), int(round(7 * s))
        lw, _ = measure_tracked(d, CLOSING_LINE, f1, tr1)
        draw_tracked_text(d, (w - lw) // 2, y2, CLOSING_LINE, f1, tr1, (232, 206, 140, int(245 * a)), shadow_alpha=int(170 * a))
        y2 += int(62 * s)
    if ROD_PLACEMENT:
        f2 = load_font(30 * s, "regular")
        d.text(((w - d.textlength(ROD_PLACEMENT, font=f2)) / 2, y2), ROD_PLACEMENT, font=f2, fill=(232, 206, 140, int(225 * a)))

def draw_realistic_fly_rod(crisp_draw: ImageDraw.ImageDraw, glow_draw: ImageDraw.ImageDraw, base_pt, tip_pt, alpha: float, s: float):
    """Caña de mosca de gama alta (blank grafito oliva-carbón, anillas metálicas y ligaduras doradas)."""
    if alpha <= 0.02:
        return
    x0, y0 = base_pt
    x1, y1 = tip_pt
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) + 1e-6
    # Vector perpendicular normalizado
    nx, ny = -dy / length, dx / length

    # 1. Sombra suave proyectada hacia abajo-derecha
    sh_off = 9.0 * s
    glow_draw.line([(x0 + sh_off, y0 + sh_off), (x1 + sh_off, y1 + sh_off)], fill=(3, 9, 12, int(145 * alpha)), width=max(4, int(round(12 * s))))

    # 2. Blank conificado de alto módulo (polígono real: más grueso en base, fino en puntera)
    w_base = 7.2 * s
    w_tip = 2.2 * s
    blank_poly = [
        (x0 + nx * w_base, y0 + ny * w_base),
        (x1 + nx * w_tip,  y1 + ny * w_tip),
        (x1 - nx * w_tip,  y1 - ny * w_tip),
        (x0 - nx * w_base, y0 - ny * w_base),
    ]
    # Grafito oscuro oliva-antracita (estética Sage R8 / Scott)
    crisp_draw.polygon(blank_poly, fill=(32, 42, 38, int(248 * alpha)))

    # Borde inferior sombreado del tubo cilíndrico
    crisp_draw.line([(x0 - nx * w_base * 0.65, y0 - ny * w_base * 0.65), (x1 - nx * w_tip * 0.65, y1 - ny * w_tip * 0.65)],
                    fill=(12, 16, 15, int(225 * alpha)), width=max(1, int(round(2.5 * s))))
    # Brillo especular satinado a lo largo del lomo de grafito
    crisp_draw.line([(x0 + nx * w_base * 0.45, y0 + ny * w_base * 0.45), (x1 + nx * w_tip * 0.45, y1 + ny * w_tip * 0.45)],
                    fill=(196, 208, 200, int(215 * alpha)), width=max(1, int(round(2.4 * s))))

    # 3. Ligaduras de hilo + filete dorado + anillas metálicas (snake guides & tip-top)
    guide_positions = [0.22, 0.50, 0.76, 0.99]
    for gpos in guide_positions:
        gx = lerp(x0, x1, gpos)
        gy = lerp(y0, y1, gpos)
        gw = lerp(w_base, w_tip, gpos) * 1.15
        # Ligadura oscura de hilo
        wrap_l = (9.0 if gpos < 0.9 else 6.0) * s
        ux, uy = dx / length, dy / length
        wpoly = [
            (gx - ux * wrap_l + nx * gw, gy - uy * wrap_l + ny * gw),
            (gx + ux * wrap_l + nx * gw, gy + uy * wrap_l + ny * gw),
            (gx + ux * wrap_l - nx * gw, gy + uy * wrap_l - ny * gw),
            (gx - ux * wrap_l - nx * gw, gy - uy * wrap_l - ny * gw),
        ]
        crisp_draw.polygon(wpoly, fill=(24, 54, 44, int(245 * alpha)))
        # Trim metálico dorado fino (detalle de gama alta)
        crisp_draw.line([
            (gx - ux * wrap_l + nx * gw, gy - uy * wrap_l + ny * gw),
            (gx - ux * wrap_l - nx * gw, gy - uy * wrap_l - ny * gw),
        ], fill=(224, 192, 114, int(235 * alpha)), width=max(1, int(round(1.6 * s))))

        # Aro de anilla de titanio saliendo hacia el lado superior del blank
        gr = (5.8 if gpos < 0.9 else 4.2) * s
        rx_c = gx + nx * (gw + gr * 0.75)
        ry_c = gy + ny * (gw + gr * 0.75)
        crisp_draw.ellipse([rx_c - gr, ry_c - gr, rx_c + gr, ry_c + gr], outline=(215, 224, 228, int(225 * alpha)), width=max(1, int(round(1.8 * s))))

def draw_cubic_bezier(pts_n, p0, p1, p2, p3):
    pts = []
    for i in range(pts_n):
        u = i / (pts_n - 1)
        omt = 1.0 - u
        x = (omt**3)*p0[0] + 3*(omt**2)*u*p1[0] + 3*omt*(u**2)*p2[0] + (u**3)*p3[0]
        y = (omt**3)*p0[1] + 3*(omt**2)*u*p1[1] + 3*omt*(u**2)*p2[1] + (u**3)*p3[1]
        pts.append((x, y))
    return pts

class Projector:
    """Pasa de (u, v) del cauce a píxeles de la capa de trazos, con el encuadre de cámara aplicado."""
    def __init__(self, w, h, cam, ss):
        self.z, self.cu, self.cv = cam
        self.riv_l, self.riv_w = (0.0, 1.0) if h >= w else (0.14, 0.72)
        self.w, self.h, self.ss = w * ss, h * ss, ss
        self.s = min(w, h) / 1080.0 * ss * self.z ** 0.75   # los trazos crecen algo menos que el zoom
        self.aspect = h / (w * self.riv_w)

    def xy(self, p):
        x = self.riv_l + p[0] * self.riv_w
        return ((x - self.cu) * self.z + 0.5) * self.w, ((p[1] - self.cv) * self.z + 0.5) * self.h

def draw_river_scene(cdraw, gdraw, P, t, env):
    s = P.s
    # A. Corriente: flechas largas en el agua rápida, cortas junto a la roca
    after = lambda key, d=0.35: smoothstep(EV[key], EV[key] + d, t)
    calm = after("skate_start")
    fast_a = env * smoothstep(EV["fast_cue"] - 0.25, EV["fast_cue"] + 0.1, t) * lerp(1.0, 0.42, calm) * lerp(1.0, 0.45, after("cast2_start"))
    slow_a = env * smoothstep(EV["slow_cue"] - 0.25, EV["slow_cue"] + 0.1, t) * lerp(1.0, 0.45, after("bow_start")) * lerp(1.0, 0.0, after("dead_drift_start"))
    slow_speed = math.hypot(FLY_DRIFT[0] - FLY_LAND[0], (FLY_DRIFT[1] - FLY_LAND[1]) * P.aspect) / _drift_t
    for i, lane in enumerate(FAST_LANES):
        draw_flow_arrows(cdraw, P, lane, t + i * 0.55, FAST_SPEED, 0.215, 0.33, CYAN, fast_a, 8 * s)
    for i, lane in enumerate(SLOW_LANES):
        draw_flow_arrows(cdraw, P, lane, t + i * 1.1, slow_speed, 0.055, 0.15, GREEN, slow_a, 7 * s)

    # B. Caña, línea y mosca
    st = action_state(t)
    vis = st["vis"] * env
    flick = st["flick"]
    tip_uv = (ROD_TIP[0] - 0.035 * flick, ROD_TIP[1] - 0.045 * flick)
    tip = P.xy(tip_uv)
    draw_realistic_fly_rod(cdraw, gdraw, P.xy(ROD_BASE), tip, env, s * 1.8)

    k = st["cast"]
    fly_uv = tuple(lerp(tip_uv[c], st["fly"][c], k) for c in (0, 1))
    if k > 0.03:
        def line_uv(bow, lift=0.0):
            ctrl = []
            for q, wt in ((0.34, 1.0), (0.70, 0.88)):
                ctrl.append((lerp(tip_uv[0], fly_uv[0], q) + BELLY_DOWN[0] * bow * wt,
                             lerp(tip_uv[1], fly_uv[1], q) + BELLY_DOWN[1] * bow * wt - lift))
            return draw_cubic_bezier(72, tip_uv, ctrl[0], ctrl[1], fly_uv)

        # Durante el mend queda punteada la posición previa de la línea: se ve que solo se movió ella
        ghost = env * smoothstep(EV["mend_start"], EV["mend_start"] + 0.3, t) * (1.0 - smoothstep(EV["dead_drift_start"] - 0.3, EV["dead_drift_start"] + 0.2, t))
        if ghost > 0.02:
            g = [P.xy(p) for p in line_uv(0.16)][:52]
            for i in range(0, len(g) - 2, 4):
                cdraw.line(g[i:i + 3], fill=(*WHITE, int(150 * ghost)), width=int(3.5 * s))

        in_air = math.sin(math.pi * k) if k < 1.0 else 0.0
        pts = [P.xy(p) for p in line_uv(st["bow"], lift=0.10 * in_air + 0.02 * flick)]
        fly_line, leader = pts[:53], pts[52:]
        rgb, off = st["rgb"], 8 * s
        gdraw.line([(x + off, y + off) for x, y in fly_line], fill=(4, 10, 12, int(150 * vis)), width=int(11 * s), joint="curve")
        gdraw.line(fly_line, fill=(*rgb, int(120 * vis)), width=int(20 * s), joint="curve")
        cdraw.line(fly_line, fill=(*rgb, int(245 * vis)), width=int(7.5 * s), joint="curve")
        cdraw.line(leader, fill=(238, 246, 248, int(190 * vis)), width=max(2, int(2.6 * s)), joint="curve")

        # Flecha del mend: aguas arriba, desde la posición previa hacia la nueva
        arrow = env * math.sin(math.pi * clamp((t - EV["mend_start"]) / 2.2, 0.0, 1.0)) ** 0.6
        if arrow > 0.02:
            grow = smoothstep(EV["mend_start"], EV["mend_peak"], t)
            a0 = (0.415, 0.565)
            a1 = (a0[0] - 0.088 * grow, a0[1] - 0.069 * grow)
            p0, p1 = P.xy(a0), P.xy(a1)
            cdraw.line([p0, p1], fill=(*WHITE, int(240 * arrow)), width=int(9 * s))
            draw_head(cdraw, p0, p1 if grow > 0.05 else (p0[0] - 1, p0[1] - 1), 21 * s, (*WHITE, int(240 * arrow)))

    # C. Mosca, estela y burbuja compañera
    x, y = P.xy(fly_uv)
    if st["wake"] > 0.02:
        nxt = P.xy(FLY_SKATE)
        ctrl_xy, land_xy = P.xy(FLY_SKATE_CTRL), P.xy(FLY_LAND)
        # Rumbo = tangente de la trayectoria de patinado en el punto actual
        prog = min(range(51), key=lambda i: math.dist(P.xy(quad(FLY_LAND, FLY_SKATE_CTRL, FLY_SKATE, i / 50)), (x, y))) / 50
        tx = (1 - prog) * (ctrl_xy[0] - land_xy[0]) + prog * (nxt[0] - ctrl_xy[0])
        ty = (1 - prog) * (ctrl_xy[1] - land_xy[1]) + prog * (nxt[1] - ctrl_xy[1])
        draw_wake(cdraw, gdraw, x, y, math.atan2(ty, tx), 200 * s, st["wake"] * vis)
    if k > 0.03:
        draw_dry_fly(cdraw, gdraw, x, y, 23 * s, math.atan2(pts[-6][1] - y, pts[-6][0] - x), vis)

    # Anillos al posarse la mosca
    for key in ("fly_drop1", "fly_drop2"):
        q = (t - EV[key]) / 0.9
        if 0.0 < q < 1.0:
            for d in (0.0, 0.28):
                rr = (20 + 90 * max(0.0, q - d)) * s
                cdraw.ellipse([x - rr, y - rr * 0.8, x + rr, y + rr * 0.8], outline=(235, 248, 250, int(200 * (1 - q) * env)), width=int(3 * s))

    # La burbuja conserva la misma distancia a la mosca: ambas van a la velocidad del agua
    bub = env * smoothstep(EV["dead_drift_start"] - 0.25, EV["dead_drift_start"] + 0.3, t)
    for du, dv, r in ((0.082, -0.012, 17), (0.112, 0.006, 9), (0.098, -0.034, 7)):
        bx, by = P.xy((fly_uv[0] + du, fly_uv[1] + dv))
        draw_bubble(cdraw, gdraw, bx, by + 2 * s * math.sin(t * 2.2 + du * 60), r * s, bub)

def draw_rewind_glyph(draw, w, h, t, s):
    a = smoothstep(EV["rewind_start"], EV["rewind_start"] + 0.12, t) * (1.0 - smoothstep(EV["rewind_end"] - 0.15, EV["rewind_end"] + 0.1, t))
    if a <= 0.02:
        return
    cx, cy, r = w / 2, h * 0.175, 52 * s
    for dx in (-0.95, 0.75):
        x = cx + dx * r
        draw.polygon([(x - r * 0.8, cy), (x + r * 0.8, cy - r), (x + r * 0.8, cy + r)], fill=(*WHITE, int(235 * a)))

def bg_time(t: float) -> float:
    """Durante el rebobinado el agua corre hacia atrás (2x)."""
    if EV["rewind_start"] <= t < EV["rewind_end"]:
        return max(0.0, EV["rewind_start"] - 2.0 * (t - EV["rewind_start"]))
    return t

def composite_frame(job):
    in_path, out_path, t = job
    base = Image.open(in_path).convert("RGB")
    w, h = base.size
    is_v = h >= w
    s = min(w, h) / 1080.0
    cut_t = EV["underwater_cut"]

    # Encuadre: solo el río se mueve; en el subacuático, un acercamiento lento a la trucha
    if t < cut_t:
        cam = camera(t)
    else:
        z = lerp(1.0, 1.16, smoothstep(cut_t, DURATION, t))
        cam = (z, clamp(0.45, 0.5 / z, 1 - 0.5 / z), clamp(0.40, 0.5 / z, 1 - 0.5 / z))
    z, cu, cv = cam
    if z > 1.001:
        box = ((cu - 0.5 / z) * w, (cv - 0.5 / z) * h, (cu + 0.5 / z) * w, (cv + 0.5 / z) * h)
        base = base.resize((w, h), Image.BICUBIC, box=box)
    out_img = apply_cinema_scrim(base.convert("RGBA"))

    env = 1.0 - smoothstep(cut_t - 0.30, cut_t + 0.05, t)
    if env > 0.02:
        ss = 2  # supermuestreo: líneas y flechas sin dientes de sierra
        glow = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
        crisp = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
        draw_river_scene(ImageDraw.Draw(crisp, "RGBA"), ImageDraw.Draw(glow, "RGBA"), Projector(w, h, cam, ss), t, env)
        glow = glow.reduce(ss).filter(ImageFilter.GaussianBlur(radius=max(2.2, 5.0 * s)))
        out_img = Image.alpha_composite(Image.alpha_composite(out_img, glow), crisp.reduce(ss))

    ui = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_brand_mark(ui, w, h, t, is_v, s)
    draw_rewind_glyph(ImageDraw.Draw(ui, "RGBA"), w, h, t, s)
    draw_closing_brand(ui, w, h, t, s, is_v)
    ui = draw_big_text(ui, moment_text(t), w, h, is_v, s)
    out_img = Image.alpha_composite(out_img, ui)
    out_img = draw_cinematic_subtitles(out_img, t, is_v, s)

    out_img.convert("RGB").save(out_path, compress_level=1)
    return out_path

if __name__ == "__main__":
    if not os.path.exists(MASTER_BG):
        raise FileNotFoundError(f"Falta {MASTER_BG}. Ejecuta primero prepare_shots.py.")

    if args.mode == "check":
        os.makedirs("build/preview_bg_v2", exist_ok=True)
        os.makedirs("build/preview_v2", exist_ok=True)
        for old in glob.glob(f"build/preview_v2/*_{args.aspect}.png"):
            os.remove(old)  # fotogramas de un check anterior: la celda del notebook los mostraría mezclados
        keyframes = [
            ("01_skating_hook", EV["rewind_start"] * 0.60),
            ("02_rewind", lerp(EV["rewind_start"], EV["rewind_end"], 0.45)),
            ("03_fast_slow", BEATS["rewind_currents"]["finish"] - 0.45),
            ("04_line_bows", EV["bow_end"] - 0.35),
            ("05_drag", EV["skate_end"] - 0.45),
            ("06_mend", EV["mend_peak"] - 0.10),
            ("07_dead_drift", EV["dead_drift_start"] + 3.0),
            ("08_take", EV["trout_take"] + 0.20),
            ("09_closing", DURATION - 0.40),
        ]
        jobs = []
        for name, ts in keyframes:
            ts = clamp(ts, 0.0, DURATION - 0.2)
            raw_f = f"build/preview_bg_v2/{name}_{args.aspect}.png"
            out_f = f"build/preview_v2/{name}_{args.aspect}.png"
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", f"{bg_time(ts):.3f}", "-i", MASTER_BG, "-frames:v", "1", raw_f
            ], check=True)
            jobs.append((raw_f, out_f, ts))
        with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
            for (_, _, ts), out_f in zip(jobs, ex.map(composite_frame, jobs)):
                print(f"[CHECK v2] {out_f} (t={ts:.2f}s)", flush=True)
    else:
        bg_dir = f"build/v2_bg_frames_{args.aspect}"
        out_dir = f"build/v2_frames_{args.aspect}"
        for d in (bg_dir, out_dir):
            if os.path.exists(d):
                shutil.rmtree(d)
            os.makedirs(d, exist_ok=True)

        print(f"[FULL v2] Extrayendo {TOTAL_FRAMES} cuadros de la pista maestra...", flush=True)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", MASTER_BG,
            "-vf", f"fps={FPS}",
            "-frames:v", str(TOTAL_FRAMES),
            "-start_number", "0",
            f"{bg_dir}/frame_%05d.png"
        ], check=True)

        files = sorted(glob.glob(f"{bg_dir}/frame_*.png"))
        jobs = []
        for idx, src in enumerate(files):
            t = idx / FPS
            bg = files[min(len(files) - 1, int(round(bg_time(t) * FPS)))]
            jobs.append((bg, os.path.join(out_dir, os.path.basename(src)), t))
        workers = min(8, max(2, os.cpu_count() or 2))
        print(f"[FULL v2] Componiendo {len(jobs)} frames en paralelo ({workers} hilos)...", flush=True)
        with ProcessPoolExecutor(max_workers=workers) as ex:
            list(ex.map(composite_frame, jobs))
        print(f"[FULL v2] OK -> {len(jobs)} frames listos en {out_dir}", flush=True)
