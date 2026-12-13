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




def _build_hooks(artist_display, short_fmt):
    """Retourne une liste variée d'accroches open loop adaptées au format."""
    return [
        f"{artist_display} :\nLe détail caché sur ce {short_fmt}…",
        f"Pourquoi ce {short_fmt} de {artist_display} intrigue ?",
        f"{artist_display} :\nL'erreur à éviter en {short_fmt}",
        f"Ce que cachent les pressages de {artist_display}…",
        f"{artist_display} :\nComment repérer le bon {short_fmt} ?",
        f"Faut-il vraiment acheter ce {short_fmt} de {artist_display} ?",
        f"{artist_display} :\nLe piège classique des collectionneurs",
        f"Pourquoi les fans s'arrachent ce {short_fmt}…",
        f"{artist_display} :\nCe que personne ne vérifie avant l'achat",
        f"Un {short_fmt} de {artist_display} pas comme les autres…",
        f"{artist_display} :\nBonne affaire ou fausse piste ?",
        f"Ce détail qui change tout sur {artist_display}…",
        f"{artist_display} :\nLe secret d'une édition réussie",
        f"Pourquoi ce pressage de {artist_display} fait parler",
        f"{artist_display} :\nÀ quoi reconnaître un vrai {short_fmt} ?",
        f"Le mystère autour de ce {short_fmt} de {artist_display}…",
        f"{artist_display} :\nCe qu'il faut savoir sur ce tirage",
        f"Pourquoi ce {short_fmt} divise les amateurs de {artist_display}",
        f"{artist_display} :\nL'indice discret sur l'étiquette…",
        f"Faux bon plan ou pépite {short_fmt} ?",
        f"{artist_display} :\nCe que dit le son sur ce {short_fmt}",
        f"Pourquoi certains évitent ce {short_fmt} de {artist_display}",
        f"{artist_display} :\nLe point clé avant de miser",
        f"Ce qui se cache derrière ce {short_fmt} de {artist_display}…",
        f"{artist_display} :\nDeux éditions, deux histoires ?",
        f"Pourquoi ce {short_fmt} attire l'œil des chineurs",
        f"{artist_display} :\nLe détail qui trahit l'édition…",
        f"Ce qu'on rate souvent sur {artist_display} en {short_fmt}",
        f"{artist_display} :\nVaut-il le coup en occasion ?",
        f"L'énigme de ce {short_fmt} signé {artist_display}…",
    ]


def _draw_music_symbol(draw, cx, cy, r, kind, bg_col, primary_col, alert_col):
    """Dessine l'un des 6 symboles musicaux géométriques à fort contraste."""
    kind = kind % 6

    if kind == 0:
        # 1. Disque en éclipse décalée
        draw.pieslice([cx - r - 8, cy - r - 10, cx + r - 8, cy + r - 10], start=90, end=270, fill=primary_col)
        draw.pieslice([cx - r + 8, cy - r + 10, cx + r + 8, cy + r + 10], start=270, end=90, fill=alert_col)
        draw.ellipse([cx - 24, cy - 24, cx + 24, cy + 24], fill=bg_col)
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(255, 255, 255))

    elif kind == 1:
        # 2. Spectre audio avec pic anormal (alerte)
        heights = [28, 52, 36, 88, 44, 66, 30]
        bar_w = 14
        gap = 8
        start_x = cx - ((len(heights) * (bar_w + gap)) // 2)
        for idx, bh in enumerate(heights):
            col = alert_col if idx == 3 else primary_col
            x0 = start_x + idx * (bar_w + gap)
            draw.rounded_rectangle([x0, cy - bh, x0 + bar_w, cy + bh], radius=4, fill=col)

    elif kind == 2:
        # 3. Vinyle + bras de lecture géométrique
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=primary_col, width=8)
        draw.ellipse([cx - r + 22, cy - r + 22, cx + r - 22, cy + r - 22], outline=primary_col, width=2)
        draw.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=alert_col)
        draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=bg_col)
        # Bras de platine
        draw.line([(cx + r - 6, cy - r + 10), (cx + 26, cy + 24)], fill=(255, 255, 255), width=6)
        draw.rectangle([cx + 16, cy + 16, cx + 34, cy + 32], fill=alert_col)

    elif kind == 3:
        # 4. Viseur / Loupe de collectionneur sur sillon
        draw.ellipse([cx - r + 8, cy - r + 8, cx + r - 8, cy + r - 8], outline=primary_col, width=5)
        draw.ellipse([cx - 46, cy - 46, cx + 46, cy + 46], outline=alert_col, width=3)
        draw.line([(cx - r, cy), (cx - 20, cy)], fill=(255, 255, 255), width=3)
        draw.line([(cx + 20, cy), (cx + r, cy)], fill=(255, 255, 255), width=3)
        draw.line([(cx, cy - r), (cx, cy - 20)], fill=(255, 255, 255), width=3)
        draw.line([(cx, cy + 20), (cx, cy + r)], fill=(255, 255, 255), width=3)
        draw.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=alert_col)

    elif kind == 4:
        # 5. Double croche dédoublée (effet glitch)
        for dx, dy, col in [(-7, -6, alert_col), (7, 6, primary_col)]:
            x0, y0 = cx + dx, cy + dy
            draw.ellipse([x0 - 44, y0 + 20, x0 - 6, y0 + 52], fill=col)
            draw.ellipse([x0 + 10, y0 + 10, x0 + 48, y0 + 42], fill=col)
            draw.rectangle([x0 - 14, y0 - 46, x0 - 6, y0 + 36], fill=col)
            draw.rectangle([x0 + 40, y0 - 56, x0 + 48, y0 + 26], fill=col)
            draw.polygon([(x0 - 14, y0 - 46), (x0 + 48, y0 - 56), (x0 + 48, y0 - 40), (x0 - 14, y0 - 30)], fill=col)

    else:
        # 6. Macaron "Pressage Studio" incliné / découpé
        draw.ellipse([cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6], fill=primary_col)
        draw.pieslice([cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6], start=315, end=45, fill=alert_col)
        draw.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=bg_col)
        draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=(255, 255, 255))



