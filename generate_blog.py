import csv
import hashlib
import html
import io
import json
import math
import os
import re
import textwrap
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# --- CONFIGURATION DU DÉPÔT SOURCE ---
REPO_OWNER = "MetaloxGit"
REPO_NAME = "music-records"

HISTORY_FILE = "history.json"
POSTS_DIR = "_posts"
MIN_PRODUCTS = 1  # Seuil minimal de produits pour un artiste

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")


def _load_fonts():
    """Charge des polices lisibles avec repli automatique."""
    candidates_bold = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
    ]
    font_path = None
    for path in candidates_bold:
        if os.path.exists(path):
            font_path = path
            break

    if font_path:
        return {
            "badge": ImageFont.truetype(font_path, 13),
            "artist": ImageFont.truetype(font_path, 38),
            "hook": ImageFont.truetype(font_path, 22),
            "cta": ImageFont.truetype(font_path, 12),
        }

    default_font = ImageFont.load_default()
    return {
        "badge": default_font,
        "artist": default_font,
        "hook": default_font,
        "cta": default_font,
    }


def _pick_varied_dark_bg(seed_hex, primary_col, alert_col):
    """
    Choisit une base sombre variée et riche pour supporter un dégradé radial bien visible
    sans écraser le texte ni se confondre avec primary_col ou alert_col.
    """
    candidates = [
        (16, 28, 66),   # Bleu roi / cobalt profond
        (58, 16, 48),   # Magenta / prune intense
        (14, 54, 42),   # Vert émeraude sombre
        (64, 22, 16),   # Rouge / corail foncé
        (46, 20, 74),   # Violet électrique sombre
        (62, 36, 12),   # Ambre / cuivre foncé
    ]
    idx = int(seed_hex, 16)
    for offset in range(len(candidates)):
        col = candidates[(idx + offset) % len(candidates)]
        dist_p = sum(abs(a - b) for a, b in zip(col, primary_col))
        dist_a = sum(abs(a - b) for a, b in zip(col, alert_col))
        if dist_p > 150 and dist_a > 150:
            return col
    return candidates[idx % len(candidates)]


def _draw_radial_glow_bg(img, bg_col, edge_col):
    """
    Dégradé radial plus prononcé (grille 125x125 mise à l'échelle) :
    légèrement plus sombre au centre, plus lumineux et saturé vers les bords.
    """
    w, h = img.size
    gw, gh = 125, 125
    cx, cy = gw * 0.56, gh * 0.44
    max_dist = math.hypot(max(cx, gw - cx), max(cy, gh - cy))

    center_col = tuple(max(0, int(c * 0.78)) for c in bg_col)
    grad = Image.new("RGB", (gw, gh), center_col)
    px = grad.load()

    for y in range(gh):
        dy = y - cy
        for x in range(gw):
            t = min(1.0, math.hypot(x - cx, dy) / max_dist)
            t = (t * t * (3.0 - 2.0 * t)) * 0.92
            px[x, y] = (
                int(center_col[0] + (edge_col[0] - center_col[0]) * t),
                int(center_col[1] + (edge_col[1] - center_col[1]) * t),
                int(center_col[2] + (edge_col[2] - center_col[2]) * t),
            )

    img.paste(grad.resize((w, h), Image.Resampling.BILINEAR), (0, 0))


