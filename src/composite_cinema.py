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

BURN_SUBS = os.environ.get("BURN_SUBS", "en")  # "en", "es", o "none"
# Datos de equipo / futuros auspicios (editables en Celda 1)
FLY_SPEC_TITLE = os.environ.get("FLY_SPEC_TITLE", "PARACHUTE ADAMS  #14")
FLY_SPEC_DETAIL = os.environ.get("FLY_SPEC_DETAIL", "5X NYLON (0.15 mm) · CLINCH KNOT")
ROD_PLACEMENT = os.environ.get("ROD_PLACEMENT", "9'0\" 5-WT · WF5F")
CAST_DISTANCE = os.environ.get("CAST_DISTANCE", "6.2 m")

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
    top_a = np.clip((0.20 - ys) / 0.20, 0.0, 1.0) ** 1.6 * 130.0
    bot_a = np.clip((ys - 0.74) / 0.26, 0.0, 1.0) ** 1.5 * 165.0
    grad[:, 0, 0] = 4
    grad[:, 0, 1] = 10
    grad[:, 0, 2] = 13
    grad[:, 0, 3] = np.clip(top_a + bot_a, 0, 255).astype(np.uint8)
    scrim = Image.fromarray(np.repeat(grad, w, axis=1), mode="RGBA")
    return Image.alpha_composite(base_rgba, scrim)

def draw_brand_mark(overlay: Image.Image, w: int, h: int, t: float, is_vertical: bool, s: float):
    alpha = smoothstep(0.15, 0.85, t) * (1.0 - 0.30 * smoothstep(DURATION - 0.5, DURATION, t))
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

def draw_editorial_callout(overlay: Image.Image, x: int, y: int, title: str, subtitle: str, accent_rgb, alpha: float, is_vertical: bool, s: float):
    if alpha <= 0.02:
        return
    draw = ImageDraw.Draw(overlay, "RGBA")
    f_title = load_font(40 * s, weight="bold")
    f_sub = load_font(30 * s, weight="regular")

    tb = draw.textbbox((0, 0), title, font=f_title)
    sb = draw.textbbox((0, 0), subtitle, font=f_sub)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]

    pad_x, pad_y = int(round(24 * s)), int(round(18 * s))
    gap = int(round(14 * s))
    box_w = max(tw, sw) + pad_x * 2 + int(round(14 * s))
    box_h = th + sh + pad_y * 2 + gap
    bx = int(x - box_w / 2)
    by = int(y - box_h / 2)

    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=max(6, int(round(8 * s))), fill=(6, 14, 18, int(138 * alpha)))
    bar_x = bx + int(round(12 * s))
    bar_pad = int(round(12 * s))
    draw.rectangle([bar_x, by + bar_pad, bar_x + max(3, int(round(3 * s))), by + box_h - bar_pad], fill=(*accent_rgb, int(240 * alpha)))
    tx = bx + int(round(28 * s))
    draw.text((tx, by + pad_y - tb[1]), title, font=f_title, fill=(246, 249, 250, int(246 * alpha)))
    draw.text((tx, by + pad_y + th + gap - sb[1]), subtitle, font=f_sub, fill=(212, 226, 230, int(218 * alpha)))

