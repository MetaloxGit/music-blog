import csv
import io
import json
import html
import os
import re
import urllib.error
import urllib.request
import zipfile
import hashlib
import math
import os
import textwrap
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
            "badge": ImageFont.truetype(font_path, 14),
            "artist": ImageFont.truetype(font_path, 22),
            "hook": ImageFont.truetype(font_path, 28),
            "cta": ImageFont.truetype(font_path, 15),
            "vs": ImageFont.truetype(font_path, 22),
            "tag_big": ImageFont.truetype(font_path, 28),
        }

    default_font = ImageFont.load_default()
    return {
        "badge": default_font,
        "artist": default_font,
        "hook": default_font,
        "cta": default_font,
        "vs": default_font,
        "tag_big": default_font,
    }


def _draw_bold_symbol(draw, cx, cy, r, kind, bg_col, primary_col, alert_col):
    """Dessine un grand symbole musical géométrique percutant avec ombre nette."""
    kind = kind % 6
    shadow_col = tuple(max(0, c - 28) for c in bg_col)

    if kind == 0:
        # 1. Vinyle grand format + centre coloré + ombre décalée
        draw.ellipse([cx - r + 6, cy - r + 6, cx + r + 6, cy + r + 6], fill=shadow_col)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(22, 24, 30), outline=primary_col, width=4)
        for ring in range(16, r - 14, 14):
            draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], outline=(55, 60, 72), width=2)
        draw.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], fill=alert_col)
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=bg_col)

    elif kind == 1:
        # 2. Éclair / Impact musical oblique
        pts = [
            (cx + 10, cy - r),
            (cx - 22, cy - 3),
            (cx + 3, cy - 3),
            (cx - 14, cy + r),
            (cx + 24, cy - 8),
            (cx - 2, cy - 8),
        ]
        draw.polygon([(x + 6, y + 6) for (x, y) in pts], fill=shadow_col)
        draw.polygon(pts, fill=alert_col, outline=primary_col)

    elif kind == 2:
        # 3. Onde / Pulsation concentrique
        for idx, rad in enumerate([r, int(r * 0.72), int(r * 0.44)]):
            col = primary_col if idx % 2 == 0 else alert_col
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=4)
        draw.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=(255, 255, 255))

    elif kind == 3:
        # 4. Cible / Loupe de collectionneur
        draw.ellipse([cx - r + 6, cy - r + 6, cx + r + 6, cy + r + 6], fill=shadow_col)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=primary_col)
        draw.ellipse([cx - r + 12, cy - r + 12, cx + r - 12, cy + r - 12], fill=bg_col)
        draw.line([(cx - r - 6, cy), (cx + r + 6, cy)], fill=alert_col, width=4)
        draw.line([(cx, cy - r - 6), (cx, cy + r + 6)], fill=alert_col, width=4)
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=alert_col)

    elif kind == 4:
        # 5. Double croche audacieuse
        x0, y0 = cx - 16, cy + 14
        draw.ellipse([x0 - 24 + 6, y0 - 6 + 6, x0 + 6 + 6, y0 + 18 + 6], fill=shadow_col)
        draw.ellipse([x0 - 24, y0 - 6, x0 + 6, y0 + 18], fill=primary_col)
        draw.ellipse([x0 + 14, y0 - 14, x0 + 44, y0 + 10], fill=alert_col)
        draw.rectangle([x0 + 1, y0 - 44, x0 + 8, y0 + 6], fill=primary_col)
        draw.rectangle([x0 + 39, y0 - 52, x0 + 46, y0 - 2], fill=alert_col)
        draw.polygon(
            [(x0 + 1, y0 - 44), (x0 + 46, y0 - 52), (x0 + 46, y0 - 38), (x0 + 1, y0 - 30)],
            fill=(255, 255, 255),
        )

    else:
        # 6. Disque tranché en deux moitiés contrastées
        draw.pieslice([cx - r + 6, cy - r + 6, cx + r + 6, cy + r + 6], 0, 360, fill=shadow_col)
        draw.pieslice([cx - r, cy - r, cx + r, cy + r], 180, 360, fill=primary_col)
        draw.pieslice([cx - r, cy - r, cx + r, cy + r], 0, 180, fill=alert_col)
        draw.ellipse([cx - 15, cy - 15, cx + 15, cy + 15], fill=bg_col)
        draw.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=(255, 255, 255))