def _draw_contrasted_bg(draw, width, height, kind, bg_col, primary_col, alert_col):
    """Dessine un fond contrasté varié (rayures, zébrures, points, pluie/neige, ondes) en 3 couleurs max."""
    kind = kind % 5
    stripe_dark = tuple(max(0, c - 8) for c in bg_col)
    stripe_light = tuple(min(255, c + 12) for c in bg_col)

    if kind == 0:
        for offset in range(-height, width + height, 28):
            draw.line(
                [(offset, 0), (offset + height, height)],
                fill=stripe_light if (offset // 28) % 2 == 0 else stripe_dark,
                width=6,
            )
    elif kind == 1:
        for y in range(0, height, 24):
            col = stripe_light if (y // 24) % 2 == 0 else bg_col
            draw.rectangle([0, y, width, y + 10], fill=col)
    elif kind == 2:
        for y in range(18, height - 10, 26):
            for x in range(18, width - 10, 26):
                if x < 155 and y > 350:
                    continue
                dot_col = primary_col if ((x + y) // 26) % 9 == 0 else stripe_light
                r = 3 if dot_col == primary_col else 2
                draw.ellipse([x - r, y - r, x + r, y + r], fill=dot_col)
    elif kind == 3:
        for i in range(42):
            px = (i * 47 + 19) % (width - 20) + 10
            py = (i * 73 + 13) % (height - 20) + 10
            if px < 155 and py > 350:
                continue
            col = alert_col if i % 7 == 0 else stripe_light
            draw.line([(px, py), (px - 8, py + 18)], fill=col, width=2)
    else:
        ox, oy = 385, 118
        for rad in range(95, 360, 34):
            col = alert_col if (rad // 34) % 4 == 0 else stripe_light
            draw.ellipse([ox - rad, oy - rad, ox + rad, oy + rad], outline=col, width=2)


def _draw_bold_symbol(draw, cx, cy, r, kind, bg_col, primary_col, alert_col):
    """Grand symbole musical (r ~ 70) avec ombre décalée franche, sillons/arcs et effet de mouvement."""
    kind = kind % 6
    shadow_col = tuple(max(0, c - 26) for c in bg_col)
    groove_col = tuple(min(255, c + 26) for c in bg_col)

    if kind == 0:
        draw.ellipse([cx - r + 9, cy - r + 9, cx + r + 9, cy + r + 9], fill=shadow_col)
        for arc_r in (r + 10, r + 19):
            draw.arc([cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r], 205, 265, fill=primary_col, width=3)
            draw.arc([cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r], 25, 85, fill=alert_col, width=3)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg_col, outline=primary_col, width=4)
        for ring in range(24, r - 12, 12):
            draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], outline=groove_col, width=2)
        draw.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=alert_col)
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=bg_col)

    elif kind == 1:
        pts = [
            (cx + 18, cy - r),
            (cx - 34, cy - 4),
            (cx + 4, cy - 4),
            (cx - 22, cy + r),
            (cx + 36, cy - 10),
            (cx - 2, cy - 10),
        ]
        draw.polygon([(x + 9, y + 9) for (x, y) in pts], fill=shadow_col)
        for shift in (-14, -7):
            draw.polygon([(x + shift, y) for (x, y) in pts], outline=primary_col)
        draw.polygon(pts, fill=alert_col, outline=primary_col)

    elif kind == 2:
        draw.ellipse([cx - r + 8, cy - r + 8, cx + r + 8, cy + r + 8], fill=shadow_col)
        for idx, rad in enumerate([r, int(r * 0.74), int(r * 0.48), int(r * 0.24)]):
            col = primary_col if idx % 2 == 0 else alert_col
            draw.arc([cx - rad, cy - rad, cx + rad, cy + rad], 0, 360, fill=col, width=5)
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=primary_col)

    elif kind == 3:
        draw.ellipse([cx - r + 9, cy - r + 9, cx + r + 9, cy + r + 9], fill=shadow_col)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=primary_col)
        draw.ellipse([cx - r + 15, cy - r + 15, cx + r - 15, cy + r - 15], fill=bg_col)
        draw.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], outline=groove_col, width=2)
        draw.line([(cx - r - 10, cy), (cx + r + 10, cy)], fill=alert_col, width=4)
        draw.line([(cx, cy - r - 10), (cx, cy + r + 10)], fill=alert_col, width=4)
        draw.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=alert_col)

    elif kind == 4:
        x0, y0 = cx - 22, cy + 20
        s_off = 9
        draw.ellipse([x0 - 34 + s_off, y0 - 10 + s_off, x0 + 8 + s_off, y0 + 26 + s_off], fill=shadow_col)
        draw.ellipse([x0 + 18 + s_off, y0 - 22 + s_off, x0 + 60 + s_off, y0 + 14 + s_off], fill=shadow_col)
        draw.rectangle([x0 + 2 + s_off, y0 - 62 + s_off, x0 + 12 + s_off, y0 + 8 + s_off], fill=shadow_col)
        draw.rectangle([x0 + 54 + s_off, y0 - 74 + s_off, x0 + 64 + s_off, y0 - 4 + s_off], fill=shadow_col)
        draw.polygon(
            [(x0 + 2 + s_off, y0 - 62 + s_off), (x0 + 64 + s_off, y0 - 74 + s_off),
             (x0 + 64 + s_off, y0 - 54 + s_off), (x0 + 2 + s_off, y0 - 42 + s_off)],
            fill=shadow_col,
        )

        draw.ellipse([x0 - 34, y0 - 10, x0 + 8, y0 + 26], fill=primary_col)
        draw.ellipse([x0 + 18, y0 - 22, x0 + 60, y0 + 14], fill=alert_col)
        draw.rectangle([x0 + 2, y0 - 62, x0 + 12, y0 + 8], fill=primary_col)
        draw.rectangle([x0 + 54, y0 - 74, x0 + 64, y0 - 4], fill=alert_col)
        draw.polygon(
            [(x0 + 2, y0 - 62), (x0 + 64, y0 - 74), (x0 + 64, y0 - 54), (x0 + 2, y0 - 42)],
            fill=primary_col,
        )

    else:
        draw.ellipse([cx - r + 9, cy - r + 9, cx + r + 9, cy + r + 9], fill=shadow_col)
        for arc_r in (r + 9, r + 17):
            draw.arc([cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r], 195, 255, fill=primary_col, width=3)
            draw.arc([cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r], 15, 75, fill=alert_col, width=3)
        draw.pieslice([cx - r, cy - r, cx + r, cy + r], 180, 360, fill=primary_col)
        draw.pieslice([cx - r, cy - r, cx + r, cy + r], 0, 180, fill=alert_col)
        for ring in range(26, r - 10, 13):
            draw.arc([cx - ring, cy - ring, cx + ring, cy + ring], 180, 360, fill=bg_col, width=2)
            draw.arc([cx - ring, cy - ring, cx + ring, cy + ring], 0, 180, fill=bg_col, width=2)
        draw.line([(cx - r + 6, cy + r - 6), (cx + r - 6, cy - r + 6)], fill=bg_col, width=5)
        draw.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], fill=bg_col, outline=primary_col, width=3)
        draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=alert_col)


