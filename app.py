import datetime
import glob
import hashlib
import hmac
import io
import json
import os
import re
import time
import urllib.request
import zipfile
import streamlit as st
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageEnhance, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

st.set_page_config(
    page_title="Kardio • Social Card Studio",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ==========================================
# AUTENTICAZIONE CON PASSWORD (SECRETS / ENV)
# ==========================================
def check_password() -> bool:
    """Mostra una schermata di login pulita leggendo la password da st.secrets o variabili d'ambiente."""
    if st.session_state.get("authenticated", False):
        return True

    try:
        correct_password = st.secrets.get("APP_PASSWORD") or os.environ.get("APP_PASSWORD")
    except Exception:
        correct_password = os.environ.get("APP_PASSWORD")

    if not correct_password:
        st.error("Password non configurata. Imposta `APP_PASSWORD` nei Secrets.")
        return False

    st.markdown("<div style='max-width: 420px; margin: 4rem auto 0 auto;'>", unsafe_allow_html=True)
    st.title("Kardio • Accesso")
    st.caption("Inserisci la password per aprire lo studio grafico.")

    with st.form("login_form"):
        pwd_input = st.text_input("Password", type="password", placeholder="••••••••")
        submitted = st.form_submit_button("Entra in Kardio", type="primary", width="stretch")

        if submitted:
            if hmac.compare_digest(pwd_input.encode("utf-8"), str(correct_password).encode("utf-8")):
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                time.sleep(1.5)  # rallenta i tentativi ripetuti
                st.error("Password non corretta.")

    st.markdown("</div>", unsafe_allow_html=True)
    return False


if not check_password():
    st.stop()


# ==========================================
# CSS RESPONSIVE (DESKTOP, TABLET, SMARTPHONE)
# ==========================================
st.markdown(
    """
    <style>
    /* Spazio superiore sufficiente per la barra di Streamlit / Hugging Face */
    .block-container {
        padding-top: 3.6rem !important;
        padding-bottom: 1.5rem !important;
        padding-left: 1.4rem !important;
        padding-right: 1.4rem !important;
        max-width: 1400px;
    }

    /* Tab che vanno a capo su schermi piccoli invece di tagliarsi */
    .stTabs [data-baseweb="tab-list"] {
        flex-wrap: wrap;
        gap: 6px;
    }
    .stTabs [data-baseweb="tab"] {
        height: auto;
        padding: 8px 12px;
        font-size: 0.92rem;
        border-radius: 6px;
    }

    /* Pulsanti touch-friendly */
    .stButton > button, .stDownloadButton > button {
        min-height: 46px !important;
        font-weight: 600 !important;
        border-radius: 8px !important;
    }

    /* Riquadro File Uploader ottimizzato per tocco su mobile */
    [data-testid="stFileUploader"] section {
        padding: 0.85rem !important;
        min-height: 64px !important;
    }
    [data-testid="stFileUploader"] button {
        min-height: 44px !important;
        padding: 0.45rem 1rem !important;
        width: 100% !important;
        background-color: #E11D48 !important;
        color: #FFFFFF !important;
        border: none !important;
        font-weight: 600 !important;
    }

    /* Anteprima contenuta così si vede tutta la card (incluso il footer) senza scroll */
    [data-testid="stImage"] img {
        max-height: 60vh;
        width: auto !important;
        max-width: 100% !important;
        margin: 0 auto;
        display: block;
        border-radius: 8px;
        box-shadow: 0 6px 20px rgba(0,0,0,0.25);
    }

    /* Tablet */
    @media (max-width: 1024px) {
        .block-container {
            padding-top: 3.4rem !important;
            padding-left: 0.9rem !important;
            padding-right: 0.9rem !important;
        }
        [data-testid="stImage"] img {
            max-height: 50vh;
        }
    }

    /* Smartphone */
    @media (max-width: 768px) {
        .block-container {
            padding-top: 3.2rem !important;
            padding-left: 0.65rem !important;
            padding-right: 0.65rem !important;
        }
        h1 {
            font-size: 1.4rem !important;
            margin-bottom: 0.3rem !important;
        }
        h2, h3 {
            font-size: 1.15rem !important;
        }
        [data-testid="column"] {
            width: 100% !important;
            flex: 1 1 100% !important;
            min-width: 100% !important;
        }
        .stTabs [data-baseweb="tab"] {
            flex: 1 1 45%;
            justify-content: center;
            font-size: 0.85rem;
            padding: 7px 8px;
        }
        [data-testid="stImage"] img {
            max-height: 44vh;
        }
    }

    /* Nasconde solo l'icona di GitHub nella toolbar superiore */
    [data-testid="stToolbar"] a[href*="github"],
    [data-testid="stToolbar"] [title*="GitHub" i],
    [data-testid="stToolbar"] [aria-label*="GitHub" i],
    [data-testid="stToolbar"] *:has(> a[href*="github"]),
    [data-testid="stToolbar"] *:has(> [title*="GitHub" i]),
    [data-testid="stToolbar"] *:has(> [aria-label*="GitHub" i]),
    [data-testid="stToolbarActions"] > div:nth-child(4) {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ==========================================
# GESTIONE STATO E BRAND KIT (SESSION STATE)
# ==========================================
LAYOUT_OPTIONS = [
    "Ritratti / Cerchi in riga",
    "Ritratti / Cerchi in colonna",
    "Ritratti / Cerchi ad arco superiore",
    "Ritratti / Cerchi ad arco inferiore",
    "Collage a tutta larghezza (basso)",
    "Collage a tutta larghezza (alto)",
    "Righe orizzontali a tutta larghezza (basso)",
    "Righe orizzontali a tutta larghezza (alto)",
]

LEGACY_LAYOUT_MAP = {
    "Orizzontale": "Ritratti / Cerchi in riga",
    "Verticale": "Ritratti / Cerchi in colonna",
    "Semicerchio (arco superiore)": "Ritratti / Cerchi ad arco superiore",
    "Semicerchio (arco inferiore)": "Ritratti / Cerchi ad arco inferiore",
}

DEFAULT_STATE = {
    "template": "Dichiarazione / Citazione",
    "kicker": "Aggiornamento • Focus",
    "big_number": "+42%",
    "headline": "Trasforma ogni idea in una *card visiva* pronta per i social in pochi secondi.",
    "subtext": "Personalizza testi, colori, foto e formati per comunicare con chiarezza su ogni canale.",
    "author": "Nome Autore • Brand o Progetto",
    "headline_banner": False,
    "headline_banner_bg": "#FACC15",
    "headline_banner_text": "#111827",
    "headline_banner_full_width": False,
    "headline_banner_pad_x": 32,
    "headline_banner_pad_y": 18,
    "size_headline": 64,
    "size_subtext": 34,
    "size_kicker": 28,
    "size_number": 140,
    "size_author": 28,
    "padding": 85,
    "line_spacing": 1.22,
    "bar_width": 22,
    "horizontal_align": "Sinistra",
    "vertical_align": "Centrato",
    "horizontal_offset": 0,
    "vertical_offset": 0,
    "text_shadow": True,
    "logo_height": 95,
    "logo_position": "In basso a destra",
    "subject_size": 220,
    "subject_gap": 28,
    "subject_border": 6,
    "subject_zoom": 1.20,
    "subject_crop_x": 0.50,
    "subject_crop_y": 0.35,
    "subject_shape": "Cerchio",
    "subject_side_by_side": True,
    "subject_layout": "Ritratti / Cerchi in riga",
    "subject_arc_depth": 70,
    "subject_position": "Sopra i testi",
    "collage_reserve_footer": True,
    "footer_band_height": 200,
    "bg_fill_above": True,
    "s1_dx": 0,
    "s1_dy": 0,
    "s1_cy": 0.35,
    "s2_dx": 0,
    "s2_dy": 0,
    "s2_cy": 0.35,
    "s3_dx": 0,
    "s3_dy": 0,
    "s3_cy": 0.35,
    "bg_color": "#18181B",
    "accent_color": "#E11D48",
    "text_color": "#FAFAFA",
    "show_footer_line": True,
    "footer_line_width_pct": 100,
    "footer_line_thickness": 4,
    "bg_overlay_opacity": 0.75,
    "bg_fit_width": False,
    "bg_offset_y": 0.50,
    "mobile_preview_top": False,
    "bg_contrast": 1.1,
    "bg_grayscale": False,
    "bg_zoom": 1.0,
    "bg_offset_x": 0.5,
    "autosave_images": True,
}


def reset_to_defaults():
    safe_snapshot("Prima di: Ripristina testi e colori di esempio")
    for k, v in DEFAULT_STATE.items():
        if k != "autosave_images":
            st.session_state[k] = v


# Riassegnare ogni chiave evita che Streamlit cancelli i valori dei widget nascosti
for _k, _v in DEFAULT_STATE.items():
    st.session_state[_k] = st.session_state.get(_k, _v)

if st.session_state.get("subject_layout") in LEGACY_LAYOUT_MAP:
    st.session_state["subject_layout"] = LEGACY_LAYOUT_MAP[st.session_state["subject_layout"]]


def apply_quick_layout_preset(preset_name: str):
    """Applica con un clic uno dei 3 layout preimpostati (eseguita tramite on_click)."""
    safe_snapshot(f"Prima di: stile {preset_name}")
    # Riparte dai valori di stile predefiniti, senza toccare testi, logo e opzioni di vista
    keep = {"kicker", "big_number", "headline", "subtext", "author", "logo_height", "logo_position", "mobile_preview_top", "autosave_images"}
    for k, v in DEFAULT_STATE.items():
        if k not in keep:
            st.session_state[k] = v

    if preset_name == "Editoriale Classico":
        st.session_state["template"] = "Dichiarazione / Citazione"
        st.session_state["bar_width"] = 22
        st.session_state["headline_banner"] = False
        st.session_state["horizontal_align"] = "Sinistra"
        st.session_state["vertical_align"] = "Centrato"
        st.session_state["vertical_offset"] = 0
        st.session_state["size_headline"] = 64
        st.session_state["line_spacing"] = 1.22
        st.session_state["show_footer_line"] = True
        st.session_state["bg_color"] = "#18181B"
        st.session_state["accent_color"] = "#E11D48"
        st.session_state["text_color"] = "#FAFAFA"
        st.session_state["bg_overlay_opacity"] = 0.75
        st.session_state["bg_fit_width"] = False
        st.session_state["bg_offset_y"] = 0.50
        st.session_state["subject_layout"] = "Ritratti / Cerchi in riga"
        st.session_state["subject_shape"] = "Cerchio"
        st.session_state["subject_size"] = 220
        st.session_state["subject_gap"] = 28
        st.session_state["text_shadow"] = True

    elif preset_name == "Rassegna Stampa / Collage":
        st.session_state["template"] = "Notizia / Flash"
        # Svuota solo i testi di esempio: quelli scritti dall'utente restano
        for k in ("kicker", "subtext", "author"):
            if st.session_state.get(k) == DEFAULT_STATE[k]:
                st.session_state[k] = ""
        st.session_state["bar_width"] = 0
        st.session_state["padding"] = 55
        st.session_state["headline_banner"] = True
        st.session_state["headline_banner_bg"] = "#FACC15"
        st.session_state["headline_banner_text"] = "#111827"
        st.session_state["headline_banner_full_width"] = False
        st.session_state["headline_banner_pad_x"] = 34
        st.session_state["headline_banner_pad_y"] = 16
        st.session_state["size_headline"] = 50
        st.session_state["line_spacing"] = 1.15
        st.session_state["horizontal_align"] = "Centrato"
        st.session_state["vertical_align"] = "Centrato"
        st.session_state["vertical_offset"] = 0
        st.session_state["show_footer_line"] = False
        st.session_state["bg_color"] = "#18181B"
        st.session_state["accent_color"] = "#E11D48"
        st.session_state["text_color"] = "#FAFAFA"
        st.session_state["bg_overlay_opacity"] = 0.0
        st.session_state["bg_fit_width"] = True
        st.session_state["bg_offset_y"] = 0.0
        st.session_state["subject_layout"] = "Collage a tutta larghezza (basso)"
        st.session_state["subject_size"] = 430
        st.session_state["subject_gap"] = 6
        st.session_state["collage_reserve_footer"] = True
        st.session_state["logo_position"] = "In basso a destra"
        st.session_state["logo_height"] = 95
        st.session_state["text_shadow"] = False

    elif preset_name == "Card Dato / Statistica":
        st.session_state["template"] = "Dato & Numeri"
        st.session_state["bar_width"] = 22
        st.session_state["headline_banner"] = False
        st.session_state["size_number"] = 155
        st.session_state["size_headline"] = 54
        st.session_state["horizontal_align"] = "Centrato"
        st.session_state["vertical_align"] = "Centrato"
        st.session_state["vertical_offset"] = 0
        st.session_state["show_footer_line"] = True
        st.session_state["bg_color"] = "#0F172A"
        st.session_state["accent_color"] = "#38BDF8"
        st.session_state["text_color"] = "#F8FAFC"
        st.session_state["bg_overlay_opacity"] = 0.78
        st.session_state["bg_fit_width"] = False
        st.session_state["text_shadow"] = True


KIT_RANGES = {
    "headline_banner_pad_x": (8, 90),
    "headline_banner_pad_y": (4, 60),
    "size_headline": (28, 130),
    "size_subtext": (18, 70),
    "size_kicker": (14, 55),
    "size_number": (60, 240),
    "size_author": (16, 55),
    "padding": (0, 180),
    "line_spacing": (1.0, 1.6),
    "bar_width": (0, 60),
    "horizontal_offset": (-350, 350),
    "vertical_offset": (-650, 650),
    "logo_height": (40, 450),
    "subject_size": (100, 1080),
    "subject_gap": (0, 90),
    "subject_border": (0, 18),
    "subject_zoom": (1.0, 2.5),
    "subject_crop_x": (0.0, 1.0),
    "subject_crop_y": (0.0, 1.0),
    "subject_arc_depth": (20, 220),
    "footer_band_height": (0, 500),
    "bg_contrast": (0.5, 2.0),
    "bg_zoom": (1.0, 2.5),
    "bg_offset_x": (0.0, 1.0),
    "s1_dx": (-400, 400),
    "s1_dy": (-400, 400),
    "s1_cy": (0.0, 1.0),
    "s2_dx": (-400, 400),
    "s2_dy": (-400, 400),
    "s2_cy": (0.0, 1.0),
    "s3_dx": (-400, 400),
    "s3_dy": (-400, 400),
    "s3_cy": (0.0, 1.0),
    "footer_line_width_pct": (10, 100),
    "footer_line_thickness": (1, 20),
    "bg_overlay_opacity": (0.0, 0.95),
    "bg_offset_y": (0.0, 1.0),
}

KIT_CHOICES = {
    "template": ["Dichiarazione / Citazione", "Dato & Numeri", "Notizia / Flash"],
    "horizontal_align": ["Sinistra", "Centrato", "Destra"],
    "vertical_align": ["Centrato", "In alto", "In basso"],
    "logo_position": ["In basso a destra", "In basso a sinistra", "In alto a sinistra", "In alto a destra"],
    "subject_shape": ["Cerchio", "Quadrato", "Originale"],
    "subject_layout": LAYOUT_OPTIONS,
    "subject_position": ["Sopra i testi", "Sotto i testi"],
}


def validate_kit_value(key: str, value):
    """Restituisce il valore nel tipo e nell'intervallo corretti, oppure solleva ValueError."""
    default = DEFAULT_STATE[key]
    if key in KIT_CHOICES:
        valid = value in KIT_CHOICES[key]
    elif isinstance(default, bool):
        valid = isinstance(value, bool)
    elif key in KIT_RANGES:
        valid = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
        if valid:
            low, high = KIT_RANGES[key]
            return type(default)(min(high, max(low, value)))
    elif isinstance(default, str) and default.startswith("#"):
        valid = isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) is not None
    elif isinstance(default, str):
        valid = isinstance(value, str)
    else:
        valid = False
    if not valid:
        raise ValueError(f"valore non valido per '{key}'")
    return value


def apply_brand_kit(data: dict):
    if not isinstance(data, dict):
        raise ValueError("il Brand Kit deve essere un oggetto JSON")
    data = dict(data)
    if "subject_circle" in data and "subject_shape" not in data:
        data["subject_shape"] = "Cerchio" if data["subject_circle"] else "Originale"
    if isinstance(data.get("subject_layout"), str):
        data["subject_layout"] = LEGACY_LAYOUT_MAP.get(data["subject_layout"], data["subject_layout"])
    # Valida tutto prima di applicare: un kit errato non lascia modifiche a metà
    clean = {k: validate_kit_value(k, data[k]) for k in DEFAULT_STATE if k in data}
    if "subject_crop_y" in clean:
        for k in ("s1_cy", "s2_cy", "s3_cy"):
            clean.setdefault(k, clean["subject_crop_y"])
    for k, v in clean.items():
        st.session_state[k] = v


def handle_restore_kit():
    uploaded_kit = st.session_state.get("kit_uploader")
    if uploaded_kit is not None:
        try:
            uploaded_kit.seek(0)
            raw_bytes = uploaded_kit.read()
            kit_data = json.loads(raw_bytes.decode("utf-8-sig"))
            safe_snapshot("Prima di: Ripristina da file")
            apply_brand_kit(kit_data)
            st.session_state["kit_status"] = ("success", "Brand Kit ripristinato dal file.")
        except Exception as e:
            st.session_state["kit_status"] = ("error", f"File JSON non valido: {e}")


def handle_restore_kit_text():
    raw_json = st.session_state.get("kit_text_input", "").strip()
    if raw_json:
        try:
            kit_data = json.loads(raw_json)
            safe_snapshot("Prima di: Ripristina da testo")
            apply_brand_kit(kit_data)
            st.session_state["kit_status"] = ("success", "Brand Kit ripristinato dal testo JSON.")
        except Exception as e:
            st.session_state["kit_status"] = ("error", f"Testo JSON non valido: {e}")


def handle_apply_palette(bg_p: str, acc_p: str, txt_p: str):
    safe_snapshot("Prima di: Applica palette")
    st.session_state["bg_color"] = bg_p
    st.session_state["accent_color"] = acc_p
    st.session_state["text_color"] = txt_p


def export_brand_kit_json(include_texts: bool = False) -> str:
    kit_keys = [
        "template",
        "author",
        "headline_banner",
        "headline_banner_bg",
        "headline_banner_text",
        "headline_banner_full_width",
        "headline_banner_pad_x",
        "headline_banner_pad_y",
        "size_headline",
        "size_subtext",
        "size_kicker",
        "size_number",
        "size_author",
        "padding",
        "line_spacing",
        "bar_width",
        "horizontal_align",
        "vertical_align",
        "horizontal_offset",
        "vertical_offset",
        "text_shadow",
        "logo_height",
        "logo_position",
        "subject_size",
        "subject_gap",
        "subject_border",
        "subject_zoom",
        "subject_crop_x",
        "subject_crop_y",
        "subject_shape",
        "subject_side_by_side",
        "subject_layout",
        "subject_arc_depth",
        "subject_position",
        "collage_reserve_footer",
        "footer_band_height",
        "bg_fill_above",
        "bg_color",
        "accent_color",
        "text_color",
        "bg_overlay_opacity",
        "bg_fit_width",
        "bg_offset_y",
        "show_footer_line",
        "footer_line_width_pct",
        "footer_line_thickness",
    ]
    if include_texts:
        kit_keys = ["kicker", "big_number", "headline", "subtext"] + kit_keys
    payload = {k: st.session_state.get(k, DEFAULT_STATE[k]) for k in kit_keys}
    return json.dumps(payload, indent=2, ensure_ascii=False)


# ==========================================
# GESTIONE FONT TRUETYPE
# ==========================================
@st.cache_resource(ttl=600, show_spinner=False)
def ensure_fonts():
    os.makedirs("fonts", exist_ok=True)
    font_files = {
        "bold": (
            "fonts/Montserrat-Bold.ttf",
            "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf",
        ),
        "regular": (
            "fonts/Inter-Regular.ttf",
            "https://github.com/google/fonts/raw/main/ofl/inter/Inter%5Bopsz%2Cwght%5D.ttf",
        ),
    }
    paths = {}
    for style, (local_path, url) in font_files.items():
        if not os.path.exists(local_path) or os.path.getsize(local_path) < 10000:
            try:
                with urllib.request.urlopen(url, timeout=10) as response:
                    payload = response.read()
                with open(local_path + ".tmp", "wb") as handle:
                    handle.write(payload)
                os.replace(local_path + ".tmp", local_path)
            except Exception as e:
                print(f"Font non scaricato ({local_path}): {e}")
        paths[style] = local_path
    return paths


def load_font(size: int, bold: bool = False):
    paths = ensure_fonts()
    target = paths["bold"] if bold else paths["regular"]
    size = max(12, int(size))

    candidates = [
        target,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "arialbd.ttf" if bold else "arial.ttf",
    ]

    for path in candidates:
        if os.path.exists(path) or not path.startswith("/"):
            try:
                font = ImageFont.truetype(path, size)
                try:
                    font.set_variation_by_axes([700 if bold else 400])
                except Exception:
                    pass
                return font
            except Exception:
                continue

    return ImageFont.load_default(size=size)


# ==========================================
# MOTORE GRAFICO PILLOW (CON CACHE ANTI-CRASH RAM)
# ==========================================
@st.cache_data(max_entries=16, show_spinner=False)
def _decode_image_bytes(raw_bytes: bytes, max_side: int) -> Image.Image | None:
    """Decodifica e ridimensiona subito l'immagine in RAM."""
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img = ImageOps.exif_transpose(img)
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return img.convert("RGBA")
    except Exception:
        return None


def open_uploaded_image(source, max_side: int = 1600) -> Image.Image | None:
    """Accetta sia UploadedFile di Streamlit sia bytes."""
    if source is None:
        return None
    try:
        if isinstance(source, (bytes, bytearray)):
            raw_bytes = bytes(source)
        else:
            raw_bytes = source.getvalue()
        if not raw_bytes:
            return None
        return _decode_image_bytes(raw_bytes, max_side=max_side)
    except Exception:
        return None


def hex_to_rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def fit_cover(
    image: Image.Image,
    target_w: int,
    target_h: int,
    offset_x: float = 0.5,
    offset_y: float = 0.5,
    zoom: float = 1.0,
) -> Image.Image:
    base_ratio = max(target_w / image.width, target_h / image.height)
    ratio = base_ratio * max(1.0, zoom)
    new_w = int(image.width * ratio)
    new_h = int(image.height * ratio)
    resized = image.resize((new_w, new_h), Image.Resampling.LANCZOS)

    max_left = max(0, new_w - target_w)
    max_top = max(0, new_h - target_h)
    left = int(max_left * offset_x)
    top = int(max_top * offset_y)
    return resized.crop((left, top, left + target_w, top + target_h))


def fit_width_canvas(
    image: Image.Image,
    target_w: int,
    target_h: int,
    bg_color: str,
    offset_y: float = 0.0,
    zoom: float = 1.0,
) -> Image.Image:
    canvas = Image.new("RGBA", (target_w, target_h), bg_color)
    h_scale = max(1.0, target_h / float(target_w))
    base_ratio = (target_w / image.width) * (h_scale ** 0.72)
    ratio = base_ratio * max(1.0, zoom)
    new_w = int(image.width * ratio)
    new_h = int(image.height * ratio)
    resized = image.resize((new_w, new_h), Image.Resampling.LANCZOS)

    x = (target_w - new_w) // 2
    if new_h <= target_h:
        y = int((target_h - new_h) * offset_y)
    else:
        y = -int((new_h - target_h) * offset_y)
    canvas.paste(resized, (x, y), resized)
    return canvas


def draw_text_with_optional_shadow(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: str,
    shadow: bool = False,
    shadow_offset: int = 3,
):
    x, y = xy
    if shadow:
        draw.text((x + shadow_offset, y + shadow_offset), text, font=font, fill=(0, 0, 0, 175))
    draw.text((x, y), text, font=font, fill=fill)


def _parse_highlight_segments(text: str) -> list[tuple[str, bool]]:
    """Divide il testo in segmenti (testo_pulito, is_highlighted) gestendo *parola* o *più parole*."""
    if not text:
        return []
    parts = re.split(r"(\*[^*]+\*)", text)
    segments = []
    for part in parts:
        if not part:
            continue
        if len(part) >= 2 and part.startswith("*") and part.endswith("*"):
            segments.append((part[1:-1], True))
        else:
            segments.append((part.replace("*", ""), False))
    return segments


def _tokenize_highlighted_words(text: str) -> list[list[tuple[str, bool]]]:
    """Restituisce una lista di parole; ogni parola è una lista di sub-segmenti (testo, is_highlighted)."""
    if not text:
        return []
    segments = _parse_highlight_segments(text)
    words: list[list[tuple[str, bool]]] = []
    current_word: list[tuple[str, bool]] = []

    for seg_text, is_hl in segments:
        chunks = re.split(r"(\s+)", seg_text)
        for ch in chunks:
            if not ch:
                continue
            if ch.isspace():
                if current_word:
                    words.append(current_word)
                    current_word = []
                words.extend([None] * ch.count("\n"))  # None = a capo voluto
            else:
                current_word.append((ch, is_hl))

    if current_word:
        words.append(current_word)
    return words


def wrap_highlighted_words(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int
) -> list[tuple[list, int]]:
    """Divide il testo in righe (parole, larghezza), rispettando gli a capo."""
    space_w = draw.textbbox((0, 0), " ", font=font)[2]
    lines = []
    current_line = []
    current_w = 0
    for word_segs in _tokenize_highlighted_words((text or "").strip()):
        if word_segs is None:
            lines.append((current_line, current_w))
            current_line, current_w = [], 0
            continue
        clean_w = "".join(t for t, _ in word_segs)
        w_width = draw.textbbox((0, 0), clean_w, font=font)[2]
        if current_line and (current_w + space_w + w_width > max_width):
            lines.append((current_line, current_w))
            current_line, current_w = [word_segs], w_width
        else:
            current_w += (space_w if current_line else 0) + w_width
            current_line.append(word_segs)
    if current_line:
        lines.append((current_line, current_w))
    return lines


def measure_highlighted_text_metrics(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    line_spacing: float = 1.2,
) -> tuple[int, int]:
    """Restituisce (altezza_totale, larghezza_massima_riga)."""
    if not text:
        return 0, 0
    lines = wrap_highlighted_words(draw, text, font, max_width)
    bbox = draw.textbbox((0, 0), "Ag", font=font)
    line_h = int((bbox[3] - bbox[1]) * line_spacing)
    max_line_w = max((w for _, w in lines), default=0)
    return len(lines) * line_h, max_line_w


def measure_highlighted_text_height(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    line_spacing: float = 1.2,
) -> int:
    h, _ = measure_highlighted_text_metrics(draw, text, font, max_width, line_spacing)
    return h


def draw_highlighted_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: int,
    y: int,
    font: ImageFont.FreeTypeFont,
    base_color: str,
    highlight_color: str,
    max_width: int,
    line_spacing: float = 1.2,
    align: str = "Sinistra",
    shadow: bool = False,
    shadow_offset: int = 3,
    force_single_color: bool = False,
) -> int:
    lines = wrap_highlighted_words(draw, text, font, max_width)
    space_w = draw.textbbox((0, 0), " ", font=font)[2]

    bbox = draw.textbbox((0, 0), "Ag", font=font)
    line_h = int((bbox[3] - bbox[1]) * line_spacing)

    for line_words, line_w in lines:
        if align == "Centrato":
            cursor_x = x + max(0, (max_width - line_w) // 2)
        elif align == "Destra":
            cursor_x = x + max(0, max_width - line_w)
        else:
            cursor_x = x

        for w_idx, word_segs in enumerate(line_words):
            for seg_text, is_hl in word_segs:
                color = base_color if force_single_color else (highlight_color if is_hl else base_color)
                draw_text_with_optional_shadow(
                    draw,
                    (cursor_x, y),
                    seg_text,
                    font=font,
                    fill=color,
                    shadow=shadow,
                    shadow_offset=shadow_offset,
                )
                seg_w = draw.textbbox((0, 0), seg_text, font=font)[2]
                cursor_x += seg_w
            if w_idx < len(line_words) - 1:
                cursor_x += space_w
        y += line_h

    return y


def draw_highlighted_single_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    base_x: int,
    y: int,
    box_w: int,
    font: ImageFont.FreeTypeFont,
    base_color: str,
    highlight_color: str,
    align: str = "Sinistra",
    shadow: bool = False,
    shadow_offset: int = 3,
):
    """Disegna una singola riga di testo supportando *parola* evidenziata tra asterischi."""
    segments = _parse_highlight_segments(text)
    clean_full = "".join(s for s, _ in segments)
    tw = draw.textbbox((0, 0), clean_full, font=font)[2]

    if align == "Centrato":
        cursor_x = base_x + max(0, (box_w - tw) // 2)
    elif align == "Destra":
        cursor_x = base_x + max(0, box_w - tw)
    else:
        cursor_x = base_x

    for seg_text, is_hl in segments:
        color = highlight_color if is_hl else base_color
        draw_text_with_optional_shadow(
            draw,
            (cursor_x, y),
            seg_text,
            font=font,
            fill=color,
            shadow=shadow,
            shadow_offset=shadow_offset,
        )
        cursor_x += draw.textbbox((0, 0), seg_text, font=font)[2]


def compute_subjects_geometry(
    subjects: list[Image.Image],
    box_x: int,
    box_y: int,
    box_w: int,
    sw: int,
    gap: int,
    shape: str,
    layout: str,
    arc_depth: int,
    align: str,
    indiv_offsets: list[tuple[int, int]],
) -> tuple[list[tuple[int, int, int, int]], int]:
    count = len(subjects)
    if count == 0:
        return [], 0

    is_square_box = shape in ("Cerchio", "Quadrato")
    item_sizes = []
    for raw_s in subjects:
        sh = sw if is_square_box else int(raw_s.height * (sw / raw_s.width))
        item_sizes.append((sw, sh))

    positions = []

    if layout in ("Verticale", "Ritratti / Cerchi in colonna"):
        total_h = sum(h for _, h in item_sizes) + (count - 1) * gap
        cur_y = box_y
        for idx, (iw, ih) in enumerate(item_sizes):
            if align == "Centrato":
                cx = box_x + max(0, (box_w - iw) // 2)
            elif align == "Destra":
                cx = box_x + max(0, box_w - iw)
            else:
                cx = box_x
            dx, dy = indiv_offsets[idx]
            positions.append((cx + dx, cur_y + dy, iw, ih))
            cur_y += ih + gap
        return positions, total_h

    total_w = count * sw + (count - 1) * gap
    if align == "Centrato":
        start_x = box_x + max(0, (box_w - total_w) // 2)
    elif align == "Destra":
        start_x = box_x + max(0, box_w - total_w)
    else:
        start_x = box_x

    max_bottom = box_y
    for idx, (iw, ih) in enumerate(item_sizes):
        cx = start_x + idx * (sw + gap)
        cy = box_y

        if count >= 2:
            if layout in ("Semicerchio (arco superiore)", "Ritratti / Cerchi ad arco superiore"):
                is_center = (count == 3 and idx == 1)
                if not is_center:
                    cy += arc_depth
            elif layout in ("Semicerchio (arco inferiore)", "Ritratti / Cerchi ad arco inferiore"):
                is_center = (count == 3 and idx == 1) or (count == 2 and idx == 1)
                if is_center:
                    cy += arc_depth

        dx, dy = indiv_offsets[idx]
        fx, fy = cx + dx, cy + dy
        positions.append((fx, fy, iw, ih))
        max_bottom = max(max_bottom, fy + ih)

    return positions, max(0, max_bottom - box_y)


def draw_subjects_group(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    subjects: list[Image.Image],
    positions: list[tuple[int, int, int, int]],
    shape: str,
    border: int,
    zoom: float,
    crop_x: float,
    indiv_crop_y: list[float],
    accent_color: str,
):
    for idx, (raw_s, (fx, fy, iw, ih)) in enumerate(zip(subjects, positions)):
        cy_crop = indiv_crop_y[idx]
        s_img = fit_cover(raw_s, iw, ih, offset_x=crop_x, offset_y=cy_crop, zoom=zoom)
        if shape == "Cerchio":
            mask = Image.new("L", (iw, ih), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, iw, ih), fill=255)
            if border > 0:
                draw.ellipse(
                    (fx - border, fy - border, fx + iw + border, fy + ih + border),
                    fill=accent_color,
                )
            img.paste(s_img, (fx, fy), ImageChops.multiply(mask, s_img.getchannel("A")))
        else:
            if border > 0:
                draw.rectangle(
                    [fx - border, fy - border, fx + iw + border, fy + ih + border],
                    fill=accent_color,
                )
            img.paste(s_img, (fx, fy), s_img)


COLLAGE_LAYOUTS = (
    "Collage a tutta larghezza (basso)",
    "Collage a tutta larghezza (alto)",
    "Righe orizzontali a tutta larghezza (basso)",
    "Righe orizzontali a tutta larghezza (alto)",
)


def compute_collage_block_h(cfg: dict, subj_layout: str, H: int, footer_reserved_h: int) -> int:
    """Altezza del blocco collage: unica regola usata sia per lo sfondo sia per il disegno."""
    raw = int(cfg["subject_size"] * (H / 1080.0))
    min_h = 120 if subj_layout.startswith("Righe") else 80
    max_avail = max(min_h, H - footer_reserved_h)
    return max(min_h, min(max_avail, raw))


def generate_card(cfg: dict, override_w: int = None, override_h: int = None) -> Image.Image:
    W = override_w if override_w else cfg["width"]
    H = override_h if override_h else cfg["height"]

    scale = W / 1080.0
    height_scale = H / 1080.0
    pad = int(cfg["padding"] * scale)
    shadow_on = cfg.get("text_shadow", True)
    shadow_off = max(2, int(3 * scale))
    h_align = cfg.get("horizontal_align", "Sinistra")

    img = Image.new("RGBA", (W, H), cfg["bg_color"])

    # 1. IMMAGINE DI SFONDO
    # Se sotto c'è un collage in basso, calcola l'altezza dell'area visibile sopra di esso
    fill_region_h = None
    pre_layout = cfg.get("subject_layout", "")
    if (
        cfg.get("bg_fit_width", False)
        and cfg.get("bg_fill_above", True)
        and (cfg.get("subject_files") or [])
        and pre_layout in COLLAGE_LAYOUTS
        and "basso" in pre_layout
    ):
        band_pre = int(cfg.get("footer_band_height", 200) * scale) if cfg.get("collage_reserve_footer", True) else 0
        block_pre = compute_collage_block_h(cfg, pre_layout, H, band_pre)
        fill_region_h = max(1, H - band_pre - block_pre)

    bg = open_uploaded_image(cfg["bg_image"], max_side=1600)
    if bg is not None:
        if cfg["bg_grayscale"]:
            gray = ImageOps.grayscale(bg)
            bg = Image.merge("RGBA", (gray, gray, gray, bg.split()[3]))
        if cfg["bg_contrast"] != 1.0:
            bg = ImageEnhance.Contrast(bg).enhance(cfg["bg_contrast"])

        if cfg.get("bg_fit_width", False) and fill_region_h is not None:
            # La foto riempie tutta l'area sopra il collage: nessuna fascia nera in mezzo
            covered = fit_cover(
                bg, W, fill_region_h, cfg["bg_offset_x"], cfg["bg_offset_y"], cfg.get("bg_zoom", 1.0)
            )
            bg = Image.new("RGBA", (W, H), cfg["bg_color"])
            bg.paste(covered, (0, 0), covered)
        elif cfg.get("bg_fit_width", False):
            bg = fit_width_canvas(
                bg,
                W,
                H,
                cfg["bg_color"],
                cfg["bg_offset_y"],
                cfg.get("bg_zoom", 1.0),
            )
        else:
            bg = fit_cover(
                bg,
                W,
                H,
                cfg["bg_offset_x"],
                cfg["bg_offset_y"],
                cfg.get("bg_zoom", 1.0),
            )

        r, g, b = hex_to_rgb(cfg["bg_color"])
        overlay = Image.new("RGBA", (W, H), (r, g, b, int(255 * cfg["overlay_opacity"])))
        img = Image.alpha_composite(bg, overlay)

    draw = ImageDraw.Draw(img)

    # Pre-carica logo e misure footer per coordinare spazi e margini
    logo_img = None
    logo_h_scaled = int(cfg["logo_height"] * scale)
    raw_logo = open_uploaded_image(cfg["logo_file"], max_side=700)
    if raw_logo is not None:
        target_w = int(raw_logo.width * (logo_h_scaled / raw_logo.height))
        logo_img = raw_logo.resize((target_w, logo_h_scaled), Image.Resampling.LANCZOS)

    s_kicker = int(cfg["size_kicker"] * scale)
    s_number = int(cfg["size_number"] * scale)
    s_head = int(cfg["size_headline"] * scale)
    s_sub = int(cfg["size_subtext"] * scale)
    s_author = int(cfg["size_author"] * scale)

    is_tall = (H / W) >= 1.5
    has_bottom_logo = logo_img is not None and cfg["logo_position"].startswith("In basso")
    has_footer_content = bool(cfg["author"]) or has_bottom_logo or cfg["show_footer_line"]
    footer_bottom_margin = int(H * 0.055) if is_tall else int(pad * 0.65)
    footer_block_h = max(s_author if cfg["author"] else 0, logo_h_scaled if has_bottom_logo else 0)
    footer_y = H - footer_bottom_margin - footer_block_h

    # 2. FOTO SOGGETTO / RITRATTI (FINO A 3) - MODALITÀ COLLAGE A TUTTA LARGHEZZA (COLONNE O RIGHE ORIZZONTALI)
    subjects = []
    for f in (cfg.get("subject_files") or [])[:3]:
        opened = open_uploaded_image(f, max_side=1200)
        if opened is not None:
            subjects.append(opened)

    subj_layout = cfg.get("subject_layout", "Ritratti / Cerchi in riga")
    subj_pos = cfg.get("subject_position", "Sopra i testi")
    subj_shape = cfg.get("subject_shape", "Cerchio")

    sw_scaled = int(cfg["subject_size"] * scale)
    gap_scaled = int(cfg.get("subject_gap", 28) * scale)
    border_scaled = int(cfg.get("subject_border", 6) * scale)
    arc_scaled = int(cfg.get("subject_arc_depth", 70) * scale)
    zoom_val = cfg.get("subject_zoom", 1.20)
    crop_x_val = cfg.get("subject_crop_x", 0.50)

    indiv_offsets = [
        (int(cfg.get("s1_dx", 0) * scale), int(cfg.get("s1_dy", 0) * scale)),
        (int(cfg.get("s2_dx", 0) * scale), int(cfg.get("s2_dy", 0) * scale)),
        (int(cfg.get("s3_dx", 0) * scale), int(cfg.get("s3_dy", 0) * scale)),
    ]
    indiv_crop_y = [
        cfg.get("s1_cy", cfg.get("subject_crop_y", 0.35)),
        cfg.get("s2_cy", cfg.get("subject_crop_y", 0.35)),
        cfg.get("s3_cy", cfg.get("subject_crop_y", 0.35)),
    ]

    is_full_bleed_cols = subj_layout in (
        "Collage a tutta larghezza (basso)",
        "Collage a tutta larghezza (alto)",
    )
    is_full_bleed_rows = subj_layout in (
        "Righe orizzontali a tutta larghezza (basso)",
        "Righe orizzontali a tutta larghezza (alto)",
    )
    is_full_bleed_collage = is_full_bleed_cols or is_full_bleed_rows

    # Riserva fascia dedicata per il footer quando il collage è in basso
    # La fascia dipende solo dalla casella e dal cursore, non da cosa c'è nel footer
    reserve_footer = bool(cfg.get("collage_reserve_footer", True)) and ("basso" in subj_layout)
    footer_reserved_h = 0
    if reserve_footer:
        # Fascia di altezza fissa (uguale in tutti i formati): il footer è centrato al suo interno
        footer_reserved_h = int(cfg.get("footer_band_height", 200) * scale)
        footer_y = H - footer_reserved_h + max(0, (footer_reserved_h - footer_block_h) // 2)

    collage_y = None
    collage_bottom_bound = None

    if subjects and is_full_bleed_cols:
        count = len(subjects)
        collage_gap = max(0, int(cfg.get("subject_gap", 6) * scale))
        collage_h = compute_collage_block_h(cfg, subj_layout, H, footer_reserved_h)
        total_gaps = collage_gap * (count - 1)
        tile_w = max(40, (W - total_gaps) // count)
        collage_y = (H - footer_reserved_h - collage_h) if "basso" in subj_layout else 0

        collage_bottom_bound = collage_y + collage_h

        draw.rectangle([0, collage_y, W, collage_y + collage_h], fill=cfg["bg_color"])

        collage_positions = []
        for idx in range(count):
            dx, dy = indiv_offsets[idx]
            tx = idx * (tile_w + collage_gap) + dx
            tw = (W - idx * (tile_w + collage_gap)) if idx == count - 1 else tile_w
            ty = collage_y + dy
            collage_positions.append((tx, ty, tw, collage_h))

        draw_subjects_group(
            img=img,
            draw=draw,
            subjects=subjects,
            positions=collage_positions,
            shape="Quadrato",
            border=0,
            zoom=zoom_val,
            crop_x=crop_x_val,
            indiv_crop_y=indiv_crop_y,
            accent_color=cfg["accent_color"],
        )

    elif subjects and is_full_bleed_rows:
        count = len(subjects)
        collage_gap = max(0, int(cfg.get("subject_gap", 6) * scale))
        total_block_h = compute_collage_block_h(cfg, subj_layout, H, footer_reserved_h)
        total_gaps = collage_gap * (count - 1)
        row_h = max(40, (total_block_h - total_gaps) // count)
        collage_y = (H - footer_reserved_h - total_block_h) if "basso" in subj_layout else 0

        collage_bottom_bound = collage_y + total_block_h

        draw.rectangle([0, collage_y, W, collage_y + total_block_h], fill=cfg["bg_color"])

        row_positions = []
        for idx in range(count):
            dx, dy = indiv_offsets[idx]
            rx = dx
            ry = collage_y + idx * (row_h + collage_gap) + dy
            rh = (total_block_h - idx * (row_h + collage_gap)) if idx == count - 1 else row_h
            row_positions.append((rx, ry, W, rh))

        draw_subjects_group(
            img=img,
            draw=draw,
            subjects=subjects,
            positions=row_positions,
            shape="Quadrato",
            border=0,
            zoom=zoom_val,
            crop_x=crop_x_val,
            indiv_crop_y=indiv_crop_y,
            accent_color=cfg["accent_color"],
        )

    # 3. BARRA LATERALE ACCENTO
    if cfg["bar_width"] > 0:
        draw.rectangle([0, 0, int(cfg["bar_width"] * scale), H], fill=cfg["accent_color"])

    # 4. LOGO IN ALTO
    top_limit = int(H * 0.14) if is_tall else pad

    if logo_img is not None and cfg["logo_position"].startswith("In alto"):
        top_logo_y = pad
        lx = pad if "sinistra" in cfg["logo_position"] else (W - pad - logo_img.width)
        img.paste(logo_img, (lx, top_logo_y), logo_img)
        top_limit = max(top_limit, top_logo_y + logo_img.height + int(pad * 0.45))

    if subjects and is_full_bleed_collage and "alto" in subj_layout and collage_bottom_bound is not None:
        top_limit = max(top_limit, collage_bottom_bound + int(24 * scale))

    y = top_limit
    content_max_w = W - (2 * pad)

    is_vertical_stack = subj_layout in ("Verticale", "Ritratti / Cerchi in colonna")
    if len(subjects) > 1 and not is_vertical_stack and not is_full_bleed_collage:
        max_fit_sw = (content_max_w - (len(subjects) - 1) * gap_scaled) // len(subjects)
        sw_scaled = max(60, min(sw_scaled, max_fit_sw))

    side_column_mode = (
        len(subjects) >= 1
        and not is_full_bleed_collage
        and cfg["subject_side_by_side"]
        and not is_tall
        and (len(subjects) == 1 or is_vertical_stack)
    )

    subject_box = None
    if side_column_mode:
        side_x = pad if h_align == "Destra" else (W - pad - sw_scaled)
        positions, col_h = compute_subjects_geometry(
            subjects=subjects,
            box_x=side_x,
            box_y=y,
            box_w=sw_scaled,
            sw=sw_scaled,
            gap=gap_scaled,
            shape=subj_shape,
            layout="Ritratti / Cerchi in colonna",
            arc_depth=0,
            align="Sinistra",
            indiv_offsets=indiv_offsets,
        )
        draw_subjects_group(
            img=img,
            draw=draw,
            subjects=subjects,
            positions=positions,
            shape=subj_shape,
            border=border_scaled,
            zoom=zoom_val,
            crop_x=crop_x_val,
            indiv_crop_y=indiv_crop_y,
            accent_color=cfg["accent_color"],
        )
        subject_box = (side_x, y, side_x + sw_scaled, y + col_h)
        content_max_w = W - (2 * pad) - sw_scaled - int(pad * 0.5)

    # 5. FONT CARICATI CON LE DIMENSIONI SCELTE
    f_kicker = load_font(s_kicker, bold=True)
    f_number = load_font(s_number, bold=True)
    f_head = load_font(s_head, bold=True)
    f_sub = load_font(s_sub, bold=False)
    f_author = load_font(s_author, bold=True)

    # 6. CALCOLO ALTEZZA BLOCCO E ALLINEAMENTO VERTICALE
    bottom_limit = footer_y - (int(48 * scale) if cfg["show_footer_line"] else int(24 * scale))

    _, subjects_group_h = compute_subjects_geometry(
        subjects=subjects if (subjects and not side_column_mode and not is_full_bleed_collage) else [],
        box_x=pad,
        box_y=0,
        box_w=content_max_w,
        sw=sw_scaled,
        gap=gap_scaled,
        shape=subj_shape,
        layout=subj_layout,
        arc_depth=arc_scaled,
        align=h_align,
        indiv_offsets=indiv_offsets,
    )

    block_h = 0
    if subjects and not side_column_mode and not is_full_bleed_collage and subj_pos == "Sopra i testi":
        block_h += subjects_group_h + int(pad * 0.45)

    if cfg["kicker"]:
        block_h += int(s_kicker * 1.8)
    if cfg["template"] == "Dato & Numeri" and cfg["big_number"]:
        block_h += int(s_number * 1.25)
    if cfg["headline"]:
        raw_head_h = measure_highlighted_text_height(
            draw, cfg["headline"], f_head, content_max_w, cfg["line_spacing"]
        )
        bbox_ag = draw.textbbox((0, 0), "Ag", font=f_head)
        raw_line_h = bbox_ag[3] - bbox_ag[1]
        extra_last_line = max(0, int(raw_line_h * cfg["line_spacing"]) - raw_line_h)
        block_h += max(raw_line_h, raw_head_h - extra_last_line)
        if cfg["subtext"]:
            block_h += int(s_head * 0.5)
    if cfg["subtext"]:
        sub_w_est = content_max_w if side_column_mode else (W - 2 * pad)
        block_h += measure_highlighted_text_height(draw, cfg["subtext"], f_sub, sub_w_est, 1.3)

    if subjects and not side_column_mode and not is_full_bleed_collage and subj_pos == "Sotto i testi":
        block_h += int(pad * 0.45) + subjects_group_h

    v_align = cfg.get("vertical_align", "Centrato")
    if v_align == "Centrato":
        if subjects and is_full_bleed_collage and "basso" in subj_layout and collage_y is not None:
            y = collage_y - (block_h // 2)
        elif subjects and is_full_bleed_collage and "alto" in subj_layout and collage_bottom_bound is not None:
            y = collage_bottom_bound - (block_h // 2)
        else:
            top_ref = top_limit if (logo_img is not None and cfg["logo_position"].startswith("In alto")) else 0
            bottom_ref = footer_y if has_footer_content else H
            y = max(top_limit, top_ref + (bottom_ref - top_ref - block_h) // 2)
    elif v_align == "In basso":
        available_h = max(0, bottom_limit - y)
        if block_h < available_h:
            y += available_h - block_h

    y += int(cfg.get("vertical_offset", 0) * height_scale)
    y = max(int(12 * scale), min(H - int(60 * scale), y))

    base_x = pad + int(cfg.get("horizontal_offset", 0) * scale)
    if side_column_mode and h_align == "Destra":
        base_x += sw_scaled + int(pad * 0.5)

    # Disegno foto standard se posizionate SOPRA i testi
    if subjects and not side_column_mode and not is_full_bleed_collage and subj_pos == "Sopra i testi":
        positions, drawn_h = compute_subjects_geometry(
            subjects=subjects,
            box_x=base_x,
            box_y=y,
            box_w=content_max_w,
            sw=sw_scaled,
            gap=gap_scaled,
            shape=subj_shape,
            layout=subj_layout,
            arc_depth=arc_scaled,
            align=h_align,
            indiv_offsets=indiv_offsets,
        )
        draw_subjects_group(
            img=img,
            draw=draw,
            subjects=subjects,
            positions=positions,
            shape=subj_shape,
            border=border_scaled,
            zoom=zoom_val,
            crop_x=crop_x_val,
            indiv_crop_y=indiv_crop_y,
            accent_color=cfg["accent_color"],
        )
        y += drawn_h + int(pad * 0.45)

    # 7. OCCHIELLO / KICKER (con supporto *asterischi*)
    if cfg["kicker"]:
        kicker_str = cfg["kicker"].upper()
        draw_highlighted_single_line(
            draw=draw,
            text=kicker_str,
            base_x=base_x,
            y=y,
            box_w=content_max_w,
            font=f_kicker,
            base_color=cfg["accent_color"],
            highlight_color=cfg["text_color"],
            align=h_align,
            shadow=shadow_on,
            shadow_offset=shadow_off,
        )
        y += int(s_kicker * 1.8)

    # 8. DATO GIGANTE (con supporto *asterischi*)
    if cfg["template"] == "Dato & Numeri" and cfg["big_number"]:
        draw_highlighted_single_line(
            draw=draw,
            text=cfg["big_number"],
            base_x=base_x,
            y=y,
            box_w=content_max_w,
            font=f_number,
            base_color=cfg["accent_color"],
            highlight_color=cfg["text_color"],
            align=h_align,
            shadow=shadow_on,
            shadow_offset=shadow_off,
        )
        y += int(s_number * 1.25)

    # 9. TITOLO PRINCIPALE (CON EVENTUALE BANNER PIENO COLORATO DEDICATO E SUPPORTO *ASTERISCHI*)
    if cfg["headline"]:
        use_banner = cfg.get("headline_banner", False)
        banner_bg_col = cfg.get("headline_banner_bg", cfg["accent_color"])
        banner_txt_col = cfg.get("headline_banner_text", cfg["text_color"])
        banner_hl_col = (
            cfg["text_color"]
            if banner_bg_col.lower() == cfg["accent_color"].lower()
            else cfg["accent_color"]
        )

        head_h, head_max_line_w = measure_highlighted_text_metrics(
            draw, cfg["headline"], f_head, content_max_w, cfg["line_spacing"]
        )
        if use_banner:
            b_pad_x = int(cfg.get("headline_banner_pad_x", 32) * scale)
            b_pad_y = int(cfg.get("headline_banner_pad_y", 18) * scale)
            bbox_ag = draw.textbbox((0, 0), "Ag", font=f_head)
            raw_line_h = bbox_ag[3] - bbox_ag[1]
            spaced_line_h = int(raw_line_h * cfg["line_spacing"])
            extra_bottom = max(0, spaced_line_h - raw_line_h)
            visual_text_h = max(raw_line_h, head_h - extra_bottom)

            if cfg.get("headline_banner_full_width", False):
                bx1, bx2 = 0, W
            else:
                if h_align == "Centrato":
                    tx_start = base_x + max(0, (content_max_w - head_max_line_w) // 2)
                elif h_align == "Destra":
                    tx_start = base_x + max(0, content_max_w - head_max_line_w)
                else:
                    tx_start = base_x
                bx1 = max(0, tx_start - b_pad_x)
                bx2 = min(W, tx_start + head_max_line_w + b_pad_x)

            text_top = y + bbox_ag[1]  # le lettere iniziano più in basso di y
            by1 = max(0, text_top - b_pad_y)
            by2 = min(H, text_top + visual_text_h + b_pad_y)
            draw.rectangle([bx1, by1, bx2, by2], fill=banner_bg_col)

        y = draw_highlighted_text(
            draw=draw,
            text=cfg["headline"],
            x=base_x,
            y=y,
            font=f_head,
            base_color=banner_txt_col if use_banner else cfg["text_color"],
            highlight_color=banner_hl_col if use_banner else cfg["accent_color"],
            max_width=content_max_w,
            line_spacing=cfg["line_spacing"],
            align=h_align,
            shadow=False if use_banner else shadow_on,
            shadow_offset=shadow_off,
            force_single_color=False,
        )
        y += int(s_head * 0.5)

    # 10. SOTTOTITOLO (con supporto *asterischi*)
    if cfg["subtext"]:
        sub_max_w = W - (2 * pad)
        if subject_box and side_column_mode and y < subject_box[3]:
            sub_max_w = content_max_w

        y = draw_highlighted_text(
            draw=draw,
            text=cfg["subtext"],
            x=base_x,
            y=y,
            font=f_sub,
            base_color=cfg["text_color"],
            highlight_color=cfg["accent_color"],
            max_width=sub_max_w,
            line_spacing=1.3,
            align=h_align,
            shadow=shadow_on,
            shadow_offset=shadow_off,
        )

    # Disegno foto standard se posizionate SOTTO i testi
    if subjects and not side_column_mode and not is_full_bleed_collage and subj_pos == "Sotto i testi":
        y += int(pad * 0.45)
        positions, _ = compute_subjects_geometry(
            subjects=subjects,
            box_x=base_x,
            box_y=y,
            box_w=content_max_w,
            sw=sw_scaled,
            gap=gap_scaled,
            shape=subj_shape,
            layout=subj_layout,
            arc_depth=arc_scaled,
            align=h_align,
            indiv_offsets=indiv_offsets,
        )
        draw_subjects_group(
            img=img,
            draw=draw,
            subjects=subjects,
            positions=positions,
            shape=subj_shape,
            border=border_scaled,
            zoom=zoom_val,
            crop_x=crop_x_val,
            indiv_crop_y=indiv_crop_y,
            accent_color=cfg["accent_color"],
        )

    # 11. FOOTER (con supporto *asterischi* sulla firma/brand)
    if cfg["show_footer_line"]:
        max_line_w = W - (2 * pad)
        line_w = int(max_line_w * (cfg.get("footer_line_width_pct", 100) / 100.0))
        thickness = max(1, int(cfg.get("footer_line_thickness", 4) * scale))

        if h_align == "Centrato":
            line_x1 = pad + (max_line_w - line_w) // 2
        elif h_align == "Destra":
            line_x1 = W - pad - line_w
        else:
            line_x1 = pad

        line_y = footer_y - int(20 * scale)
        draw.line([(line_x1, line_y), (line_x1 + line_w, line_y)], fill=cfg["accent_color"], width=thickness)

    if cfg["author"]:
        text_y = footer_y + (
            (logo_h_scaled - s_author) // 2
            if has_bottom_logo
            else 0
        )
        author_x = pad
        author_max_w = W - (2 * pad)
        if has_bottom_logo:
            if cfg["logo_position"] == "In basso a sinistra":
                author_x = pad + logo_img.width + int(24 * scale)
            author_max_w = max(80, author_max_w - logo_img.width - int(24 * scale))

        draw_highlighted_single_line(
            draw=draw,
            text=cfg["author"],
            base_x=author_x,
            y=text_y,
            box_w=author_max_w,
            font=f_author,
            base_color=cfg["text_color"],
            highlight_color=cfg["accent_color"],
            align="Sinistra",
            shadow=shadow_on,
            shadow_offset=shadow_off,
        )

    if has_bottom_logo:
        lx = (W - pad - logo_img.width) if "destra" in cfg["logo_position"] else pad
        img.paste(logo_img, (lx, footer_y), logo_img)

    return img.convert("RGB")


def build_multi_format_zip(cfg: dict, kit_json: str) -> bytes:
    formats = [
        ("01_kardio_post_1080x1080.png", 1080, 1080),
        ("02_kardio_portrait_1080x1350.png", 1080, 1350),
        ("03_kardio_story_1080x1920.png", 1080, 1920),
    ]
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename, w, h in formats:
            rendered = generate_card(cfg, override_w=w, override_h=h)
            img_buf = io.BytesIO()
            rendered.save(img_buf, format="PNG")
            zf.writestr(filename, img_buf.getvalue())
        zf.writestr("kardio_brand_kit.json", kit_json)
    return zip_buffer.getvalue()


ABBREVIATIONS = r"\b(dott|dr|ing|arch|avv|geom|rag|prof|sig|on|sen|ass|art|n|pag|ecc)\."
NUMBER_WITH_UNIT = (
    r"(?<![\w.,])[+-]?\d+(?:\.\d{3})*(?:,\d+)?\s*"
    r"(?:%|€|euro\b|(?:mila|milion[ei]|miliard[oi]|mln|mld)\b(?:\s+(?:di\s+)?euro\b)?)"
)


def split_sentences(text: str) -> list[str]:
    """Divide in frasi senza spezzare le abbreviazioni comuni (dott., n., art. ...)."""
    protected = re.sub(ABBREVIATIONS, lambda m: m.group(1) + "\x00", text, flags=re.IGNORECASE)
    parts = re.split(r"(?<=[.!?])\s+", protected)
    return [p.replace("\x00", ".").strip() for p in parts if p.strip()]


def handle_auto_extract_press_release():
    raw_text = st.session_state.get("raw_press_input", "").strip()
    if not raw_text:
        return
    sentences = split_sentences(raw_text)
    if not sentences:
        return
    safe_snapshot("Prima di: Applica testo importato")

    num_match = re.search(NUMBER_WITH_UNIT, raw_text, re.IGNORECASE)
    if num_match:
        st.session_state["big_number"] = num_match.group(0).strip()

    st.session_state["headline"] = sentences[0]
    if len(sentences) > 1:
        st.session_state["subtext"] = " ".join(sentences[1:3])


def sync_global_crop_y():
    val = st.session_state.get("subject_crop_y", DEFAULT_STATE["subject_crop_y"])
    st.session_state["s1_cy"] = val
    st.session_state["s2_cy"] = val
    st.session_state["s3_cy"] = val


# ==========================================
# SALVATAGGIO AUTOMATICO E CRONOLOGIA
# ==========================================
AUTOSAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "autosave")
HISTORY_DIR = os.path.join(AUTOSAVE_DIR, "history")
HISTORY_MAX = 25
BURST_GAP_S = 8  # pausa (secondi) che separa una serie di modifiche dalla successiva
IMAGE_SLOTS = ("bg", "subj", "logo")


class SavedUpload:
    """Immagine ripristinata dal salvataggio automatico: si usa come un file caricato."""

    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


def _fmt_time(ts: float, with_date: bool = True) -> str:
    try:
        from zoneinfo import ZoneInfo

        dt = datetime.datetime.fromtimestamp(ts, ZoneInfo("Europe/Rome"))
    except Exception:
        dt = datetime.datetime.fromtimestamp(ts)
    return dt.strftime("%d/%m %H:%M:%S" if with_date else "%H:%M:%S")


def _atomic_write(path: str, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)


def _images_sig(items) -> str:
    h = hashlib.sha1()
    for name, data in items:
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        h.update(hashlib.sha1(data).digest())
    return h.hexdigest()


def _settings_sig(settings: dict) -> str:
    return hashlib.sha1(json.dumps(settings, sort_keys=True).encode("utf-8")).hexdigest()


def current_settings() -> dict:
    return {k: st.session_state.get(k, v) for k, v in DEFAULT_STATE.items()}


def apply_settings_lenient(data) -> None:
    """Applica ciò che è valido e salta il resto: un salvataggio parziale non blocca il ripristino."""
    if not isinstance(data, dict):
        return
    data = dict(data)
    if isinstance(data.get("subject_layout"), str):
        data["subject_layout"] = LEGACY_LAYOUT_MAP.get(data["subject_layout"], data["subject_layout"])
    for key in DEFAULT_STATE:
        if key in data:
            try:
                st.session_state[key] = validate_kit_value(key, data[key])
            except Exception:
                pass


def safe_snapshot(label: str, settings: dict | None = None):
    """Salva nella cronologia lo stato attuale (o quello indicato). Non deve mai bloccare l'app."""
    try:
        settings = settings if settings is not None else current_settings()
        sig = _settings_sig(settings)
        if st.session_state.get("_last_hist_sig") == sig:
            return
        ts = time.time()
        payload = {"ts": ts, "label": label, "settings": settings}
        _atomic_write(
            os.path.join(HISTORY_DIR, f"{time.time_ns()}.json"),
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )
        st.session_state["_last_hist_sig"] = sig
        files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")))
        for old in files[:-HISTORY_MAX]:
            try:
                os.remove(old)
            except OSError:
                pass
    except Exception:
        pass


def list_history() -> list[tuple[str, str]]:
    entries = []
    for path in sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            entries.append((path, f"{_fmt_time(float(payload['ts']))} — {payload.get('label', 'Modifica')}"))
        except Exception:
            continue
    return entries


def restore_history_entry():
    path = st.session_state.get("history_choice")
    if not path:
        return
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        safe_snapshot("Prima del ripristino dalla cronologia")
        apply_settings_lenient(payload.get("settings", {}))
        st.session_state["kit_status"] = ("success", "Versione ripristinata dalla cronologia.")
    except Exception as e:
        st.session_state["kit_status"] = ("error", f"Ripristino non riuscito: {e}")


def _write_slot(slot: str, items):
    os.makedirs(AUTOSAVE_DIR, exist_ok=True)
    for old in glob.glob(os.path.join(AUTOSAVE_DIR, f"img_{slot}_*.bin")):
        os.remove(old)
    for i, (_, data) in enumerate(items):
        _atomic_write(os.path.join(AUTOSAVE_DIR, f"img_{slot}_{i}.bin"), data)


def autosave_write():
    """Salva su disco lo stato attuale, ma solo se è cambiato rispetto all'ultimo salvataggio."""
    try:
        settings = current_settings()
        save_images = bool(settings.get("autosave_images", True))
        images = st.session_state.get("saved_imgs", {})
        settings_sig = _settings_sig(settings)
        slot_sigs = {s: (images[s]["sig"] if (save_images and s in images) else "") for s in IMAGE_SLOTS}
        total_sig = settings_sig + "|" + "|".join(slot_sigs[s] for s in IMAGE_SLOTS)
        if total_sig == st.session_state.get("_total_sig"):
            return

        now = time.time()
        settings_changed = settings_sig != st.session_state.get("_settings_sig")
        prev = st.session_state.get("_prev_settings")
        # Cronologia: all'inizio di una nuova serie di modifiche si conserva lo stato precedente
        if (
            settings_changed
            and prev is not None
            and now - st.session_state.get("_last_change_ts", 0.0) > BURST_GAP_S
        ):
            safe_snapshot("Prima delle modifiche", prev)

        written = st.session_state.get("_written_img_sigs", {})
        for slot in IMAGE_SLOTS:
            if written.get(slot, "") != slot_sigs[slot]:
                _write_slot(slot, images[slot]["items"] if slot_sigs[slot] else [])
                written[slot] = slot_sigs[slot]
        st.session_state["_written_img_sigs"] = written

        meta = {s: [n for n, _ in images[s]["items"]] for s in IMAGE_SLOTS if slot_sigs[s]}
        payload = {"saved_at": now, "settings": settings, "images": meta}
        _atomic_write(
            os.path.join(AUTOSAVE_DIR, "current.json"),
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )
        st.session_state["_total_sig"] = total_sig
        st.session_state["_settings_sig"] = settings_sig
        st.session_state["_prev_settings"] = settings
        if settings_changed:
            st.session_state["_last_change_ts"] = now
        st.session_state["_autosave_status"] = (
            f"Salvataggio automatico attivo · ultimo salvataggio alle {_fmt_time(now, False)}"
        )
    except Exception as e:
        st.session_state["_autosave_status"] = f"Salvataggio automatico non riuscito: {e}"


def autosave_restore_once():
    """All'apertura di una nuova sessione ripristina l'ultimo salvataggio automatico."""
    if st.session_state.get("_autosave_checked"):
        return
    st.session_state["_autosave_checked"] = True
    path = os.path.join(AUTOSAVE_DIR, "current.json")
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        apply_settings_lenient(payload.get("settings", {}))
        images = {}
        for slot, names in (payload.get("images") or {}).items():
            if slot not in IMAGE_SLOTS:
                continue
            try:
                items = []
                for i, name in enumerate(names):
                    with open(os.path.join(AUTOSAVE_DIR, f"img_{slot}_{i}.bin"), "rb") as handle:
                        items.append((str(name), handle.read()))
                if items:
                    images[slot] = {"items": items, "sig": _images_sig(items)}
            except OSError:
                continue
        st.session_state["saved_imgs"] = images
        restored = current_settings()
        st.session_state["_settings_sig"] = _settings_sig(restored)
        st.session_state["_prev_settings"] = restored
        st.session_state["_written_img_sigs"] = {s: images[s]["sig"] for s in images}
        st.toast(f"Lavoro ripristinato dal salvataggio automatico del {_fmt_time(float(payload['saved_at']))}")
    except Exception as e:
        st.session_state["_autosave_status"] = f"Ripristino del salvataggio automatico non riuscito: {e}"
        try:
            os.replace(path, path + ".bad")  # conserva il file danneggiato invece di sovrascriverlo
        except OSError:
            pass


def remove_saved_image(slot: str):
    st.session_state.get("saved_imgs", {}).pop(slot, None)


def resolve_upload(slot: str, uploaded):
    """Sceglie tra il file caricato adesso e quello ripristinato dal salvataggio automatico."""
    multi = slot == "subj"
    imgs = st.session_state.setdefault("saved_imgs", {})
    seen_key = f"_seen_{slot}"
    if uploaded:
        files = list(uploaded) if multi else [uploaded]
        items = [(f.name, f.getvalue()) for f in files][: (3 if multi else 1)]
        sig = _images_sig(items)
        if imgs.get(slot, {}).get("sig") != sig:
            imgs[slot] = {"items": items, "sig": sig}
        st.session_state[seen_key] = True
        return uploaded
    if st.session_state.get(seen_key):
        # L'utente ha tolto il file dal caricatore: si elimina anche la copia salvata
        st.session_state[seen_key] = False
        imgs.pop(slot, None)
        return [] if multi else None
    saved = imgs.get(slot)
    if saved:
        names = ", ".join(n for n, _ in saved["items"])
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.caption(f"Ripristinata dal salvataggio automatico: {names}")
        c2.button("Rimuovi", key=f"rm_saved_{slot}", on_click=remove_saved_image, args=(slot,))
        objs = [SavedUpload(n, b) for n, b in saved["items"]]
        return objs if multi else objs[0]
    return [] if multi else None


def render_autosave_panel():
    with st.expander("Salvataggio automatico e cronologia"):
        st.caption(st.session_state.get("_autosave_status", "Salvataggio automatico in attesa."))
        st.caption(
            "Testi, colori e impostazioni vengono salvati a ogni modifica: se la pagina si ricarica "
            "o la connessione cade, li ritrovi alla riapertura. Se il servizio riavvia l'app il "
            "salvataggio si azzera: per un backup duraturo scarica il Brand Kit qui sopra con «Includi anche i testi»."
        )
        st.checkbox(
            "Salva automaticamente anche le immagini caricate",
            key="autosave_images",
            help="Le foto vengono conservate sul server dell'app. Disattiva per non salvarle.",
        )
        entries = list_history()
        if entries:
            labels = dict(entries)
            st.selectbox(
                "Versioni precedenti",
                [p for p, _ in entries],
                format_func=lambda p: labels.get(p, p),
                key="history_choice",
            )
            st.button("Ripristina la versione scelta", width="stretch", on_click=restore_history_entry)
        else:
            st.caption("La cronologia delle versioni comparirà dopo le prime modifiche.")


autosave_restore_once()


# ==========================================
# FUNZIONI DI RENDERING UI MODULARI
# ==========================================
def render_media_and_colors(t_media, t_colori):
    with t_media:
        st.markdown("**1. Immagine di sfondo / Ritaglio articolo**")
        bg_upload = st.file_uploader(
            "Scegli immagine di sfondo o ritaglio",
            type=["png", "jpg", "jpeg", "webp", "heic", "heif"],
            key="bg_up",
        )
        bg_image = resolve_upload("bg", bg_upload)

        if bg_image is not None:
            if open_uploaded_image(bg_image, max_side=1600) is None:
                st.error("Formato immagine non supportato. Usa JPG, PNG o WEBP.")
            m1, m2, m3 = st.columns(3)
            overlay_opacity = m1.slider("Oscuramento", 0.0, 0.95, key="bg_overlay_opacity")
            bg_contrast = m2.slider("Contrasto", 0.5, 2.0, key="bg_contrast")
            bg_grayscale = m3.checkbox("Bianco e Nero", key="bg_grayscale")

            bg_fit_width = st.checkbox(
                "Adatta alla larghezza senza tagliare i bordi (ideale per ritagli di giornale)",
                key="bg_fit_width",
            )
            st.checkbox(
                "Con collage in basso: riempi l'area sopra il collage (niente fascia nera in mezzo)",
                key="bg_fill_above",
                disabled=not bg_fit_width,
            )

            p1, p2, p3 = st.columns(3)
            bg_zoom = p1.slider("Zoom foto", 1.0, 2.5, step=0.05, key="bg_zoom")
            bg_offset_x = p2.slider("Sposta Orizzontale", 0.0, 1.0, key="bg_offset_x", disabled=bg_fit_width)
            bg_offset_y = p3.slider("Sposta Verticale", 0.0, 1.0, key="bg_offset_y")
        else:
            overlay_opacity = st.session_state.get("bg_overlay_opacity", DEFAULT_STATE["bg_overlay_opacity"])
            bg_contrast, bg_grayscale = 1.0, False
            bg_fit_width = st.session_state.get("bg_fit_width", DEFAULT_STATE["bg_fit_width"])
            bg_zoom, bg_offset_x = 1.0, 0.5
            bg_offset_y = st.session_state.get("bg_offset_y", DEFAULT_STATE["bg_offset_y"])

        st.divider()
        st.markdown("**2. Foto Soggetto / Ritratti / Collage (fino a 3)**")
        subject_upload = st.file_uploader(
            "Scegli da 1 a 3 foto dalla galleria o PC",
            type=["png", "jpg", "jpeg", "webp", "heic", "heif"],
            accept_multiple_files=True,
            key="subj_up",
        )
        subject_files = resolve_upload("subj", subject_upload)

        if subject_files:
            if len(subject_files) > 3:
                st.warning("Verranno utilizzate le prime 3 foto caricate.")
                subject_files = subject_files[:3]
            for f in subject_files:
                if open_uploaded_image(f, max_side=1200) is None:
                    st.error("Una delle immagini selezionate non è leggibile. Usa JPG, PNG o WEBP.")

            ly1, ly2 = st.columns(2)
            subject_layout = ly1.selectbox(
                "Disposizione foto",
                LAYOUT_OPTIONS,
                key="subject_layout",
            )
            is_collage_mode = subject_layout in (
                "Collage a tutta larghezza (basso)",
                "Collage a tutta larghezza (alto)",
                "Righe orizzontali a tutta larghezza (basso)",
                "Righe orizzontali a tutta larghezza (alto)",
            )
            subject_shape = ly2.selectbox(
                "Forma foto",
                ["Cerchio", "Quadrato", "Originale"],
                key="subject_shape",
                disabled=is_collage_mode,
                help="Per usare i cerchi seleziona una disposizione 'Ritratti / Cerchi'",
            )

            opt1, opt2 = st.columns(2)
            if "arco" in subject_layout:
                subject_arc_depth = opt1.slider(
                    "Curvatura arco (px)", 20, 220, step=5, key="subject_arc_depth"
                )
            elif is_collage_mode and "basso" in subject_layout:
                collage_reserve_footer = opt1.checkbox(
                    "Riserva fascia footer sotto al collage",
                    key="collage_reserve_footer",
                )
                opt2.slider(
                    "Altezza fascia footer (px)", 0, 500, step=5, key="footer_band_height",
                    help="Uguale in tutti i formati. Con 0 il collage arriva fino al bordo inferiore.",
                )
                subject_arc_depth = st.session_state.get("subject_arc_depth", DEFAULT_STATE["subject_arc_depth"])
            elif not is_collage_mode and (
                len(subject_files) == 1 or subject_layout == "Ritratti / Cerchi in colonna"
            ):
                subject_side_by_side = opt1.checkbox(
                    "Affianca colonna al testo", key="subject_side_by_side"
                )
                subject_arc_depth = st.session_state.get("subject_arc_depth", DEFAULT_STATE["subject_arc_depth"])
            else:
                subject_arc_depth = st.session_state.get("subject_arc_depth", DEFAULT_STATE["subject_arc_depth"])

            if not is_collage_mode:
                subject_position = opt2.selectbox(
                    "Posizione rispetto ai testi",
                    ["Sopra i testi", "Sotto i testi"],
                    key="subject_position",
                )
            else:
                subject_position = st.session_state.get("subject_position", DEFAULT_STATE["subject_position"])

            collage_reserve_footer = st.session_state.get(
                "collage_reserve_footer", DEFAULT_STATE["collage_reserve_footer"]
            )
            subject_side_by_side = st.session_state.get(
                "subject_side_by_side", DEFAULT_STATE["subject_side_by_side"]
            )

            sb1, sb2, sb3 = st.columns(3)
            size_lbl = "Altezza blocco (base 1080p)" if is_collage_mode else "Dimensione / Diametro (px)"
            subject_size = sb1.slider(size_lbl, 100, 1080, key="subject_size")
            subject_gap = sb2.slider("Spazio tra foto (px)", 0, 90, key="subject_gap")
            subject_border = sb3.slider("Bordo foto (px)", 0, 18, key="subject_border")

            zm1, zm2, zm3 = st.columns(3)
            subject_zoom = zm1.slider(
                "Zoom foto", 1.0, 2.5, step=0.05, key="subject_zoom"
            )
            subject_crop_y = zm2.slider(
                "Inquadratura (alto/basso)",
                0.0,
                1.0,
                step=0.05,
                key="subject_crop_y",
                on_change=sync_global_crop_y,
            )
            subject_crop_x = zm3.slider(
                "Inquadratura (sx/dx)",
                0.0,
                1.0,
                step=0.05,
                key="subject_crop_x",
            )

            with st.expander("Posizione e inquadratura singola foto (1, 2, 3)"):
                st.caption("Sposta ogni singola foto rispetto alla disposizione scelta o regola l'inquadratura verticale:")
                for idx in range(len(subject_files)):
                    num = idx + 1
                    st.markdown(f"**Foto {num}**")
                    c_dx, c_dy, c_cy = st.columns(3)
                    c_dx.slider(
                        f"Sposta X #{num} (px)", -400, 400, step=5, key=f"s{num}_dx"
                    )
                    c_dy.slider(
                        f"Sposta Y #{num} (px)", -400, 400, step=5, key=f"s{num}_dy"
                    )
                    c_cy.slider(
                        f"Alto/basso #{num}", 0.0, 1.0, step=0.05, key=f"s{num}_cy"
                    )
        else:
            subject_size = st.session_state.get("subject_size", DEFAULT_STATE["subject_size"])
            subject_gap = st.session_state.get("subject_gap", DEFAULT_STATE["subject_gap"])
            subject_border = st.session_state.get("subject_border", DEFAULT_STATE["subject_border"])
            subject_zoom = st.session_state.get("subject_zoom", DEFAULT_STATE["subject_zoom"])
            subject_crop_x = st.session_state.get("subject_crop_x", DEFAULT_STATE["subject_crop_x"])
            subject_crop_y = st.session_state.get("subject_crop_y", DEFAULT_STATE["subject_crop_y"])
            subject_shape = st.session_state.get("subject_shape", DEFAULT_STATE["subject_shape"])
            subject_side_by_side = st.session_state.get("subject_side_by_side", DEFAULT_STATE["subject_side_by_side"])
            subject_layout = st.session_state.get("subject_layout", DEFAULT_STATE["subject_layout"])
            subject_arc_depth = st.session_state.get("subject_arc_depth", DEFAULT_STATE["subject_arc_depth"])
            subject_position = st.session_state.get("subject_position", DEFAULT_STATE["subject_position"])
            collage_reserve_footer = st.session_state.get(
                "collage_reserve_footer", DEFAULT_STATE["collage_reserve_footer"]
            )

        st.divider()
        st.markdown("**3. Logo / Marchio**")
        logo_upload = st.file_uploader(
            "Scegli Logo (PNG trasparente)",
            type=["png", "webp", "jpg", "jpeg"],
            key="logo_up",
        )
        logo_file = resolve_upload("logo", logo_upload)

        if logo_file is not None:
            if open_uploaded_image(logo_file, max_side=700) is None:
                st.error("Formato logo non supportato. Usa PNG o WEBP.")
            lg1, lg2 = st.columns(2)
            logo_height = lg1.slider("Altezza Logo (px)", 40, 450, key="logo_height")
            logo_position = lg2.selectbox(
                "Posizione Logo",
                [
                    "In basso a destra",
                    "In basso a sinistra",
                    "In alto a sinistra",
                    "In alto a destra",
                ],
                key="logo_position",
            )
        else:
            logo_height = st.session_state.get("logo_height", DEFAULT_STATE["logo_height"])
            logo_position = st.session_state.get("logo_position", DEFAULT_STATE["logo_position"])

    with t_colori:
        st.markdown("**Palette Colori**")
        p_col1, p_col2 = st.columns([2, 1], vertical_alignment="bottom")
        palette = p_col1.selectbox(
            "Preset rapido",
            [
                "Rosso Editoriale",
                "Blu Istituzionale",
                "Verde Natura",
                "Chiara Minimal",
                "Rassegna Stampa (Giallo/Nero)",
            ],
        )
        presets = {
            "Rosso Editoriale": ("#18181B", "#E11D48", "#FAFAFA"),
            "Blu Istituzionale": ("#0F172A", "#38BDF8", "#F8FAFC"),
            "Verde Natura": ("#064E3B", "#34D399", "#ECFDF5"),
            "Chiara Minimal": ("#F8FAFC", "#DC2626", "#0F172A"),
            "Rassegna Stampa (Giallo/Nero)": ("#FFFFFF", "#E11D48", "#111827"),
        }
        bg_p, acc_p, txt_p = presets[palette]
        p_col2.button(
            "Applica Palette",
            width="stretch",
            on_click=handle_apply_palette,
            args=(bg_p, acc_p, txt_p),
        )

        c1, c2, c3 = st.columns(3)
        bg_color = c1.color_picker("Sfondo", key="bg_color")
        accent_color = c2.color_picker("Accento", key="accent_color")
        text_color = c3.color_picker("Testo", key="text_color")

        st.divider()
        st.markdown("**Brand Kit (JSON)**")
        st.checkbox(
            "Includi anche i testi (occhiello, dato, titolo, sottotitolo)",
            key="kit_include_texts",
            help="Senza testi il kit contiene solo lo stile e si applica a qualsiasi card. Con i testi diventa anche un backup del lavoro (le foto non sono incluse).",
        )
        kit_json_str = export_brand_kit_json(bool(st.session_state.get("kit_include_texts", False)))

        st.download_button(
            label="Scarica Brand Kit (.json)",
            data=kit_json_str,
            file_name="kardio_brand_kit.json",
            mime="application/json",
            width="stretch",
        )

        uploaded_kit = st.file_uploader(
            "Carica file Brand Kit (.json)",
            key="kit_uploader",
        )
        if uploaded_kit is not None:
            st.button(
                "Ripristina da File",
                type="primary",
                width="stretch",
                on_click=handle_restore_kit,
            )

        with st.expander("Copia / Incolla Brand Kit (ideale da smartphone)"):
            st.caption("Copia il codice qui sotto per salvarlo nelle note, oppure incolla un kit esistente:")
            st.code(kit_json_str, language="json")
            st.text_area(
                "Incolla qui il JSON del Brand Kit",
                height=110,
                key="kit_text_input",
                placeholder='{"author": "...", "bg_color": "#18181B", ...}',
            )
            st.button(
                "Ripristina da Testo Incollato",
                width="stretch",
                on_click=handle_restore_kit_text,
            )

        if "kit_status" in st.session_state:
            kind, msg = st.session_state.pop("kit_status")
            if kind == "success":
                st.success(msg)
            else:
                st.error(msg)

        st.divider()
        render_autosave_panel()

    return (
        bg_image, overlay_opacity, bg_contrast, bg_grayscale, bg_fit_width, bg_zoom, bg_offset_x, bg_offset_y,
        subject_files, subject_size, subject_gap, subject_border, subject_zoom,
        subject_crop_x, subject_crop_y, subject_shape,
        subject_side_by_side, subject_layout, subject_arc_depth, subject_position,
        collage_reserve_footer,
        logo_file, logo_height, logo_position,
        bg_color, accent_color, text_color,
    )


def render_preview_panel(config: dict):
    width, height = config["width"], config["height"]
    st.subheader(f"Anteprima ({width} × {height} px)")
    autosave_status = st.session_state.get("_autosave_status")
    if autosave_status:
        st.caption(autosave_status)
    card = generate_card(config)
    st.image(card, width="stretch")

    dl1, dl2 = st.columns(2)
    buf_single = io.BytesIO()
    card.save(buf_single, format="PNG")
    dl1.download_button(
        label=f"Scarica PNG ({width}×{height})",
        data=buf_single.getvalue(),
        file_name=f"kardio_{width}x{height}.png",
        mime="image/png",
        type="primary",
        width="stretch",
    )

    # Lo ZIP viene generato solo al clic, in un thread separato:
    # si preparano qui il JSON e i byte delle immagini
    kit_json = export_brand_kit_json()
    zip_config = dict(config)
    for k in ("bg_image", "logo_file"):
        if zip_config[k] is not None:
            zip_config[k] = zip_config[k].getvalue()
    zip_config["subject_files"] = [f.getvalue() for f in (config["subject_files"] or [])]

    dl2.download_button(
        label="Pacchetto 3 Formati + JSON",
        data=lambda: build_multi_format_zip(zip_config, kit_json),
        file_name="kardio_pack_social.zip",
        mime="application/zip",
        width="stretch",
    )


# ==========================================
# HEADER E LAYOUT ADATTIVO
# ==========================================
hdr_col1, hdr_col2, hdr_col3 = st.columns([2.2, 1, 0.55], vertical_alignment="center")
with hdr_col1:
    st.title("Kardio • Social Card Studio")
with hdr_col2:
    mobile_top = st.toggle(
        "Anteprima in alto (Mobile)",
        key="mobile_preview_top",
        help="Sposta l'anteprima sopra i controlli su smartphone o tablet verticali",
    )
with hdr_col3:
    if st.button("Esci", width="stretch"):
        st.session_state["authenticated"] = False
        st.rerun()

if mobile_top:
    preview_container = st.container()
    st.divider()
    controls_container = st.container()
else:
    controls_container, preview_container = st.columns([1.25, 1], gap="large")

with controls_container:
    t_testi, t_dimensioni, t_media, t_colori = st.tabs(
        [
            "1. Testi",
            "2. Dimensioni",
            "3. Immagini & Logo",
            "4. Colori & Kit",
        ]
    )

    with t_testi:
        qp1, qp2 = st.columns([2, 1], vertical_alignment="bottom")
        chosen_preset = qp1.selectbox(
            "Template Rapidi (impaginazione con 1 clic)",
            [
                "Rassegna Stampa / Collage",
                "Editoriale Classico",
                "Card Dato / Statistica",
            ],
            key="quick_preset_selector",
        )
        qp2.button(
            "Applica Stile",
            width="stretch",
            key="apply_quick_style_btn",
            on_click=apply_quick_layout_preset,
            args=(chosen_preset,),
        )

        st.divider()

        template = st.selectbox(
            "Struttura Card",
            ["Dichiarazione / Citazione", "Dato & Numeri", "Notizia / Flash"],
            key="template",
        )
        st.caption("Suggerimento: racchiudi una o più parole tra `*asterischi*` in qualsiasi campo per evidenziarle.")

        kicker = st.text_input("Occhiello / Tema", key="kicker")
        big_number = ""
        if template == "Dato & Numeri":
            big_number = st.text_input("Numero / Dato principale", key="big_number")

        headline = st.text_area(
            "Messaggio principale",
            height=95,
            key="headline",
        )
        headline_banner = st.checkbox(
            "Banner colorato pieno dietro al messaggio principale",
            key="headline_banner",
        )
        if headline_banner:
            bc1, bc2, bc3 = st.columns(3)
            bc1.color_picker("Sfondo banner", key="headline_banner_bg")
            bc2.color_picker("Testo banner", key="headline_banner_text")
            bc3.checkbox("Fascia piena", key="headline_banner_full_width")

            bn1, bn2 = st.columns(2)
            bn1.slider("Margine orizz. banner", 8, 90, key="headline_banner_pad_x")
            bn2.slider("Margine vert. banner", 4, 60, key="headline_banner_pad_y")

        subtext = st.text_area(
            "Sottotitolo / Approfondimento",
            height=75,
            key="subtext",
        )
        author = st.text_input("Firma / Autore / Brand", key="author")

        st.button(
            "Ripristina testi e colori di esempio",
            width="stretch",
            key="reset_demo_btn",
            on_click=reset_to_defaults,
        )

        with st.expander("Importa da testo lungo"):
            st.text_area(
                "Incolla 2-3 frasi per dividerle automaticamente in titolo e sottotitolo",
                height=85,
                key="raw_press_input",
            )
            st.button(
                "Applica testo importato",
                width="stretch",
                key="apply_raw_press_btn",
                on_click=handle_auto_extract_press_release,
            )

    with t_dimensioni:
        preset_format = st.selectbox(
            "Formato anteprima",
            [
                "1:1 Quadrato (1080 x 1080)",
                "4:5 Portrait Instagram (1080 x 1350)",
                "9:16 Story / Reel (1080 x 1920)",
                "16:9 Orizzontale X/FB (1200 x 675)",
                "Personalizzato",
            ],
        )

        if preset_format == "1:1 Quadrato (1080 x 1080)":
            width, height = 1080, 1080
        elif preset_format == "4:5 Portrait Instagram (1080 x 1350)":
            width, height = 1080, 1350
        elif preset_format == "9:16 Story / Reel (1080 x 1920)":
            width, height = 1080, 1920
        elif preset_format == "16:9 Orizzontale X/FB (1200 x 675)":
            width, height = 1200, 675
        else:
            c_w, c_h = st.columns(2)
            width = c_w.number_input("Larghezza (px)", min_value=400, max_value=3000, value=1080, step=10)
            height = c_h.number_input("Altezza (px)", min_value=400, max_value=3000, value=1080, step=10)

        st.markdown("**Dimensioni Font (px su base 1080p)**")
        f1, f2 = st.columns(2)
        size_headline = f1.slider("Grandezza Titolo", 28, 130, key="size_headline")
        size_subtext = f2.slider("Grandezza Sottotitolo", 18, 70, key="size_subtext")

        f3, f4, f5 = st.columns(3)
        size_kicker = f3.slider("Occhiello", 14, 55, key="size_kicker")
        size_number = f4.slider("Dato", 60, 240, key="size_number")
        size_author = f5.slider("Firma", 16, 55, key="size_author")

        st.markdown("**Margini & Struttura**")
        s1, s2, s3 = st.columns(3)
        padding = s1.slider("Margine (px)", 0, 180, key="padding")
        line_spacing = s2.slider("Interlinea", 1.0, 1.6, step=0.02, key="line_spacing")
        bar_width = s3.slider("Bordo (px)", 0, 60, key="bar_width")

        show_footer_line = st.checkbox("Mostra linea separatrice sopra la firma", key="show_footer_line")
        if show_footer_line:
            fl1, fl2 = st.columns(2)
            footer_line_width_pct = fl1.slider(
                "Lunghezza linea (%)", 10, 100, step=5, key="footer_line_width_pct"
            )
            footer_line_thickness = fl2.slider(
                "Spessore linea (px)", 1, 20, key="footer_line_thickness"
            )
        else:
            footer_line_width_pct = st.session_state.get(
                "footer_line_width_pct", DEFAULT_STATE["footer_line_width_pct"]
            )
            footer_line_thickness = st.session_state.get(
                "footer_line_thickness", DEFAULT_STATE["footer_line_thickness"]
            )

        st.markdown("**Posizione & Leggibilità Testo**")
        va1, va2 = st.columns(2)
        horizontal_align = va1.selectbox(
            "Allineamento orizzontale",
            ["Sinistra", "Centrato", "Destra"],
            key="horizontal_align",
        )
        vertical_align = va2.selectbox(
            "Allineamento verticale",
            ["Centrato", "In alto", "In basso"],
            key="vertical_align",
        )

        off1, off2 = st.columns(2)
        horizontal_offset = off1.slider(
            "Sposta orizzontale (px)",
            min_value=-350,
            max_value=350,
            step=5,
            key="horizontal_offset",
        )
        vertical_offset = off2.slider(
            "Sposta verticale (px)",
            min_value=-650,
            max_value=650,
            step=10,
            key="vertical_offset",
        )
        text_shadow = st.checkbox("Ombra sotto i testi (migliora leggibilità su foto)", key="text_shadow")

    (
        bg_image, overlay_opacity, bg_contrast, bg_grayscale, bg_fit_width, bg_zoom, bg_offset_x, bg_offset_y,
        subject_files, subject_size, subject_gap, subject_border, subject_zoom,
        subject_crop_x, subject_crop_y, subject_shape,
        subject_side_by_side, subject_layout, subject_arc_depth, subject_position,
        collage_reserve_footer,
        logo_file, logo_height, logo_position,
        bg_color, accent_color, text_color,
    ) = render_media_and_colors(t_media, t_colori)

config = {
    "width": width,
    "height": height,
    "template": template,
    "kicker": kicker,
    "big_number": big_number,
    "headline": headline,
    "headline_banner": headline_banner,
    "headline_banner_bg": st.session_state.get("headline_banner_bg", DEFAULT_STATE["headline_banner_bg"]),
    "headline_banner_text": st.session_state.get("headline_banner_text", DEFAULT_STATE["headline_banner_text"]),
    "headline_banner_full_width": st.session_state.get("headline_banner_full_width", DEFAULT_STATE["headline_banner_full_width"]),
    "headline_banner_pad_x": st.session_state.get("headline_banner_pad_x", DEFAULT_STATE["headline_banner_pad_x"]),
    "headline_banner_pad_y": st.session_state.get("headline_banner_pad_y", DEFAULT_STATE["headline_banner_pad_y"]),
    "subtext": subtext,
    "author": author,
    "size_headline": size_headline,
    "size_subtext": size_subtext,
    "size_kicker": size_kicker,
    "size_number": size_number,
    "size_author": size_author,
    "padding": padding,
    "line_spacing": line_spacing,
    "bar_width": bar_width,
    "horizontal_align": horizontal_align,
    "vertical_align": vertical_align,
    "horizontal_offset": horizontal_offset,
    "vertical_offset": vertical_offset,
    "text_shadow": text_shadow,
    "bg_image": bg_image,
    "overlay_opacity": overlay_opacity,
    "bg_contrast": bg_contrast,
    "bg_grayscale": bg_grayscale,
    "bg_fit_width": bg_fit_width,
    "bg_zoom": bg_zoom,
    "bg_offset_x": bg_offset_x,
    "bg_offset_y": bg_offset_y,
    "subject_files": subject_files,
    "subject_size": subject_size,
    "subject_gap": subject_gap,
    "subject_border": subject_border,
    "subject_zoom": subject_zoom,
    "subject_crop_x": subject_crop_x,
    "subject_crop_y": subject_crop_y,
    "subject_shape": subject_shape,
    "subject_side_by_side": subject_side_by_side,
    "subject_layout": subject_layout,
    "subject_arc_depth": subject_arc_depth,
    "subject_position": subject_position,
    "collage_reserve_footer": collage_reserve_footer,
    "footer_band_height": st.session_state.get("footer_band_height", DEFAULT_STATE["footer_band_height"]),
    "bg_fill_above": st.session_state.get("bg_fill_above", DEFAULT_STATE["bg_fill_above"]),
    "s1_dx": st.session_state.get("s1_dx", DEFAULT_STATE["s1_dx"]),
    "s1_dy": st.session_state.get("s1_dy", DEFAULT_STATE["s1_dy"]),
    "s1_cy": st.session_state.get("s1_cy", DEFAULT_STATE["s1_cy"]),
    "s2_dx": st.session_state.get("s2_dx", DEFAULT_STATE["s2_dx"]),
    "s2_dy": st.session_state.get("s2_dy", DEFAULT_STATE["s2_dy"]),
    "s2_cy": st.session_state.get("s2_cy", DEFAULT_STATE["s2_cy"]),
    "s3_dx": st.session_state.get("s3_dx", DEFAULT_STATE["s3_dx"]),
    "s3_dy": st.session_state.get("s3_dy", DEFAULT_STATE["s3_dy"]),
    "s3_cy": st.session_state.get("s3_cy", DEFAULT_STATE["s3_cy"]),
    "logo_file": logo_file,
    "logo_height": logo_height,
    "logo_position": logo_position,
    "bg_color": bg_color,
    "accent_color": accent_color,
    "text_color": text_color,
    "show_footer_line": show_footer_line,
    "footer_line_width_pct": footer_line_width_pct,
    "footer_line_thickness": footer_line_thickness,
}

autosave_write()

with preview_container:
    render_preview_panel(config)