def draw_map_pin(draw: ImageDraw.ImageDraw, x: float, y: float, label: str, sublabel: str, accent_rgb, alpha: float, side: str, s: float, body: float = 1.0, behind=None):
    """Pin vectorial minimalista estilo mapa científico/documental (reemplaza emojis toscos)."""
    if alpha <= 0.02:
        return
    # Anillo de anclaje en la superficie del agua
    r0 = 11.0 * s
    draw.ellipse([x - r0, y - r0, x + r0, y + r0], outline=(*accent_rgb, int(190 * alpha)), width=max(1, int(round(1.8 * s))))

    # body < 1 desvanece gota y caja; el anillo en el agua se mantiene
    alpha *= body
    if alpha <= 0.02:
        return
    a_main = int(242 * alpha)
    a_bg = int(215 * alpha)

    # Pin minimalista en gota invertida sobre (x, y)
    pin_h = 48.0 * s
    pin_r = 16.0 * s
    cy = y - pin_h + pin_r
    draw.polygon([(x, y - 3 * s), (x - pin_r * 0.88, cy + pin_r * 0.35), (x + pin_r * 0.88, cy + pin_r * 0.35)], fill=(*accent_rgb, a_main))
    draw.ellipse([x - pin_r, cy - pin_r, x + pin_r, cy + pin_r], fill=(*accent_rgb, a_main))
    ir = 6.5 * s
    draw.ellipse([x - ir, cy - ir, x + ir, cy + ir], fill=(8, 16, 20, a_main))

    # Línea guía fina + etiqueta técnica compacta
    f1 = load_font(36 * s, weight="bold")
    f2 = load_font(30 * s, weight="regular")
    bb1 = draw.textbbox((0, 0), label, font=f1)
    bb2 = draw.textbbox((0, 0), sublabel, font=f2)
    tw1, th1 = bb1[2] - bb1[0], bb1[3] - bb1[1]
    tw2, th2 = bb2[2] - bb2[0], bb2[3] - bb2[1]
    pad_x, pad_y, gap = int(round(18 * s)), int(round(13 * s)), int(round(10 * s))
    bw = max(tw1, tw2) + pad_x * 2
    bh = th1 + th2 + pad_y * 2 + gap

    dir_x = 1.0 if side == "right" else -1.0
    lx1 = x + dir_x * (28 * s)
    ly1 = cy - 7 * s
    lx2 = x + dir_x * (56 * s)
    draw.line([(x + dir_x * pin_r, cy), (lx1, ly1), (lx2, ly1)], fill=(*accent_rgb, int(215 * alpha)), width=max(1, int(round(1.6 * s))))

    bx = int(lx2) if side == "right" else int(lx2 - bw)
    by = int(ly1 - bh / 2)
    if behind:
        # Distancia de la mosca a la caja: dentro (o a < 36 px) queda al 25 %, desde 96 px opaca
        dist = math.hypot(max(bx - behind[0], 0, behind[0] - bx - bw), max(by - behind[1], 0, behind[1] - by - bh))
        see = lerp(0.25, 1.0, smoothstep(36 * s, 96 * s, dist))
        alpha, a_main, a_bg = alpha * see, int(a_main * see), int(a_bg * see)
    draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=max(4, int(round(6 * s))), fill=(6, 14, 18, a_bg), outline=(*accent_rgb, int(115 * alpha)), width=1)
    draw.text((bx + pad_x, by + pad_y - bb1[1]), label, font=f1, fill=(246, 249, 250, a_main))
    draw.text((bx + pad_x, by + pad_y + th1 + gap - bb2[1]), sublabel, font=f2, fill=(*accent_rgb, int(230 * alpha)))