def _draw_concept_visual(draw, concept, bg_col, primary_col, alert_col):
    """
    Dessine l'un des 6 concepts en version 100 % graphique (sans texte),
    tous décalés vers la gauche et le bas avec ombre décalée franche.
    """
    shadow_col = tuple(max(0, c - 24) for c in bg_col)
    groove_col = tuple(min(255, c + 24) for c in bg_col)
    s_off = 6

    if concept == 0:
        # Concept 0 : Grand œil géométrique
        cx, cy, rx, ry = 186, 156, 62, 34
        draw.polygon(
            [(cx - rx + s_off, cy + s_off), (cx - rx // 2 + s_off, cy - ry + s_off),
             (cx + rx // 2 + s_off, cy - ry + s_off), (cx + rx + s_off, cy + s_off),
             (cx + rx // 2 + s_off, cy + ry + s_off), (cx - rx // 2 + s_off, cy + ry + s_off)],
            fill=shadow_col,
        )
        draw.polygon(
            [(cx - rx, cy), (cx - rx // 2, cy - ry), (cx + rx // 2, cy - ry),
             (cx + rx, cy), (cx + rx // 2, cy + ry), (cx - rx // 2, cy + ry)],
            fill=primary_col,
        )
        iris_r = 24
        draw.ellipse([cx - iris_r, cy - iris_r, cx + iris_r, cy + iris_r], fill=alert_col)
        draw.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=bg_col)
        draw.ellipse([cx - 9, cy - 9, cx - 2, cy - 2], fill=primary_col)

    elif concept == 1:
        # Concept 1 : Grand anneau de vinyle + repère
        cx, cy, r = 190, 156, 45
        draw.ellipse([cx - r + s_off, cy - r + s_off, cx + r + s_off, cy + r + s_off], fill=shadow_col)
        draw.line([(cx + 22 + s_off, cy + 22 + s_off), (cx + 52 + s_off, cy + 52 + s_off)], fill=shadow_col, width=6)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg_col, outline=alert_col, width=5)
        draw.ellipse([cx - 29, cy - 29, cx + 29, cy + 29], outline=groove_col, width=2)
        draw.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=primary_col)
        draw.line([(cx + 22, cy + 22), (cx + 52, cy + 52)], fill=alert_col, width=6)

    elif concept == 2:
        # Concept 2 : Grande coupe diagonale franche
        poly_pts = [(105, 22), (465, 22), (465, 214), (12, 214)]
        draw.polygon([(x + s_off, y + s_off) for (x, y) in poly_pts], fill=shadow_col)
        draw.line([(12 + s_off, 217 + s_off), (450 + s_off, 127 + s_off)], fill=shadow_col, width=7)
        draw.polygon(poly_pts, fill=groove_col)
        draw.line([(12, 217), (450, 127)], fill=alert_col, width=7)
        draw.line([(12, 226), (450, 136)], fill=primary_col, width=3)

    elif concept == 3:
        # Concept 3 : Deux grands disques reliés
        cy, r = 156, 33
        lx, rx = 154, 228
        draw.ellipse([lx - r + s_off, cy - r + s_off, lx + r + s_off, cy + r + s_off], fill=shadow_col)
        draw.ellipse([rx - r + s_off, cy - r + s_off, rx + r + s_off, cy + r + s_off], fill=shadow_col)
        draw.line([(lx + r - 4 + s_off, cy + s_off), (rx - r + 4 + s_off, cy + s_off)], fill=shadow_col, width=6)
        draw.line([(lx + r - 4, cy), (rx - r + 4, cy)], fill=alert_col, width=6)
        draw.ellipse([lx - r, cy - r, lx + r, cy + r], fill=primary_col)
        draw.ellipse([lx - 9, cy - 9, lx + 9, cy + 9], fill=bg_col)
        draw.ellipse([rx - r, cy - r, rx + r, cy + r], fill=alert_col)
        draw.ellipse([rx - 9, cy - 9, rx + 9, cy + 9], fill=bg_col)

    elif concept == 4:
        # Concept 4 : Cassure / éclair oblique franc
        pts = [(124, 198), (184, 138), (184, 162), (244, 102), (214, 154), (214, 132)]
        draw.polygon([(x + s_off, y + s_off) for (x, y) in pts], fill=shadow_col)
        draw.polygon(pts, fill=alert_col, outline=primary_col)

    else:
        # Concept 5 : Ondes concentriques / cible
        cx, cy = 188, 156
        for rad in [48, 33, 18]:
            draw.arc(
                [cx - rad + s_off, cy - rad + s_off, cx + rad + s_off, cy + rad + s_off],
                0, 360, fill=shadow_col, width=4,
            )
        draw.line([(cx - 58 + s_off, cy + s_off), (cx - 23 + s_off, cy + s_off)], fill=shadow_col, width=4)
        draw.line([(cx + 23 + s_off, cy + s_off), (cx + 58 + s_off, cy + s_off)], fill=shadow_col, width=4)
        draw.ellipse([cx - 7 + s_off, cy - 7 + s_off, cx + 7 + s_off, cy + 7 + s_off], fill=shadow_col)

        for rad, col in [(48, primary_col), (33, alert_col), (18, primary_col)]:
            draw.arc([cx - rad, cy - rad, cx + rad, cy + rad], 0, 360, fill=col, width=4)
        draw.line([(cx - 58, cy), (cx - 23, cy)], fill=alert_col, width=4)
        draw.line([(cx + 23, cy), (cx + 58, cy)], fill=alert_col, width=4)
        draw.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=alert_col)


def generate_cover_image(artist, title, format_name, output_path):
    """
    Génère une pochette 500x500 WebP (< 15 Ko) façon affiche éditoriale moderne :
    aucune mention de format (vinyle/CD/K7), fond non uni avec dégradé et relief,
    effet de mouvement et typographie impactante.
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    artist_clean = html.unescape(artist or "Artiste Inconnu").strip()

    width, height = 500, 500
    h = hashlib.md5(f"{artist_clean}|{title}".encode("utf-8")).hexdigest()

    # Palettes "Poster moderne" : alternance de fonds clairs et profonds à fort contraste
    # (bg_col, bg_col_2, text_col, accent_col, muted_col, shape_col)
    palettes = [
        ((244, 240, 230), (228, 220, 204), (16, 16, 20), (255, 76, 41), (105, 100, 92), (218, 210, 194)),    # Crème / Noir / Vermillon
        ((16, 20, 32), (26, 36, 62), (244, 246, 250), (245, 198, 66), (138, 150, 174), (34, 44, 70)),        # Bleu nuit / Blanc / Or
        ((12, 46, 38), (18, 68, 54), (238, 246, 240), (110, 238, 168), (132, 172, 154), (24, 80, 64)),       # Émeraude / Ivoire / Menthe
        ((22, 18, 26), (48, 24, 46), (248, 242, 244), (255, 92, 138), (160, 140, 150), (54, 34, 58)),        # Obsidienne / Rosé / Néon corail
        ((232, 236, 244), (206, 216, 236), (16, 26, 56), (42, 92, 255), (96, 110, 138), (196, 208, 230)),    # Glacier / Marine / Cobalt
        ((38, 18, 16), (68, 28, 22), (248, 240, 230), (255, 158, 66), (168, 138, 126), (76, 38, 30)),        # Terracotta sombre / Crème / Ambre
    ]
    bg_col, bg_col_2, text_col, accent_col, muted_col, shape_col = palettes[int(h[0:2], 16) % len(palettes)]

    img = Image.new("RGB", (width, height), bg_col)
    # 1. Fond non uni : dégradé radial fluide (grille 100x100 mise à l'échelle)
    _draw_radial_glow_bg(img, bg_col, bg_col_2)
    draw = ImageDraw.Draw(img)
    fonts = _load_fonts()

    concept = int(h[2:4], 16) % 6
    b2 = int(h[4:6], 16)
    b3 = int(h[6:8], 16)
    visual_style = int(h[10:12], 16) % 3

    # Libellés 100 % neutres (aucun mot "VINYLE", "CD" ou "CASSETTE")
    concept_hooks = {
        0: ("L'ŒIL DU CHINEUR", ["À vérifier", "Le détail clé", "Ce qu'on rate"]),
        1: ("ÉDITION D'ÉPOQUE", ["Bonne pioche ?", "Piège classique", "Vrai ou doute ?"]),
        2: ("AVANT / APRÈS", ["2 éditions", "Le grand écart", "Comparer avant"]),
        3: ("DUEL D'ÉDITIONS", ["Lequel choisir ?", "Match serré", "Deux versions"]),
        4: ("IDÉE REÇUE", ["Pas si simple", "Faux réflexe", "À nuancer"]),
        5: ("ZONE CIBLÉE", ["Regarde ici", "Indice clé", "À connaître"]),
    }
    top_label, hooks_list = concept_hooks[concept]
    hook_text = hooks_list[b2 % len(hooks_list)]

    # 2. Grand visuel géométrique avec relief et effet de mouvement à droite
    cx, cy = 472, 245
    shadow_col = tuple(max(0, c - 18) for c in bg_col)
    if visual_style == 0:
        # Disque abstrait en relief + arcs de vitesse
        r = 195
        draw.ellipse([cx - r - 6, cy - r + 8, cx + r - 6, cy + r + 8], fill=shadow_col)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=shape_col)
        for ring in range(88, r - 12, 16):
            draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], outline=bg_col, width=2)
        for arc_r, start, end in [(r + 12, 140, 215), (r + 22, 155, 200)]:
            draw.arc([cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r], start, end, fill=accent_col, width=3)
        draw.ellipse([cx - 68, cy - 68, cx + 68, cy + 68], fill=accent_col)
        draw.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=bg_col)
    elif visual_style == 1:
        # Ondes concentriques dynamiques avec double contour
        for idx, rad in enumerate([214, 170, 126, 82]):
            col = accent_col if idx == 1 else shape_col
            w_line = 10 if idx == 1 else 6
            draw.ellipse([cx - rad - 4, cy - rad + 5, cx + rad - 4, cy + rad + 5], outline=shadow_col, width=w_line)
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=w_line)
        draw.arc([cx - 232, cy - 232, cx + 232, cy + 232], 145, 215, fill=accent_col, width=3)
        draw.ellipse([cx - 32, cy - 32, cx + 32, cy + 32], fill=accent_col)
    else:
        # Panneaux diagonaux en relief + lignes cinétiques
        draw.polygon([(304, 0), (500, 0), (500, 500), (229, 500)], fill=shadow_col)
        draw.polygon([(310, 0), (500, 0), (500, 500), (235, 500)], fill=shape_col)
        draw.line([(310, 0), (235, 500)], fill=accent_col, width=8)
        draw.line([(294, 0), (219, 500)], fill=accent_col, width=2)
        draw.ellipse([365, 165, 545, 345], outline=accent_col, width=6)

    # 3. En-tête minimaliste épuré (plus rien en haut à droite)
    draw.ellipse([32, 32, 42, 42], fill=accent_col)
    draw.text((52, 37), top_label, fill=text_col, font=fonts["badge"], anchor="lm")
    draw.line([(32, 62), (width - 32, 62)], fill=shape_col, width=2)

    # 4. Nom de l'artiste oversized (jusqu'à 3 lignes propres, sans double point)
    artist_upper = artist_clean.upper()
    artist_lines = textwrap.wrap(artist_upper, width=12)[:3]
    if len(artist_upper) > 36 and artist_lines:
        artist_lines[-1] = artist_lines[-1][:11].rstrip(" .") + "…"

    total_h = len(artist_lines) * 44
    ay = max(108, 225 - total_h // 2)
    for line in artist_lines:
        draw.text((34, ay + 2), line, fill=shadow_col, font=fonts["artist"], anchor="la")
        draw.text((32, ay), line, fill=text_col, font=fonts["artist"], anchor="la")
        ay += 44

    # 5. Bandeau d'accroche contrasté (pas un bouton, pas de flèche)
    pill_y = ay + 20
    draw.rectangle([32, pill_y, 38, pill_y + 28], fill=accent_col)
    draw.text((50, pill_y + 14), hook_text, fill=text_col, font=fonts["hook"], anchor="lm")

    # 6. Forme d'onde décorative ultra-légère en bas + signature sobre (sans format)
    wave_y = 418
    for i in range(28):
        wx = 32 + i * 16
        seed_val = int(h[(i * 2) % 30 : (i * 2) % 30 + 2], 16)
        bar_h = 8 + (seed_val % 28)
        col = accent_col if (i == (b3 % 20) + 4) else muted_col
        draw.rectangle([wx, wave_y - bar_h, wx + 4, wave_y], fill=col)

    footers = [
        "ARCHIVE D'OCCASION  •  COLLECTION",
        "REPÈRES DE COLLECTION  •  ÉDITION",
        "NOTE DE DISQUAIRE  •  ARCHIVE",
    ]
    footer_label = footers[b3 % len(footers)]
    draw.text((32, 454), footer_label, fill=muted_col, font=fonts["cta"], anchor="lm")

    # Sauvegarde WebP sous 15 Ko
    quality = 55
    img.save(output_path, "WEBP", quality=quality, method=6)
    while os.path.getsize(output_path) > 15 * 1024 and quality > 20:
        quality -= 5
        img.save(output_path, "WEBP", quality=quality, method=6)


def slugify(text):
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"[-\s]+", "-", text).strip("-")


def get_field(item, keys, default=""):
    if not isinstance(item, dict):
        return default

    item_lower = {str(k).lower().strip(): v for k, v in item.items()}

    for k in keys:
        k_lower = k.lower().strip()
        if k_lower in item_lower and item_lower[k_lower] is not None:
            val = str(item_lower[k_lower]).strip()
            if val and val.lower() not in ["none", "null", "undefined", ""]:
                return val
    return default


def parse_item(content, filename=""):
    # 1. Tente JSON classique
    try:
        data = json.loads(content)
        if isinstance(data, list):
            return data
        elif isinstance(data, dict):
            return [data]
    except Exception:
        pass

    # 2. Tente JSON Lines
    try:
        lines = [
            json.loads(line)
            for line in content.splitlines()
            if line.strip().startswith("{")
        ]
        if lines:
            return lines
    except Exception:
        pass

    # 3. Tente CSV
    if filename.endswith(".csv") or ("," in content and "\n" in content):
        try:
            reader = csv.DictReader(content.splitlines())
            csv_items = list(reader)
            if csv_items and len(csv_items[0]) > 1:
                return csv_items
        except Exception:
            pass

    # 4. Tente Frontmatter YAML
    match = re.search(r"^---\s*\n(.*?)\n---\s*\n?(.*)", content, re.DOTALL)
    if match:
        yaml_text, body = match.group(1), match.group(2)
        item = {}
        for line in yaml_text.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                item[k.strip()] = v.strip().strip('"').strip("'")
        item["body"] = body.strip()[:300]
        return [item]

    # 5. Tente HTML
    if (
        filename.endswith((".html", ".htm"))
        or "<html" in content.lower()
        or "<meta" in content.lower()
    ):
        item = {}

        json_ld_matches = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            content,
            re.DOTALL | re.IGNORECASE,
        )
        for json_str in json_ld_matches:
            try:
                ld = json.loads(json_str.strip())
                if isinstance(ld, dict):
                    item.update(ld)
                elif isinstance(ld, list) and len(ld) > 0 and isinstance(ld[0], dict):
                    item.update(ld[0])
            except Exception:
                pass

        meta_matches = re.findall(
            r'<meta\s+(?:name|property|itemprop)=["\']([^"\']+)["\']\s+content=["\']([^"\']+)["\']',
            content,
            re.IGNORECASE,
        )
        for meta_name, meta_val in meta_matches:
            item[meta_name] = meta_val

        meta_matches_inv = re.findall(
            r'<meta\s+content=["\']([^"\']+)["\']\s+(?:name|property|itemprop)=["\']([^"\']+)["\']',
            content,
            re.IGNORECASE,
        )
        for meta_val, meta_name in meta_matches_inv:
            item[meta_name] = meta_val

        title_match = re.search(r"<title>(.*?)</title>", content, re.IGNORECASE)
        if title_match and "title" not in item:
            item["title"] = title_match.group(1).strip()

        h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", content, re.IGNORECASE)
        if h1_match and "h1" not in item:
            clean_h1 = re.sub(r"<[^>]+>", "", h1_match.group(1)).strip()
            item["h1"] = clean_h1

        desc_match = re.search(
            r'<div\s+class=["\']desc["\'][^>]*>(.*?)</div>',
            content,
            re.DOTALL | re.IGNORECASE,
        )
        if desc_match:
            raw_desc = desc_match.group(1)
            clean_desc = re.sub(r"<br\s*/?>", " ", raw_desc)
            clean_desc = clean_desc.replace("&nbsp;", " ")
            clean_desc = re.sub(r"<[^>]+>", " ", clean_desc)
            clean_desc = re.sub(r"\s+", " ", clean_desc).strip()
            item["description"] = html.unescape(clean_desc)

        if item:
            return [item]

    return []


def load_products_from_repo():
    print(
        "1. Téléchargement rapide de l'archive ZIP"
        f" ({REPO_OWNER}/{REPO_NAME})..."
    )

    zip_bytes = None
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Python-Urllib/3.11"
        )
    }

    for branch in ["main", "master"]:
        url = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/archive/refs/heads/{branch}.zip"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as res:
                zip_bytes = res.read()
                print(f"   Archive téléchargée depuis la branche '{branch}'.")
                break
        except Exception as e:
            print(f"   Échec sur la branche '{branch}': {e}")
            continue

    if not zip_bytes:
        print("Erreur : Impossible de télécharger l'archive du dépôt source.")
        return []

    products = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        all_namelist = z.namelist()

        for zip_path in all_namelist:
            ext = os.path.splitext(zip_path)[1].lower()
            filename = os.path.basename(zip_path)

            if ext in [".html", ".htm"] and not filename.startswith("item_"):
                continue

            if "/." in zip_path or zip_path.endswith("/"):
                continue

            parts = zip_path.split("/")
            rel_path = "/".join(parts[1:]) if len(parts) > 1 else zip_path

            if ext in [".json", ".md", ".html", ".htm", ".csv", ".txt"]:
                try:
                    with z.open(zip_path) as f:
                        content = f.read().decode("utf-8", errors="ignore")
                        items = parse_item(content, rel_path)

                        default_product_url = (
                            f"https://{REPO_OWNER.lower()}.github.io/{REPO_NAME}/{rel_path}"
                        )

                        for item in items:
                            artist = get_field(
                                item,
                                [
                                    "artist",
                                    "artiste",
                                    "band",
                                    "author",
                                    "groupe",
                                    "byartist",
                                    "brand",
                                ],
                            )
                            title = get_field(
                                item,
                                [
                                    "title",
                                    "titre",
                                    "album",
                                    "name",
                                    "product_name",
                                    "h1",
                                    "og:title",
                                ],
                            )

                            if not artist and title and " - " in title:
                                t_parts = title.split(" - ", 1)
                                artist = t_parts[0].strip()
                                title = t_parts[1].strip()

                            if artist and title:
                                products.append({
                                    "artist": artist,
                                    "title": title,
                                    "format": get_field(
                                        item,
                                        ["format", "media", "support", "type", "category"],
                                        "Support d'occasion",
                                    ),
                                    "price": get_field(
                                        item, ["price", "prix", "amount"], ""
                                    ),
                                    "url": get_field(
                                        item,
                                        ["url", "link", "lien", "buy_url", "og:url"],
                                        default_product_url,
                                    ),
                                    "description": get_field(
                                        item,
                                        ["description", "body", "summary", "og:description"],
                                        "",
                                    ),
                                })
                except Exception:
                    continue

    print(f"-> {len(products)} fiches produits chargées.")
    return products


def clean_dead_links(valid_products):
    if not Path(POSTS_DIR).exists():
        return

    print("2. Nettoyage des liens morts dans les anciens articles...")
    valid_urls = {p["url"] for p in valid_products if p.get("url")}
    fallback_store_url = f"https://{REPO_OWNER.lower()}.github.io/{REPO_NAME}/"

    for post_file in Path(POSTS_DIR).glob("*.md"):
        content = post_file.read_text(encoding="utf-8")

        def link_replacer(match):
            text = match.group(1)
            url = match.group(2)

            if (
                REPO_NAME in url
                and url not in valid_urls
                and url != fallback_store_url
            ):
                print(f"   [Lien mort corrigé dans {post_file.name}] : {url}")
                return (
                    f"[{text} (Épuisé - Voir le catalogue)]({fallback_store_url})"
                )
            return match.group(0)

        new_content = re.sub(
            r"\[([^\]]+)\]\((https?://[^\)]+)\)", link_replacer, content
        )

        if new_content != content:
            post_file.write_text(new_content, encoding="utf-8")


def load_history():
    if Path(HISTORY_FILE).exists():
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(list(history), f, ensure_ascii=False, indent=2)


def generate_article_with_ai(artist, products):
    url = "https://openrouter.ai/api/v1/chat/completions"
    api_key = os.environ.get("OPENROUTER_API_KEY")

    if not api_key:
        raise RuntimeError("❌ Clé OPENROUTER_API_KEY manquante dans les secrets GitHub.")

    products_formatted = [
        {
            "titre": p.get("title"),
            "format": p.get("format"),
            "prix": p.get("price"),
            "url": p.get("url"),
            "description_fournie": p.get("description", ""),
        }
        for p in products[:10]
    ]

    artist = html.unescape(artist)

    for p in products_formatted:
        for key, value in p.items():
            if isinstance(value, str):
                p[key] = html.unescape(value)

    # --- DÉTECTION DES SUPPORTS PRÉSENTS & ROTATION SUR 30 CONSEILS COHÉRENTS ---
    detected_formats = set()
    for p in products_formatted:
        fmt = f"{p.get('format', '')} {p.get('titre', '')}".lower()
        if any(k in fmt for k in ["vinyle", "vinyl", "lp", "45t", "33t", "7\"", "12\"", "10\"", "ep", "maxi", "single"]):
            detected_formats.add("vinyl")
        if any(k in fmt for k in ["cd", "compact disc", "digipak", "jewel"]):
            detected_formats.add("cd")
        if any(k in fmt for k in ["cassette", "k7", "tape", "mc"]):
            detected_formats.add("cassette")

    tips_by_format = {
        "vinyl": [
            "[Vinyle - Pochettes] : bannir les pochettes extérieures en PVC souple dont le dégazage (outgassing) crée un voile laiteux irréversible sur le vinyle.",
            "[Vinyle - Nettoyage] : brosse carbone avant lecture ; si lavage humide (eau distillée + 1 goutte de liquide vaisselle neutre), séchage complet à l'air libre avant remise sous pochette.",
            "[Vinyle - Expédition] : toujours sortir le disque de sa pochette cartonnée avant envoi avec plaques de calage pour éviter les tranches fendues (seam splits).",
            "[Vinyle - Cire morte] : lire les matrices du runout à la lumière rasante (sans flash) pour distinguer 1/I et 0/O, ou repérer les gravures d'ingénieurs (RVG, STERLING, BG, KP).",
            "[Vinyle - Diamant] : un stylet usé (au-delà de 500 à 1000 h) ou mal réglé en force d'appui rabote irréversiblement les hautes fréquences du sillon dès les premières lectures.",
            "[Vinyle - Anti-statique] : remplacer les vieilles pochettes intérieures papier par des pochettes antistatiques (polypropylène/papier de riz) pour limiter les micro-rayures et la poussière.",
            "[Vinyle - Vitesse 45T] : sur un maxi 12\", vérifier systématiquement la vitesse (33 vs 45 tours) : une écoute trop grave ou trop lente vient souvent d'un oubli de sélecteur.",
            "[Vinyle - Voile thermique] : ne jamais laisser un disque à plat près d'une source de chaleur ou en vitrine ; un léger voilage peut devenir audible sur les cellules légères.",
        ],
        "cd": [
            "[CD - Anatomie optique] : la couche de données est juste sous l'étiquette (pas sous la face brillante). Essuyer droit du centre vers le bord (jamais en cercles, jamais d'acétone).",
            "[CD - Mastering] : se méfier de la Loudness War sur les remasters des années 2000, souvent plus compressés que les premiers pressages d'origine.",
            "[CD - Codes SID / IFPI] : distinguer le code mastering (L..., usine du glass master) du code moulé (sans L, presse d'injection) pour repérer les repressages sous licence.",
            "[CD - Disc rot / Bronzing] : sur les pressages européens PDO (1988-1993), surveiller un brunissement des dernières pistes et effectuer une extraction FLAC préventive si besoin.",
            "[CD - Micro-trous] : tenir le disque face à une source lumineuse pour détecter d'éventuels micro-trous (pinholes) dans la couche réfléchissante.",
            "[CD - Boîtiers] : retirer immédiatement les vieux carrés de mousse des anciens coffrets multi-CD (ils se désagrègent et collent au disque) et protéger les digipaks en carton.",
        ],
        "cassette": [
            "[Cassette - Patin en feutre] : contrôler la présence du pressure pad sous la fenêtre ; absent, il fait perdre les aigus mais se remplace facilement à la pince brucelle.",
            "[Cassette - Moisissure] : inspecter la tranche de la bobine et l'amorce ; une bande moisie doit être mise en quarantaine pour ne jamais contaminer les têtes et le cabestan.",
            "[Cassette - Égalisation] : vérifier si la bande est Type I (120 µs), Type II ou IV (70 µs) afin de régler correctement le sélecteur de biais/égalisation de la platine.",
            "[Cassette - Sticky-Shed] : en cas de grincement ou de dépôt brunâtre sur les guides, arrêter immédiatement la lecture pour préserver la bande magnétique.",
        ],
        "multi": [
            "[Achat - Prix réels] : se fier à l'historique des ventes réalisées (et non aux prix affichés) pour évaluer justement un pressage d'occasion.",
            "[Grading - UK vs Goldmine] : ne pas confondre le grade britannique EX (Excellent) avec le VG+ de la grille Goldmine pour éviter les mauvaises surprises à réception.",
            "[Grading - VG / Good] : le VG offre souvent le meilleur rapport écoute/prix (~25 % du NM) ; en Goldmine, « Good » signifie un bruit de fond marqué, réservé aux raretés.",
            "[Environnement - Hygrométrie] : maintenir un taux d'humidité stable entre 35 et 50 % HR (jamais en grenier ou sous-sol) pour éviter moisissures et pochettes gondolées.",
            "[Classement - Compression] : ne jamais tasser les éditions sur l'étagère ; laisser un léger jeu pour les sortir sans frotter les tranches ni déformer les pochettes.",
            "[Éditorial - Inserts & OBI] : conserver les obi, inserts, livrets et sous-pochettes imprimées à part dans une pochette neutre pour préserver leur valeur de collection.",
            "[Manipulation - Empreintes] : toujours saisir un support par la tranche et le centre sans poser les doigts sur la surface lue afin d'éviter dépôts acides et micro-rayures.",
            "[Réception - Contrôle visuel] : inspecter l'état réel à la lumière naturelle dès le déballage avant même la première écoute afin de déceler un défaut non signalé.",
            "[Stockage - Température] : éviter les écarts thermiques brusques (radiateur, voiture, soleil direct) qui fragilisent les colles, encres et matériaux plastiques.",
            "[Entretien - Platine] : un entretien régulier du matériel de lecture (nettoyage des contacts, têtes ou optique) prolonge autant la durée de vie des disques que le soin apporté aux supports.",
            "[Acoustique - Première écoute] : prendre le temps d'une écoute complète à volume modéré pour juger la dynamique réelle plutôt que de se fier uniquement à l'aspect visuel.",
            "[Archivage - Inventaire] : noter l'édition exacte, le label et l'état réel dès l'entrée en collection pour suivre l'évolution de la cote et éviter les doublons.",
        ],
    }

    # Si un seul format est détecté, on combine ses astuces dédiées + les transversales.
    # Si plusieurs formats sont mélangés (ou aucun détecté), on pioche dans les transversales.
    if len(detected_formats) == 1:
        only_fmt = next(iter(detected_formats))
        eligible_tips = tips_by_format[only_fmt] + tips_by_format["multi"]
    else:
        eligible_tips = tips_by_format["multi"]

    tip_idx = int(hashlib.md5(artist.encode("utf-8")).hexdigest()[:6], 16) % len(eligible_tips)
    selected_tip = eligible_tips[tip_idx]

    prompt = f"""Tu es un journaliste musical , collectionneur passionné et disquaire spécialisé dans les supports physiques d'occasion (vinyles, CD, cassettes audio).
Tu rédiges des articles de blog en français, immersifs, très documentés, naturels et optimisés pour le référencement naturel (SEO).
- Langue obligatoire : L'intégralité du texte (analyses, descriptions, commentaires) doit être rédigée exclusivement en français. Aucune phrase ou paragraphe entier ne doit être rédigé en anglais.
- Jargon autorisé : Conserve uniquement les anglicismes et termes techniques légitimes du vocabulaire des collectionneurs (ex. pressing, inner sleeve, jewel case, gatefold, mint, VG+, artwork, tracklist ...), mais toujours intégrés au sein de phrases françaises.
Ta mission est de rédiger un article d'expertise consacré à l'artiste ou au groupe :
{artist}

==================================================
1. DONNÉES SOURCE (FICHE(S) PRODUIT(S))
==================================================

Voici la liste EXACTE du ou des produits actuellement disponibles :

{json.dumps(products_formatted, ensure_ascii=False, indent=2)}

RÈGLE ABSOLUE :
Les données JSON ci-dessus sont ta seule source de vérité pour le matériel. Ne complète jamais une donnée absente par une supposition.

==================================================
2. FIABILITÉ ET ADAPTATION SELON L'ARTISTE
==================================================

- Artiste très connu : Axe sur sa discographie, la place de l'œuvre dans sa carrière, les anecdotes de studio ou le contexte historique réellement avéré.
- Artiste obscur ou inconnu : Ne cherche sous aucun prétexte à inventer une biographie, une discographie ou des faits historiques (règle absolue : zéro hallucination). Aborde cet enregistrement sous l'angle du mystère, de la « chîne » (digging), de la scène underground d'époque et des caractéristiques sonores du GENRE MUSICAL. Exploite uniquement les indices visuels et physiques réels (matrices, label, pressage, pochette).
- N'invente jamais : date de sortie, numéro de matrice, pays de pressage, liste des titres ou composition du groupe si l'information n'est pas dans le JSON.

==================================================
3. STYLE, TON ET LEXIQUE DISQUAIRE
==================================================

- Ton : Passionné, expert, crédible et immersif.
- Lexique d'expert : Utilise le vocabulaire technique des collectionneurs quand c'est pertinent (pressage d'époque, masterisation, matrix, gatefold, VG+, mint, dynamique sonore, digger, private press, grille Goldmine).
- Interdictions : Aucune introduction générique ou bateau d'IA ("Dans cet article", "Dans un monde de plus en plus numérique", "Il est important de noter"). Attaque directement le sujet dès la première ligne.

==================================================
4. FIDÉLITÉ AUX PRODUITS, ÉTAT ET LIENS
==================================================

- Crée UNE section H2 (`##`) pour CHAQUE produit présent dans le JSON. N'en oublie aucun et n'en invente aucun.

- Analyse la description de chaque produit dans le JSON :
  * Si elle contient des indications d'état (ex. "État pochette", "État disque", ou des grades comme VG++, EX, M-, Mint, Goldmine), tu DOIS rédiger un paragraphe d'expert disquaire analysant la qualité de conservation et d'écoute de cet exemplaire précis.
  * Si la description est très courte ou sans mention d'état, ne brode pas de faux détails techniques : oriente la présentation sur la culture du support (le charme de l'analogique, la nostalgie du pressage) et les critères de collection Goldmine.

- Pour CHAQUE produit, insère obligatoirement le lien d'achat en gras avec le titre exact du disque :

**[-> Découvrir : TITRE_DU_DISQUE](__URL_PRODUIT_0__){{:target="_blank" rel="noopener"}}**

(⚠️ Exemples d'application :
- Si le 1er produit se nomme "Besombe + Django Contre Zorro", écris :
  **[-> Découvrir : Besombe + Django Contre Zorro](__URL_PRODUIT_0__){{:target="_blank" rel="noopener"}}**
- Remplace le chiffre "0" par l'index du produit : __URL_PRODUIT_0__ pour le premier, __URL_PRODUIT_1__ pour le deuxième, etc. N'écris JAMAIS d'adresse http réelle dans le texte).

==================================================
5. SECTION CONSEILS (CONSERVATION / ENTRETIEN)
==================================================

Ajoute une section H2 (`##`) en fin d'article contenant UN SEUL conseil pratique d'expert, très concret et directement exploitable.

SUJET OBLIGATOIRE À TRAITER POUR CET ARTICLE (imposé, ne change pas de sujet) :
{selected_tip}

CONTRAINTES DE LA SECTION 5 :
- Traite UNIQUEMENT ce sujet en profondeur (4 à 6 phrases percutantes maximum).
- Explique brièvement le « pourquoi » physique, sonore ou financier pour apporter une vraie valeur ajoutée.
- Adapte naturellement le ton au contexte de l'article, sans introduction cliché et sans mentionner d'autres conseils de la banque.

==================================================
6. CONTRAINTES DE FORMATAGE MARKDOWN
==================================================

- TITRE PRINCIPAL (1ère ligne obligatoire) : Commence OBLIGATOIREMENT ta réponse par un titre accrocheur et unique précédé de `# ` (entre 50 et 70 caractères).
  * Mets en avant ce qui rend le disque unique (anecdote, rareté, pressage, état ou piège à éviter) en variant l'angle à chaque article.
  * Exemples d'angles :
    - "Pourquoi ce 45T de {artist} mérite le détour"
    - "{artist} : l'édition à ne pas rater en bac d'occasion"
    - "Ce détail à vérifier sur {artist} avant d'acheter"
    - "Pépites & pressages : zoom sur {artist}"
  * N'invente aucune info absente du JSON (date, prix, matrice).
- CORPS DE L'ARTICLE : AUCUN autre `#`, AUCUN `###`. Utilise uniquement des titres H2 (`##`) de MOINS DE 75 CARACTÈRES.
- Format de réponse : Retourne UNIQUEMENT l'article final en Markdown brut, sans bloc de code (pas de ```markdown), sans commentaire ni note introductive.
"""

    print("--- CONTENU DU JSON ENVOYÉ À L'IA ---")
    print(json.dumps(products_formatted, ensure_ascii=False, indent=2))

    candidate_models = [
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
        "nvidia/nemotron-3.5-lightning:free",
        "nvidia/nemotron-3.5-super-vl:free",
        "particle-ai/particle-1:free",
        "recursive/flint-v1.1:free",
        "openrouter/free",  # Routeur automatique vers un modèle gratuit disponible
    ]

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": f"https://github.com/{REPO_OWNER}/{REPO_NAME}",
        "X-Title": "Music Record Blog Generator",
    }

    for model_name in candidate_models:
        print(f"   -> Essai avec le modèle : {model_name}...")
        payload = json.dumps({
            "messages": [
                {
                    "role": "system",
                    "content": "Tu es un rédacteur et disquaire professionnel. Tu ne rédiges que des faits vérifiés et incontestables, sans jamais inventer d'anecdotes ou de détails fictifs.",
                },
                {"role": "user", "content": prompt},
            ],
            "model": model_name,
            "temperature": 0.2,
        }).encode("utf-8")

        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                res = json.loads(response.read().decode("utf-8"))
                content = res["choices"][0]["message"]["content"].strip()

                # 1. Nettoyage des balises Markdown (```markdown) au début/fin
                content = re.sub(r"^```markdown\s*", "", content, flags=re.MULTILINE)
                content = re.sub(r"^```\s*", "", content, flags=re.MULTILINE)
                content = re.sub(r"```$", "", content, flags=re.MULTILINE).strip()

                # 2. Remplacement automatique des URL par les vraies adresses du JSON
                for idx, p in enumerate(products_formatted):
                    placeholder = f"__URL_PRODUIT_{idx}__"
                    real_url = p.get("url", "")
                    content = content.replace(placeholder, real_url)

                if products_formatted:
                    content = content.replace("URL_EXACTE", products_formatted[0].get("url", ""))

                # 3. Contrôle de validité de la réponse
                if "User Safety" in content or len(content) < 100:
                    print(f"   ⚠️ Le modèle {model_name} a renvoyé un message de sécurité ou un texte trop court.")
                    time.sleep(3)
                    continue

                print(f"   ✅ Succès avec le modèle : {model_name} !")
                return content

        except Exception as e:
            print(f"   ❌ Échec avec {model_name} ({e})")
            time.sleep(3)
            continue

    raise RuntimeError("❌ Échec global : aucun modèle IA disponible n'a réussi à générer l'article.")


def main():
    products = load_products_from_repo()
    if not products:
        print("Aucun produit trouvé dans le dépôt source.")
        return

    clean_dead_links(products)
    history = load_history()

    grouped = {}
    for p in products:
        art = p["artist"]
        grouped.setdefault(art, []).append(p)

    target_artist = None
    target_products = []

    for artist, items in grouped.items():
        if artist not in history and len(items) >= MIN_PRODUCTS:
            target_artist = artist
            target_products = items
            break

    if not target_artist:
        print("Aucun nouvel artiste éligible à traiter aujourd'hui.")
        return

    print(
        f"3. Génération de l'article pour {target_artist} ({len(target_products)} référence(s))..."
    )
    content = generate_article_with_ai(target_artist, target_products)

    # Extraction du titre dynamique généré en 1ère ligne (# ...)
    lines = content.strip().splitlines()
    if lines and lines[0].startswith("# "):
        post_title = lines[0][2:].strip().strip('"').strip("«» ")
        content = "\n".join(lines[1:]).lstrip()
    else:
        post_title = f"{target_artist} : focus collectionneur et pressages"

    # Sécurité YAML (nettoyage des antislashs avant d'échapper les guillemets doubles)
    clean_title = html.unescape(post_title).replace('\\"', '"').replace("\\", "")
    clean_artist = html.unescape(target_artist).replace('\\"', '"').replace("\\", "")
    safe_yaml_title = clean_title.replace('"', '\\"')
    safe_yaml_artist = clean_artist.replace('"', '\\"')

    Path(POSTS_DIR).mkdir(exist_ok=True)

    today_str = datetime.now().strftime("%Y-%m-%d")
    filename = f"{POSTS_DIR}/{today_str}-{slugify(target_artist)}.md"

    # --- GÉNÉRATION DE L'IMAGE ET ÉCRITURE DE L'ARTICLE ---
    slug_artist = slugify(target_artist)
    image_filename = f"{slug_artist}.webp"
    image_rel_path = f"assets/images/posts/{image_filename}"
    image_abs_path = os.path.join(os.getcwd(), image_rel_path)

    first_p = target_products[0] if target_products else {}
    first_title = first_p.get("title", "")
    first_format = first_p.get("format", "Occasion")

    formats_list = [
        p.get("format", "") for p in target_products if isinstance(p, dict) and p.get("format")
    ]
    format_source = formats_list if formats_list else first_format

    # 1. Création de l'image WebP sur le disque
    generate_cover_image(target_artist, first_title, format_source, image_abs_path)

    # 2. Lien Markdown vers l'image (alt échappé pour éviter de casser le HTML)
    image_alt = html.escape(f"{target_artist} - {first_title} ({first_format})", quote=True)
    image_markdown = f'<img src="{{{{ site.baseurl }}}}/assets/images/posts/{image_filename}" alt="{image_alt}" style="width: 60%; min-width: 280px; max-width: 500px; height: auto; display: block; margin: 0 auto 1.5rem auto;" />\n'

    # 3. Assemblage du fichier Markdown final (Frontmatter + Image + Contenu AI)
    full_post = f"""---
layout: post
title: "{safe_yaml_title}"
artist: "{safe_yaml_artist}"
---

{image_markdown}{content}
"""

    # 4. Enregistrement
    with open(filename, "w", encoding="utf-8") as f:
        f.write(full_post)

    history.add(target_artist)
    save_history(history)
    print(f"4. Succès ! Article créé dans {filename}.")


if __name__ == "__main__":
    main()