def generate_cover_image(artist, title, format_name, output_path):
    """
    Génère une pochette 500x500 WebP légère (< 20 Ko) avec un grand choix
    d'accroches open loop et de variations visuelles déterministes.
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
        default_badge = "ALERTE CD"
    elif "cassette" in raw_fmt or "k7" in raw_fmt:
        short_fmt = "K7"
        default_badge = "RARE K7"
    else:
        short_fmt = "VINYLE"
        default_badge = "GUIDE VINYLE"

    width, height = 500, 500
    h = hashlib.md5(f"{artist_clean}|{title}".encode("utf-8")).hexdigest()

    themes = [
        ((14, 16, 22), (255, 204, 0), (255, 59, 92)),     # Noir / Jaune Or / Rouge Corail
        ((18, 12, 28), (0, 235, 255), (255, 190, 0)),     # Violet Nuit / Cyan / Jaune
        ((12, 22, 20), (80, 255, 155), (255, 95, 50)),    # Vert Sombre / Menthe Néon / Orange
        ((24, 14, 14), (255, 85, 55), (255, 225, 90)),    # Bordeaux Nuit / Orange Vif / Jaune Clair
        ((14, 18, 28), (255, 120, 180), (0, 225, 210)),   # Bleu Nuit / Rose / Turquoise
        ((22, 20, 14), (255, 175, 40), (120, 210, 255)),   # Brun Sépia / Ambre / Bleu Ciel
    ]
    bg_col, primary_col, alert_col = themes[int(h[0:2], 16) % len(themes)]

    img = Image.new("RGB", (width, height), bg_col)
    draw = ImageDraw.Draw(img)

    # Grille discrète (espacement variable selon le hash)
    step = 40 if int(h[2:4], 16) % 2 == 0 else 50
    grid_col = tuple(min(255, c + 14) for c in bg_col)
    for x in range(0, width, step):
        draw.line([(x, 0), (x, height)], fill=grid_col, width=1)
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=grid_col, width=1)

    # Symbole musical varié (6 variantes géométriques)
    symbol_kind = int(h[14:16], 16) % 6
    _draw_music_symbol(draw, 365, 125, 82, symbol_kind, bg_col, primary_col, alert_col)


    try:
        font_tag = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
        font_hook = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 30)
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 16)
    except Exception:
        font_tag = font_hook = font_sub = ImageFont.load_default()

    # Badge supérieur varié (format + numéro de dossier ou tag)
    dossier_num = (int(h[4:6], 16) % 89) + 10
    extra_tags = [default_badge, f"DOSSIER #{dossier_num}", "À VÉRIFIER", "CÔTÉ CHINE"]
    top_badge = extra_tags[int(h[6:8], 16) % len(extra_tags)]
    draw.rounded_rectangle([32, 34, 225, 68], radius=4, fill=alert_col)
    draw.text((128, 51), top_badge, fill=(10, 10, 10), font=font_tag, anchor="mm")

    # Sélection parmi 30 accroches open loop
    artist_display = artist_clean.upper()
    if len(artist_display) > 20:
        artist_display = artist_display[:18] + "…"

    hooks = _build_hooks(artist_display, short_fmt)
    hook_idx = int(h[8:12], 16) % len(hooks)
    chosen_hook = hooks[hook_idx]

    lines = []
    for raw_line in chosen_hook.split("\n"):
        lines.extend(textwrap.wrap(raw_line, width=21))
    lines = lines[:4]

    box_top = 185
    box_bottom = 395
    draw.rounded_rectangle([32, box_top, 468, box_bottom], radius=8, fill=(24, 27, 36), outline=(55, 62, 78), width=1)
    draw.rectangle([32, box_top + 12, 40, box_bottom - 12], fill=primary_col)

    y_text = box_top + 32
    for i, line in enumerate(lines):
        col = primary_col if i == 0 else (255, 255, 255)
        draw.text((58, y_text), line, fill=col, font=font_hook, anchor="la")
        y_text += 41

    # Bandeau bas avec légère variation du CTA
    ctas = [
        "VOIR L'ANALYSE & LES ASTUCES  →",
        "DÉCOUVRIR LES REPÈRES CLÉS  →",
        "LIRE LE GUIDE COLLECTIONNEUR  →",
        "CHECKER LES DÉTAILS DU DISQUE  →",
    ]
    cta_text = ctas[int(h[12:14], 16) % len(ctas)]
    draw.rounded_rectangle([32, 422, 468, 466], radius=6, fill=primary_col)
    draw.text((250, 444), cta_text, fill=(12, 14, 18), font=font_sub, anchor="mm")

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