def draw_hydraulic_vector_field(draw: ImageDraw.ImageDraw, rx, ry, w: int, h: int, t: float, alpha: float, s: float):
    """Vectores hidráulicos claros (longitud proporcional a velocidad local + vórtice tras la roca)."""
    if alpha <= 0.02:
        return

    # 1. Línea orgánica de cizalladura (Shear Zone / Seam), estrictamente dentro del cauce
    seam_pts = []
    for k in range(28):
        v = lerp(0.24, 0.76, k / 27.0)
        u = 0.54 + 0.024 * math.sin(v * 8.5 - t * 1.4)
        seam_pts.append((rx(u), ry(v)))
    for k in range(0, len(seam_pts) - 1, 2):
        # Atenuar extremos superior e inferior para integración orgánica
        fade_end = math.sin(math.pi * (k / (len(seam_pts) - 1)))
        a_seg = int(140 * alpha * fade_end)
        if a_seg > 6:
            draw.line([seam_pts[k], seam_pts[k + 1]], fill=(224, 242, 248, a_seg), width=max(1, int(round(2.0 * s))))

    # 2. Vectores de velocidad en cuadrícula hidráulica (solo dentro del cauce, nunca sobre árboles)
    # Thalweg rápido (izq-centro): u = 0.28, 0.38, 0.46 -> flechas largas celestes (1.8 m/s)
    # Vena lenta / refugio (der):  u = 0.65, 0.74       -> flechas cortas esmeralda (0.4 m/s)
    lanes = [
        (0.29, 1.8, (125, 218, 248)),
        (0.38, 1.9, (125, 218, 248)),
        (0.46, 1.5, (158, 228, 246)),
        (0.65, 0.45, (112, 230, 186)),
        (0.74, 0.35, (112, 230, 186)),
    ]
    for col_idx, (u, vel, rgb) in enumerate(lanes):
        n_rows = 4 if vel > 1.0 else 3
        spd_v = 0.14 * vel
        for r_idx in range(n_rows):
            phase = (r_idx / n_rows + col_idx * 0.17 + t * spd_v) % 1.0
            v_pos = lerp(0.27, 0.73, phase)
            # Fade suave al aparecer/desaparecer en bordes del campo
            edge_a = math.sin(math.pi * phase) ** 0.7
            a_vec = int(205 * alpha * edge_a)
            if a_vec < 10:
                continue

            x = rx(u + 0.008 * math.sin(v_pos * 10.0))
            y0 = ry(v_pos)
            vec_len = (28.0 + 36.0 * vel) * s
            y1 = y0 + vec_len

            # Cuerpo de vector + punta de flecha nítida
            lw = max(2, int(round((2.6 if vel > 1.0 else 2.0) * s)))
            draw.line([(x, y0), (x, y1)], fill=(*rgb, a_vec), width=lw)
            ah = (8.5 if vel > 1.0 else 6.5) * s
            aw = (6.2 if vel > 1.0 else 4.8) * s
            draw.polygon([(x, y1 + 2 * s), (x - aw, y1 - ah), (x + aw, y1 - ah)], fill=(*rgb, a_vec))

    # 3. Remolino/Eddy hidráulico curvo detrás de la roca sumergida (colchón de baja energía)
    ex, ey = (rx(0.68), ry(0.43)) if h >= w else (rx(0.66), ry(0.49))
    er = 28.0 * s
    a_eddy = int(165 * alpha)
    ang0 = (t * 1.4) % (2 * math.pi)
    epts = []
    for k in range(18):
        ang = ang0 + k * 0.22
        epts.append((ex + math.cos(ang) * er, ey + math.sin(ang) * er * 0.72))
    draw.line(epts, fill=(112, 230, 186, a_eddy), width=max(1, int(round(2.0 * s))), joint="curve")
    # Punta de flecha en el remolino
    px0, py0 = epts[-2]
    px1, py1 = epts[-1]
    dx, dy = px1 - px0, py1 - py0
    dl = math.hypot(dx, dy) + 1e-6
    ux, uy = dx / dl, dy / dl
    draw.polygon([
        (px1 + ux * 5 * s, py1 + uy * 5 * s),
        (px1 - ux * 5 * s - uy * 4.5 * s, py1 - uy * 5 * s + ux * 4.5 * s),
        (px1 - ux * 5 * s + uy * 4.5 * s, py1 - uy * 5 * s - ux * 4.5 * s),
    ], fill=(112, 230, 186, a_eddy))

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
                    fill=(145, 162, 152, int(190 * alpha)), width=max(1, int(round(1.8 * s))))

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