def _draw_eye_visual(draw, cx, cy, rx, ry, primary_col, alert_col, bg_col):
    """Concept 1 : Grand œil stylisé avec iris, pupille, éclat et pastille loupe."""
    shadow_col = tuple(max(0, c - 24) for c in bg_col)
    draw.polygon(
        [
            (cx - rx + 5, cy + 5),
            (cx - rx // 2 + 5, cy - ry + 5),
            (cx + rx // 2 + 5, cy - ry + 5),
            (cx + rx + 5, cy + 5),
            (cx + rx // 2 + 5, cy + ry + 5),
            (cx - rx // 2 + 5, cy + ry + 5),
        ],
        fill=shadow_col,
    )
    draw.polygon(
        [
            (cx - rx, cy),
            (cx - rx // 2, cy - ry),
            (cx + rx // 2, cy - ry),
            (cx + rx, cy),
            (cx + rx // 2, cy + ry),
            (cx - rx // 2, cy + ry),
        ],
        fill=(245, 246, 250),
    )
    iris_r = min(rx, ry) - 6
    draw.ellipse([cx - iris_r, cy - iris_r, cx + iris_r, cy + iris_r], fill=primary_col)
    pup_r = max(12, iris_r // 2)
    draw.ellipse([cx - pup_r, cy - pup_r, cx + pup_r, cy + pup_r], fill=bg_col)
    draw.ellipse([cx - pup_r + 4, cy - pup_r + 4, cx - 2, cy - 2], fill=(255, 255, 255))
    bx, by, br = cx + rx - 10, cy - ry + 6, 17
    draw.ellipse([bx - br, by - br, bx + br, by + br], fill=alert_col, outline=bg_col, width=2)
    draw.line([(bx - 4, by - 6), (bx - 4, by + 3)], fill=bg_col, width=3)
    draw.ellipse([bx - 6, by + 6, bx - 2, by + 10], fill=bg_col)


def _draw_label_card(draw, x0, y0, x1, y1, short_fmt, seed_byte, primary_col, alert_col, bg_col, fonts):
    """Concept 2 : Cartouche façon étiquette de bac / fiche catalogue avec code court."""
    codes = [f"RÉF. {short_fmt}", "ÉDITION 70S", "TEST ?", "MATRICE A", "PRESSAGE"]
    code_txt = codes[seed_byte % len(codes)]
    shadow_col = tuple(max(0, c - 24) for c in bg_col)

    draw.rounded_rectangle([x0 + 6, y0 + 6, x1 + 6, y1 + 6], radius=8, fill=shadow_col)
    draw.rounded_rectangle([x0, y0, x1, y1], radius=8, fill=(242, 240, 232), outline=primary_col, width=3)
    draw.rectangle([x0 + 10, y0 + 10, x1 - 10, y0 + 40], fill=bg_col)
    draw.text(((x0 + x1) // 2, y0 + 25), code_txt, fill=primary_col, font=fonts["badge"], anchor="mm")

    px, py, pr = x1 - 16, y0 + 10, 15
    draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=alert_col, outline=bg_col, width=2)
    draw.text((px, py), "!", fill=bg_col, font=fonts["badge"], anchor="mm")


def _draw_split_diagonal(draw, width, height, primary_col, alert_col, bg_col):
    """Concept 3 : Séparation diagonale franche avec accent d'alerte."""
    draw.polygon(
        [(165, 0), (width, 0), (width, 210), (75, 210)],
        fill=tuple(min(255, c + 14) for c in bg_col),
    )
    draw.line([(75, 215), (width - 18, 118)], fill=alert_col, width=6)
    draw.line([(75, 223), (width - 18, 126)], fill=primary_col, width=2)


def _draw_vs_visual(draw, cx, cy, primary_col, alert_col, bg_col, fonts):
    """Concept 4 : Deux disques géométriques côte à côte séparés par VS."""
    r = 46
    lx, rx = cx - 68, cx + 68
    shadow_col = tuple(max(0, c - 24) for c in bg_col)
    draw.ellipse([lx - r + 5, cy - r + 5, lx + r + 5, cy + r + 5], fill=shadow_col)
    draw.ellipse([rx - r + 5, cy - r + 5, rx + r + 5, cy + r + 5], fill=shadow_col)
    draw.ellipse([lx - r, cy - r, lx + r, cy + r], fill=primary_col)
    draw.ellipse([lx - 13, cy - 13, lx + 13, cy + 13], fill=bg_col)
    draw.ellipse([rx - r, cy - r, rx + r, cy + r], fill=alert_col)
    draw.ellipse([rx - 13, cy - 13, rx + 13, cy + 13], fill=bg_col)
    draw.rounded_rectangle([cx - 26, cy - 20, cx + 26, cy + 20], radius=6, fill=bg_col, outline=(255, 255, 255), width=2)
    draw.text((cx, cy), "VS", fill=(255, 255, 255), font=fonts["vs"], anchor="mm")


def _draw_crossed_claim(draw, x0, y0, x1, y1, word, primary_col, alert_col, fonts):
    """Concept 5 : Mot/mention en gros barré nettement par un trait oblique."""
    draw.text(((x0 + x1) // 2, (y0 + y1) // 2), word, fill=(255, 255, 255), font=fonts["tag_big"], anchor="mm")
    draw.line([(x0 + 8, y1 - 2), (x1 - 8, y0 + 2)], fill=alert_col, width=7)
    draw.line([(x0 + 8, y1 - 8), (x1 - 8, y0 - 4)], fill=primary_col, width=2)


def _draw_target_callout(draw, cx, cy, r, primary_col, alert_col, bg_col):
    """Concept 6 : Cadre/cercle d'indice avec flèche géométrique simple."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=alert_col, width=6)
    draw.ellipse([cx - r + 13, cy - r + 13, cx + r - 13, cy + r - 13], outline=primary_col, width=2)
    draw.line([(cx - r - 56, cy), (cx - 12, cy)], fill=primary_col, width=6)
    draw.polygon(
        [(cx - 10, cy), (cx - 28, cy - 12), (cx - 28, cy + 12)],
        fill=alert_col,
    )
    draw.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=bg_col)


def generate_cover_image(artist, title, format_name, output_path):
    """
    Génère une pochette 500x500 WebP (< 20 Ko) avec 6 concepts visuels agrandis +
    grand symbole musical, 3 couleurs max par image, accroches courtes et coin bas gauche libre.
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    artist_clean = html.unescape(artist or "Artiste Inconnu").strip()
    if isinstance(format_name, (list, tuple, set)):
        fmt_text = " ".join(str(x) for x in format_name if x)
    else:
        fmt_text = str(format_name or "")
    raw_fmt = html.unescape(fmt_text).lower()

    if "cd" in raw_fmt:
        short_fmt = "CD"
    elif "cassette" in raw_fmt or "k7" in raw_fmt:
        short_fmt = "K7"
    else:
        short_fmt = "VINYLE"

    width, height = 500, 500
    h = hashlib.md5(f"{artist_clean}|{title}".encode("utf-8")).hexdigest()

    # 3 couleurs max par image : fond sombre + couleur principale + couleur d'accent
    palettes = [
        ((14, 16, 22), (255, 204, 0), (255, 59, 92)),    # Sombre / Jaune / Rouge corail
        ((16, 14, 26), (0, 229, 255), (255, 185, 0)),   # Sombre / Cyan / Jaune
        ((14, 22, 19), (72, 245, 150), (255, 92, 53)),  # Sombre / Vert / Orange
        ((24, 14, 16), (255, 92, 64), (255, 220, 80)),  # Sombre / Orange vif / Jaune clair
    ]
    bg_col, primary_col, alert_col = palettes[int(h[0:2], 16) % len(palettes)]

    img = Image.new("RGB", (width, height), bg_col)
    draw = ImageDraw.Draw(img)
    fonts = _load_fonts()

    concept = int(h[2:4], 16) % 6
    b2 = int(h[4:6], 16)
    b3 = int(h[6:8], 16)
    symbol_kind = int(h[10:12], 16) % 6

    concept_hooks = {
        0: (
            "L'ŒIL DU CHINEUR",
            ["À VÉRIFIER", "LE DÉTAIL CLÉ", "CE QU'ON RATE"],
        ),
        1: (
            f"PRESSAGE {short_fmt}",
            ["BONNE PIOCHE ?", "PIÈGE CLASSIQUE", "VRAI OU DOUTE ?"],
        ),
        2: (
            "AVANT / APRÈS",
            ["2 ÉDITIONS", "AVANT / APRÈS", "LE GRAND ÉCART"],
        ),
        3: (
            f"DUEL {short_fmt}",
            ["LEQUEL CHOISIR ?", "MATCH SERRÉ", "QUI GAGNE ?"],
        ),
        4: (
            "IDÉE REÇUE",
            ["PAS SI SIMPLE", "FAUX RÉFLEXE", "À NUANCER"],
        ),
        5: (
            "ZONE CIBLÉE",
            ["REGARDE ICI", "INDICE CLÉ", "À NE PAS MANQUER"],
        ),
    }

    top_label, hooks_list = concept_hooks[concept]
    hook_text = hooks_list[b2 % len(hooks_list)]

    # Bandeau supérieur compact (laisse tout le bas-gauche libre)
    draw.rounded_rectangle([24, 22, 235, 56], radius=5, fill=alert_col)
    draw.text((129, 39), top_label, fill=bg_col, font=fonts["badge"], anchor="mm")

    # Nom de l'artiste sous le badge
    artist_upper = artist_clean.upper()
    if len(artist_upper) > 18:
        artist_upper = artist_upper[:16] + "…"
    draw.text((24, 74), artist_upper, fill=primary_col, font=fonts["artist"], anchor="la")

    # Grand symbole musical d'ambiance en haut à droite
    _draw_bold_symbol(draw, 428, 72, 42, symbol_kind, bg_col, primary_col, alert_col)

    # Grand dessin de concept sur la zone supérieure / droite-milieu
    if concept == 0:
        _draw_eye_visual(draw, 355, 136, 84, 44, primary_col, alert_col, bg_col)
    elif concept == 1:
        _draw_label_card(draw, 250, 102, 476, 174, short_fmt, b3, primary_col, alert_col, bg_col, fonts)
    elif concept == 2:
        _draw_split_diagonal(draw, width, height, primary_col, alert_col, bg_col)
    elif concept == 3:
        _draw_vs_visual(draw, 340, 135, primary_col, alert_col, bg_col, fonts)
    elif concept == 4:
        crossed_words = ["100% RARE", "SANS RISQUE", "TOUT PAREIL", "ÉVIDENT"]
        _draw_crossed_claim(
            draw, 235, 108, 476, 172, crossed_words[b3 % len(crossed_words)], primary_col, alert_col, fonts
        )
    else:
        _draw_target_callout(draw, 365, 134, 48, primary_col, alert_col, bg_col)

    # Encadré principal d'accroche courte (calé à droite pour garder x < 155, y > 350 vierge)
    box_x0, box_y0, box_x1, box_y1 = 158, 192, 476, 342
    panel_col = tuple(min(255, c + 14) for c in bg_col)
    draw.rounded_rectangle([box_x0, box_y0, box_x1, box_y1], radius=8, fill=panel_col, outline=primary_col, width=2)
    draw.rectangle([box_x0, box_y0 + 10, box_x0 + 8, box_y1 - 10], fill=alert_col)

    wrapped_hook = textwrap.wrap(hook_text, width=16)[:3]
    line_y = box_y0 + 26
    for line in wrapped_hook:
        draw.text(((box_x0 + box_x1) // 2 + 4, line_y), line, fill=(255, 255, 255), font=fonts["hook"], anchor="mt")
        line_y += 42

    # Bandeau bas incitatif décalé à droite (coin bas gauche x: 0..155, y: 350..500 reste libre)
    ctas = [
        "VOIR L'ANALYSE  →",
        "LIRE LE GUIDE  →",
        "TOUS LES REPÈRES  →",
    ]
    cta_label = ctas[b3 % len(ctas)]
    draw.rounded_rectangle([165, 424, 476, 468], radius=6, fill=primary_col)
    draw.text((320, 446), cta_label, fill=bg_col, font=fonts["cta"], anchor="mm")

    # Sauvegarde WebP sous 20 Ko
    quality = 45
    img.save(output_path, "WEBP", quality=quality, method=6)
    while os.path.getsize(output_path) > 19 * 1024 and quality > 15:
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

        # 📍 EXTRACTION DU BLOC DIV.DESC (État + Texte)
        desc_match = re.search(
            r'<div\s+class=["\']desc["\'][^>]*>(.*?)</div>',
            content,
            re.DOTALL | re.IGNORECASE,
        )
        if desc_match:
            raw_desc = desc_match.group(1)
            # Nettoyage des balises HTML et entités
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
        # Stop immédiat si la clé API est absente
        raise RuntimeError("❌ Clé OPENROUTER_API_KEY manquante dans les secrets GitHub.")

    # Formatage propre des données pour l'IA
    products_formatted = [
        {
            "titre": p.get("title"),
            "format": p.get("format"),
            "prix": p.get("price"),
            "url": p.get("url"),
            "description_fournie": p.get("description", "")
        }
        for p in products[:10]
    ]

    # --- NETTOYAGE DES CARACTÈRES HTML ---
    artist = html.unescape(artist)

    for p in products_formatted:
        for key, value in p.items():
            if isinstance(value, str):
                p[key] = html.unescape(value)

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

Ajoute une section H2 (`##`) en fin d'article contenant un unique conseil pratique d'expert, concret et directement exploitable, lié au(x) support(s) physique(s) musical(aux) présentés dans l'article (vinyle, CD, cassette audio) pour cet artiste.

Adapte ton approche selon ce qui figure dans l'article :
- S'il n'y a qu'un seul format : cible ce support précis et le contexte des fiches (ex. édition neuve, réédition, occasion, coffret).
- S'il y a plusieurs formats (ex. vinyle + CD ou vinyle + cassette) : soit tu choisis un angle transversal pertinent pour l'ensemble (rangement cohérent d'une discographie multi-formats, conditions d'exposition à la lumière/chaleur, vérification à la réception de plusieurs pièces), soit tu relies deux formats par un point commun concret (ex. comparer ou harmoniser l'entretien/le stockage entre galette et bande magnétique, ou la gestion des livrets/inserts selon les éditions).

Pour éviter toute répétition d'un article à l'autre :
- Choisis un angle différent des articles précédents en piochant librement dans des familles de sujets variées : manipulation et empreintes/rayures, environnement (humidité, écarts de température, soleil), organisation et classement de collection, entretien du matériel de lecture (cellule/diamant, optique laser, têtes/cabestan), préparation avant première écoute, contrôle à la réception/achat, ou préservation des éléments éditoriaux (livret, insert, obi, digipack, boîtier cristal).
- Appuie-toi sur les détails concrets des fiches produit de l'artiste (formats présents, nature des éditions, état ou particularités) plutôt que de réciter une liste d'astuces génériques.
- Explique brièvement le « pourquoi » (impact sur la durée de vie, la fiabilité de lecture ou la qualité d'écoute) pour apporter une vraie valeur ajoutée.
- Évite les tournures répétitives, les formules creuses et les introductions clichés.

==================================================
6. CONTRAINTES DE FORMATAGE MARKDOWN
==================================================

- AUCUN H1 (`#`) : Le titre principal est géré en amont. Ne génère aucun `#`.
- AUCUN H3 (`###`) : Utilise uniquement des titres H2 (`##`).
- Longueur des H2 : Tous les titres H2 doivent faire MOINS DE 75 CARACTÈRES.
- Format de réponse : Retourne UNIQUEMENT l'article final en Markdown brut, sans bloc de code (pas de ```markdown), sans commentaire ni note introductive.
"""

    print("--- CONTENU DU JSON ENVOYÉ À L'IA ---")
    print(json.dumps(products_formatted, ensure_ascii=False, indent=2))

    candidate_models = [
    # 1. Le maître incontesté en open-weights (70B) - Excellent en français et rédaction
    "meta-llama/llama-3.3-70b-instruct:free",
    
    # 2. Mastodonte MoE NVIDIA (550B total) - Très haute capacité de structuration
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    
    # 3. Modèle géant 118B - Très performant sur le suivi d'instructions complexes
    "poolside/laguna-s-2.1:free",
    
    # 4. Modèle NVIDIA 120B MoE - Rédaction longue et haute précision
    "nvidia/nemotron-3-super-120b-a12b:free",
    
    # 5. Modèle Google Gemma 31B - Très fluide pour la génération de contenu
    "google/gemma-4-31b-it:free",
    
    # 6. Modèle GLM haut de gamme - Excellent pour le texte structuré
    "z-ai/glm-5.2:free"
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
            "temperature": 0.2,  # Température très basse = réponse stricte, factuelle et sans invention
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

                # Sécurité au cas où l'IA aurait écrit "URL_EXACTE"
                if products_formatted:
                    content = content.replace("URL_EXACTE", products_formatted[0].get("url", ""))

                # 3. Contrôle de validité de la réponse
                if "User Safety" in content or len(content) < 100:
                    print(f"   ⚠️ Le modèle {model_name} a renvoyé un message de sécurité ou un texte trop court.")
                    continue

                print(f"   ✅ Succès avec le modèle : {model_name} !")
                return content

        except Exception as e:
            print(f"   ❌ Échec avec {model_name} ({e})")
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

    # Formats de tous les disques de l'artiste pour détecter le support dominant
    formats_list = [
        p.get("format", "") for p in target_products if isinstance(p, dict) and p.get("format")
    ]
    format_source = formats_list if formats_list else first_format

    # 1. Création de l'image WebP sur le disque
    generate_cover_image(target_artist, first_title, format_source, image_abs_path)


    # 2. Lien Markdown vers l'image
    image_alt = f"{target_artist} - {first_title} ({first_format})"
    image_markdown = f'<img src="{{{{ site.baseurl }}}}/assets/images/posts/{image_filename}" alt="{image_alt}" style="width: 60%; min-width: 280px; max-width: 500px; height: auto; display: block; margin: 0 auto 1.5rem auto;" />\n'

    # 3. Assemblage du fichier Markdown final (Frontmatter + Image + Contenu AI)
    full_post = f"""---
layout: post
title: "{target_artist} en vinyle ou CD collector - Astuce/Conseil de collectionneur"
artist: "{target_artist}"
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