def draw_cast_distance_arc(draw: ImageDraw.ImageDraw, line_draw: ImageDraw.ImageDraw, rod_pt, fly_pt, alpha: float, s: float):
    """Arco limpio de medición técnica (ej. CAST · 6.2 m) al caer la mosca."""
    if alpha <= 0.02:
        return
    x0, y0 = rod_pt
    x1, y1 = fly_pt
    mid_x = (x0 + x1) * 0.5 - 65 * s
    mid_y = (y0 + y1) * 0.5 - 75 * s

    pts = []
    for k in range(36):
        u = k / 35.0
        omt = 1.0 - u
        px = (omt**2)*x0 + 2*omt*u*mid_x + (u**2)*x1
        py = (omt**2)*y0 + 2*omt*u*mid_y + (u**2)*y1
        pts.append((px, py))

    a_line = int(175 * alpha)
    for k in range(0, len(pts) - 1, 2):
        line_draw.line([pts[k], pts[k + 1]], fill=(238, 220, 168, a_line), width=max(1, int(round(1.8 * s))))

    # Etiqueta compacta sobre el extremo del arco, por encima del pin BOULDER
    mx, my = x1 - 90 * s, y1 - (100 if draw.im.size[1] >= draw.im.size[0] else 50) * s
    lbl = f"CAST · {CAST_DISTANCE} · illustrative"
    font = load_font(17 * s, weight="bold")
    bb = draw.textbbox((0, 0), lbl, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    px, py = int(round(12 * s)), int(round(6 * s))
    bx, by = int(mx - tw / 2), int(my - th / 2)
    draw.rounded_rectangle([bx - px, by - py, bx + tw + px, by + th + py], radius=int(round(6 * s)),
                           fill=(8, 16, 20, int(170 * alpha)), outline=(232, 206, 140, int(175 * alpha)), width=1)
    draw.text((bx, by - 1), lbl, font=font, fill=(246, 242, 224, int(245 * alpha)))

def draw_cubic_bezier(pts_n, p0, p1, p2, p3):
    pts = []
    for i in range(pts_n):
        u = i / (pts_n - 1)
        omt = 1.0 - u
        x = (omt**3)*p0[0] + 3*(omt**2)*u*p1[0] + 3*omt*(u**2)*p2[0] + (u**3)*p3[0]
        y = (omt**3)*p0[1] + 3*(omt**2)*u*p1[1] + 3*omt*(u**2)*p2[1] + (u**3)*p3[1]
        pts.append((x, y))
    return pts

def composite_frame(job):
    in_path, out_path, t = job
    base = Image.open(in_path).convert("RGBA")
    w, h = base.size
    is_v = h >= w
    s = min(w, h) / 1080.0

    riv_l = 0.0 if is_v else w * 0.14
    riv_w = float(w) if is_v else w * 0.72
    rx = lambda u: riv_l + u * riv_w
    ry = lambda v: v * h

    base = apply_cinema_scrim(base)

    glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer, "RGBA")
    crisp_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(crisp_layer, "RGBA")
    ui_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    udraw = ImageDraw.Draw(ui_layer, "RGBA")

    # Marca minimalista constante MAD TROUT LAB
    draw_brand_mark(ui_layer, w, h, t, is_v, s)

    s1_end = float(SHOTS["shot1_macro"]["end"])
    s2_end = float(SHOTS["shot2_river"]["end"])
    top_y = int(h * (0.132 if is_v else 0.105))

    # ==========================================================
    # SHOT 1: CLOSE-UP MACRO DE LA MOSCA AMARRADA + FICHA EQUIPO
    # ==========================================================
    if t < s1_end + 0.15:
        s1_a = smoothstep(0.15, 0.70, t) * (1.0 - smoothstep(s1_end - 0.35, s1_end + 0.05, t))
        if s1_a > 0.02:
            draw_editorial_callout(ui_layer, w // 2, top_y, FLY_SPEC_TITLE, FLY_SPEC_DETAIL, (232, 206, 140), s1_a, is_v, s)
            # Retícula técnica sutil en el centro + espacio limpio para placement de caña/línea
            cx, cy = w // 2, int(h * 0.47)
            cr = int(round(135 * s))
            br = int(round(20 * s))
            ca = int(145 * s1_a)
            # 4 esquinas de visor óptico minimalista
            for sx in (-1, 1):
                for sy in (-1, 1):
                    px, py = cx + sx * cr, cy + sy * cr
                    udraw.line([(px, py), (px - sx * br, py)], fill=(232, 206, 140, ca), width=max(1, int(round(1.6 * s))))
                    udraw.line([(px, py), (px, py - sy * br)], fill=(232, 206, 140, ca), width=max(1, int(round(1.6 * s))))

            # Etiqueta discreta de equipo / auspicio sobre la zona de subtítulos
            gf = load_font(28 * s, weight="regular")
            gtxt = f"SETUP · {ROD_PLACEMENT}"
            gbb = udraw.textbbox((0, 0), gtxt, font=gf)
            gw, gh = gbb[2] - gbb[0], gbb[3] - gbb[1]
            gy = int(h * (0.74 if is_v else 0.76))
            udraw.rounded_rectangle([w // 2 - gw // 2 - int(16 * s), gy - int(7 * s), w // 2 + gw // 2 + int(16 * s), gy + gh + int(8 * s)],
                                    radius=int(round(6 * s)), fill=(6, 14, 18, int(130 * s1_a)), outline=(232, 206, 140, int(90 * s1_a)), width=1)
            udraw.text((w // 2 - gw // 2, gy - gbb[1]), gtxt, font=gf, fill=(236, 232, 214, int(225 * s1_a)))

    # ==========================================================
    # SHOT 2: RÍO PATAGÓNICO AÉREO + HIDRÁULICA + CAÑA + DRAG/MEND
    # ==========================================================
    if (s1_end - 0.10) <= t <= (s2_end + 0.15):
        s2_env = smoothstep(s1_end - 0.05, s1_end + 0.35, t) * (1.0 - smoothstep(s2_end - 0.35, s2_end + 0.05, t))

        # A. Vectores hidráulicos y pines de hidrología (intensos en contexto, sutiles durante el lance)
        hyd_a = s2_env * (1.0 - 0.58 * smoothstep(EV["fly_drop"], EV["fly_drop"] + 1.2, t))
        draw_hydraulic_vector_field(cdraw, rx, ry, w, h, t, hyd_a, s)

        # Pines minimalistas de hitos hidrológicos sobre el río real
        pin_boulder_a = s2_env * smoothstep(s1_end + 0.35, s1_end + 0.90, t) * (1.0 - 0.45 * smoothstep(EV["mend_start"], EV["mend_peak"], t))
        draw_map_pin(udraw, *((rx(0.68), ry(0.375)) if is_v else (rx(0.61), ry(0.45))), "BOULDER", "Velocity Shelter", (232, 206, 140), pin_boulder_a, "left", s)

        # Cartela de hidráulica (Beat 2)
        hyd_card_a = s2_env * smoothstep(s1_end + 0.25, s1_end + 0.70, t) * (1.0 - smoothstep(EV["cast_start"] - 0.2, EV["cast_start"] + 0.2, t))
        draw_editorial_callout(ui_layer, w // 2, top_y, "RIVER HYDRAULICS", "Thalweg 1.8 m/s  ·  Shear Zone Δv = 1.4 m/s  ·  illustrative", (125, 218, 248), hyd_card_a, is_v, s)

        # B. Caña realista + Lance de 6.2 m + Drag + Mend + Dead Drift
        fly_behind = None
        cast_vis = s2_env * smoothstep(EV["cast_start"] - 0.05, EV["cast_start"] + 0.35, t)
        if cast_vis > 0.02:
            drag_amt = smoothstep(EV["fly_drop"] + 0.35, EV["drag_peak"], t) if t < EV["mend_start"] else 0.0
            # Segundo lance: el primero se desvanece y en mend_start la mosca reaparece posada
            if t < EV["mend_start"]:
                line_vis = cast_vis * (1.0 - smoothstep(EV["mend_start"] - 0.45, EV["mend_start"] - 0.05, t))
            else:
                line_vis = cast_vis * smoothstep(EV["mend_start"], EV["mend_start"] + 0.25, t)
            mend_wave = smoothstep(EV["mend_start"], EV["mend_peak"], t)
            is_dd = smoothstep(EV["mend_peak"], EV["dead_drift_start"] + 0.25, t)

            # Posición de la mosca (despliegue del lance -> dragado -> reposición mend -> deriva libre)
            if t < EV["fly_drop"]:
                k = smoothstep(EV["cast_start"], EV["fly_drop"], t)
                fly_u = lerp(0.20, 0.73, k)
                fly_v = lerp(0.70, 0.35, k)
            elif t < EV["mend_start"]:
                dt = max(0.0, t - EV["fly_drop"])
                prog = clamp(dt / max(0.5, EV["mend_start"] - EV["fly_drop"]), 0.0, 1.0)
                fly_u = lerp(0.73, 0.59, smoothstep(0.15, 0.95, prog))
                fly_v = lerp(0.35, 0.54, prog)
            else:
                prog = clamp((t - EV["mend_start"]) / max(0.5, s2_end - EV["mend_start"]), 0.0, 1.0)
                fly_u = 0.73
                fly_v = lerp(0.35, 0.47 if is_v else 0.555, prog)

            fly_x, fly_y = rx(fly_u), ry(fly_v)
            fly_behind = (fly_x, fly_y)

            mend_flick = math.sin(clamp((t - EV["mend_start"]) / max(0.2, EV["mend_peak"] - EV["mend_start"]), 0.0, 1.0) * math.pi)
            rod_base = (rx(-0.02), ry(0.80))
            rod_tip = (rx(0.42) + mend_flick * riv_w * 0.032, ry(0.62) - mend_flick * h * 0.028)

            # Dibujar caña realista de grafito con anillas y ligaduras
            draw_realistic_fly_rod(cdraw, gdraw, rod_base, rod_tip, cast_vis, s)

            # Etiqueta discreta de equipo/auspicio junto a la caña (durante el lance)
            gear_a = cast_vis * smoothstep(EV["cast_start"], EV["cast_start"] + 0.5, t) * (1.0 - smoothstep(EV["mend_start"], EV["mend_start"] + 0.6, t))
            if gear_a > 0.02:
                gf = load_font(28 * s, weight="regular")
                gtxt = ROD_PLACEMENT
                gbb = udraw.textbbox((0, 0), gtxt, font=gf)
                gw, gh = gbb[2] - gbb[0], gbb[3] - gbb[1]
                gx = int(rx(0.14))
                gy = int(ry(0.785))
                udraw.rounded_rectangle([gx - int(8*s), gy - int(5*s), gx + gw + int(10*s), gy + gh + int(6*s)],
                                        radius=int(round(5 * s)), fill=(6, 14, 18, int(145 * gear_a)))
                udraw.text((gx, gy - gbb[1]), gtxt, font=gf, fill=(232, 206, 140, int(230 * gear_a)))

            # Arco de distancia de lance "CAST · 6.2 m" justo al posarse la mosca
            dist_a = cast_vis * smoothstep(EV["fly_drop"] - 0.10, EV["fly_drop"] + 0.25, t) * (1.0 - smoothstep(EV["fly_drop"] + 2.0, EV["fly_drop"] + 2.6, t))
            draw_cast_distance_arc(udraw, cdraw, rod_tip, (rx(0.73), ry(0.35)), dist_a, s)

            # Línea mosquera flotante + líder/tippet fino
            belly_down = drag_amt * h * 0.19
            belly_up = mend_wave * h * 0.14 * (1.0 - 0.35 * clamp((t - EV["mend_peak"]) / 4.5, 0, 1))
            p0 = rod_tip
            p3 = (fly_x, fly_y)
            p1 = (lerp(p0[0], p3[0], 0.34), lerp(p0[1], p3[1], 0.34) + belly_down - belly_up)
            p2 = (lerp(p0[0], p3[0], 0.68), lerp(p0[1], p3[1], 0.68) + belly_down * 0.94 - belly_up * 0.86)
            pts = draw_cubic_bezier(64, p0, p1, p2, p3)
            fly_line_pts = pts[:47]
            leader_pts = pts[46:]

            if drag_amt > 0.25:
                line_rgb = (248, 106, 86)
            elif is_dd > 0.40:
                line_rgb = (108, 232, 184)
            else:
                line_rgb = (242, 212, 122)

            sh_off = 6.0 * s
            gdraw.line([(px + sh_off, py + sh_off) for px, py in fly_line_pts], fill=(4, 10, 12, int(125 * line_vis)), width=max(3, int(round(7.0 * s))), joint="curve")
            gdraw.line(fly_line_pts, fill=(*line_rgb, int(105 * line_vis)), width=max(5, int(round(12.0 * s))), joint="curve")
            cdraw.line(fly_line_pts, fill=(*line_rgb, int(238 * line_vis)), width=max(2, int(round(4.2 * s))), joint="curve")
            cdraw.line(leader_pts, fill=(235, 245, 248, int(145 * line_vis)), width=max(1, int(round(1.8 * s))), joint="curve")

            # Vectores de fuerza de arrastre sobre la panza durante Drag
            if drag_amt > 0.22:
                da = int(185 * drag_amt * line_vis)
                for idx_p in (18, 28, 38):
                    bx, by = pts[idx_p]
                    alen = 26 * s * drag_amt
                    cdraw.line([(bx, by + 6 * s), (bx, by + 6 * s + alen)], fill=(255, 124, 104, da), width=max(1, int(round(2.4 * s))))
                    cdraw.polygon([(bx, by + 9 * s + alen), (bx - 5.5 * s, by + alen), (bx + 5.5 * s, by + alen)], fill=(255, 124, 104, da))

            # Pulso y flecha del Mend aguas arriba
            if EV["mend_start"] <= t <= EV["mend_peak"] + 0.50:
                mp = clamp((t - EV["mend_start"]) / (EV["mend_peak"] - EV["mend_start"] + 0.50), 0.0, 1.0)
                ring_a = int(215 * (1.0 - mp) * cast_vis)
                rr = (14 + mp * 82) * s
                cdraw.ellipse([rod_tip[0] - rr, rod_tip[1] - rr, rod_tip[0] + rr, rod_tip[1] + rr], outline=(248, 220, 128, ring_a), width=max(2, int(round(2.8 * s))))
                arr_a = int(225 * math.sin(mp * math.pi) * cast_vis)
                ax, ay0, ay1 = rx(0.43), ry(0.57), ry(0.41)
                cdraw.line([(ax, ay0), (ax, ay1)], fill=(248, 220, 128, arr_a), width=max(2, int(round(3.4 * s))))
                cdraw.polygon([(ax, ay1 - 5 * s), (ax - 9 * s, ay1 + 12 * s), (ax + 9 * s, ay1 + 12 * s)], fill=(248, 220, 128, arr_a))

            # Mosca seca + estela en V física durante Drag
            if drag_amt > 0.08:
                wa = int(195 * drag_amt * line_vis)
                cdraw.line([(fly_x - 24 * s, fly_y - 34 * s), (fly_x, fly_y), (fly_x + 24 * s, fly_y - 34 * s)], fill=(255, 112, 92, wa), width=max(2, int(round(2.6 * s))))
                gdraw.line([(fly_x - 26 * s, fly_y - 36 * s), (fly_x, fly_y), (fly_x + 26 * s, fly_y - 36 * s)], fill=(255, 112, 92, int(105 * drag_amt * line_vis)), width=max(4, int(round(7.5 * s))))

            mr = 11 * s
            gdraw.ellipse([fly_x - mr, fly_y - mr, fly_x + mr, fly_y + mr], fill=(248, 246, 232, int(75 * line_vis)))
            cdraw.ellipse([fly_x - 11 * s, fly_y - 4 * s, fly_x - 1 * s, fly_y + 3 * s], fill=(244, 248, 250, int(225 * line_vis)))
            cdraw.ellipse([fly_x + 1 * s, fly_y - 4 * s, fly_x + 11 * s, fly_y + 3 * s], fill=(244, 248, 250, int(225 * line_vis)))
            cdraw.line([(fly_x, fly_y - 7 * s), (fly_x, fly_y + 9 * s)], fill=(72, 58, 42, int(240 * line_vis)), width=max(2, int(round(3.0 * s))))
            pr = 3.2 * s
            cdraw.ellipse([fly_x - pr, fly_y - 2 * s - pr, fly_x + pr, fly_y - 2 * s + pr], fill=(255, 238, 182, int(248 * line_vis)))

            # Cartelas editoriales sincronizadas
            drag_card_a = cast_vis * smoothstep(EV["fly_drop"] + 0.30, EV["fly_drop"] + 0.80, t) * (1.0 - smoothstep(EV["mend_start"] - 0.1, EV["mend_start"] + 0.25, t))
            draw_editorial_callout(ui_layer, w // 2, top_y, "HYDRAULIC DRAG", "Fast thalweg bows the line and skates the fly", (248, 106, 86), drag_card_a, is_v, s)

            mend_card_a = cast_vis * smoothstep(EV["mend_start"] - 0.05, EV["mend_start"] + 0.25, t) * (1.0 - smoothstep(EV["dead_drift_start"] - 0.1, EV["dead_drift_start"] + 0.25, t))
            draw_editorial_callout(ui_layer, w // 2, top_y, "UPSTREAM MEND", "Repositions the line, not the fly", (245, 214, 118), mend_card_a, is_v, s)

            dd_card_a = cast_vis * smoothstep(EV["dead_drift_start"], EV["dead_drift_start"] + 0.35, t)
            draw_editorial_callout(ui_layer, w // 2, top_y, "DEAD DRIFT", "Zero tension · Matching the 0.4 m/s pocket · illustrative", (108, 232, 184), dd_card_a, is_v, s)

        # Pin HOLDING LIE
        pin_lie_a = s2_env * smoothstep(s1_end + 0.95, s1_end + 1.50, t)
        draw_map_pin(udraw, *((rx(0.72), ry(0.47)) if is_v else (rx(0.73), ry(0.56))), "HOLDING LIE", "0.4 m/s · Low Energy · illustrative", (112, 230, 186), pin_lie_a, "left", s,
                     body=1.0 - smoothstep(EV["mend_start"], EV["mend_start"] + 0.35, t),
                     behind=fly_behind if is_v else None)

    # ==========================================================
    # SHOT 3: SUBACUÁTICO INMERSIVO — TRUCHA REAL ASCENDIENDO
    # ==========================================================
    if t >= s2_end - 0.10:
        s3_a = smoothstep(s2_end, s2_end + 0.40, t) * (1.0 - 0.30 * smoothstep(DURATION - 0.5, DURATION, t))
        if s3_a > 0.02:
            draw_editorial_callout(ui_layer, w // 2, top_y, "SUBSURFACE POV", "Hydraulic cushion · Natural surface rise", (108, 232, 184), s3_a, is_v, s)

    # Componer capas con blur suave solo en sombras/halos
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=max(2.2, 4.2 * s)))
    out_img = Image.alpha_composite(base, glow_layer)
    out_img = Image.alpha_composite(out_img, crisp_layer)
    out_img = Image.alpha_composite(out_img, ui_layer)

    # Subtítulos minimalistas renderizados en Pillow (si BURN_SUBS != "none")
    out_img = draw_cinematic_subtitles(out_img, t, is_v, s)

    out_img.convert("RGB").save(out_path, compress_level=1)
    return out_path

if __name__ == "__main__":
    if not os.path.exists(MASTER_BG):
        raise FileNotFoundError(f"Falta {MASTER_BG}. Ejecuta primero prepare_shots.py.")

    if args.mode == "check":
        os.makedirs("build/preview_bg_v2", exist_ok=True)
        os.makedirs("build/preview_v2", exist_ok=True)
        keyframes = [
            ("01_macro_fly", float(SHOTS["shot1_macro"]["end"]) * 0.52),
            ("02_hydraulics", float(SHOTS["shot2_river"]["start"]) + 1.6),
            ("03_cast_drag", float(EV["drag_peak"])),
            ("04_mend_drift", float(EV["dead_drift_start"]) + 0.8),
            ("05_underwater_trout", float(EV["underwater_cut"]) + 1.8),
        ]
        for name, ts in keyframes:
            ts = clamp(ts, 0.2, DURATION - 0.2)
            raw_f = f"build/preview_bg_v2/{name}_{args.aspect}.png"
            out_f = f"build/preview_v2/{name}_{args.aspect}.png"
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", f"{ts:.3f}", "-i", MASTER_BG, "-frames:v", "1", raw_f
            ], check=True)
            composite_frame((raw_f, out_f, ts))
            print(f"[CHECK v2] {out_f} (t={ts:.2f}s)", flush=True)
    else:
        bg_dir = f"build/v2_bg_frames_{args.aspect}"
        out_dir = f"build/v2_frames_{args.aspect}"
        for d in (bg_dir, out_dir):
            if os.path.exists(d):
                shutil.rmtree(d)
            os.makedirs(d, exist_ok=True)

        print(f"[FULL v2] Extrayendo {TOTAL_FRAMES} cuadros de la pista 3-planos...", flush=True)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", MASTER_BG,
            "-vf", f"fps={FPS}",
            "-frames:v", str(TOTAL_FRAMES),
            "-start_number", "0",
            f"{bg_dir}/frame_%05d.png"
        ], check=True)

        files = sorted(glob.glob(f"{bg_dir}/frame_*.png"))
        jobs = [(src, os.path.join(out_dir, os.path.basename(src)), idx / FPS) for idx, src in enumerate(files)]
        workers = min(8, max(2, os.cpu_count() or 2))
        print(f"[FULL v2] Componiendo {len(jobs)} frames en paralelo ({workers} hilos)...", flush=True)
        with ProcessPoolExecutor(max_workers=workers) as ex:
            list(ex.map(composite_frame, jobs))
        print(f"[FULL v2] OK -> {len(jobs)} frames listos en {out_dir}", flush=True)
