import html
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

try:
    from groq import Groq
except ImportError:
    Groq = None


# =============================================================================
# 1. PAGE CONFIG & CUSTOM DARK RADAR THEME CSS
# =============================================================================
st.set_page_config(
    page_title="Eco-Pulse: Global Wildlife Radar",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    /* Global Dark Radar Background */
    .stApp {
        background-color: #060a0f;
        color: #e2f1ea;
    }
    section[data-testid="stSidebar"] {
        background-color: #0b121b;
        border-right: 1px solid #16302b;
    }
    header[data-testid="stHeader"] {
        background-color: rgba(6, 10, 15, 0.85);
    }

    /* Header Banner */
    .radar-header {
        background: linear-gradient(135deg, #0b1620 0%, #071217 100%);
        border: 1px solid #153c2f;
        border-left: 4px solid #00ff88;
        border-radius: 10px;
        padding: 16px 22px;
        margin-bottom: 16px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 10px;
    }
    .radar-title {
        font-size: 1.55rem;
        font-weight: 700;
        color: #f0fff8;
        letter-spacing: 0.4px;
        margin: 0;
    }
    .radar-subtitle {
        font-size: 0.88rem;
        color: #8ab3a0;
        margin: 4px 0 0 0;
    }
    .radar-badge {
        background-color: rgba(0, 255, 136, 0.12);
        color: #00ff88;
        border: 1px solid rgba(0, 255, 136, 0.45);
        border-radius: 999px;
        padding: 5px 14px;
        font-size: 0.78rem;
        font-weight: 600;
        letter-spacing: 0.8px;
        text-transform: uppercase;
    }

    /* Briefing Cards */
    .briefing-panel {
        background-color: #0b131d;
        border: 1px solid #17342b;
        border-radius: 10px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .briefing-header {
        font-size: 1.05rem;
        font-weight: 700;
        color: #00ff88;
        margin-bottom: 12px;
        letter-spacing: 0.4px;
        border-bottom: 1px solid #16302b;
        padding-bottom: 8px;
    }
    .metric-card {
        background-color: #0f1b27;
        border: 1px solid #1c3b32;
        border-left: 3px solid #00ff88;
        border-radius: 8px;
        padding: 11px 14px;
        margin-bottom: 10px;
    }
    .metric-card-warn {
        background-color: #191512;
        border: 1px solid #4d351d;
        border-left: 3px solid #ffb020;
        border-radius: 8px;
        padding: 11px 14px;
        margin-bottom: 10px;
    }
    .metric-label {
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.9px;
        color: #7ea796;
        margin-bottom: 4px;
        font-weight: 600;
    }
    .metric-label-warn {
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.9px;
        color: #ffb020;
        margin-bottom: 4px;
        font-weight: 600;
    }
    .metric-value {
        font-size: 0.96rem;
        color: #ecf9f3;
        font-weight: 600;
        line-height: 1.4;
    }
    .meta-pill {
        display: inline-block;
        font-size: 0.72rem;
        padding: 3px 9px;
        border-radius: 6px;
        background-color: #102420;
        color: #6ee7b7;
        border: 1px solid #1f4d3f;
        margin-right: 6px;
        margin-bottom: 8px;
    }

    /* Buttons */
    div.stButton > button[kind="primary"] {
        background-color: #00ff88;
        color: #04130c;
        border: none;
        font-weight: 700;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #00d974;
        color: #04130c;
    }
    div.stDownloadButton > button {
        width: 100%;
        background-color: #102520;
        color: #00ff88;
        border: 1px solid #00ff88;
        font-weight: 600;
    }
    div.stDownloadButton > button:hover {
        background-color: #00ff88;
        color: #04130c;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# =============================================================================
# 2. CONSTANTS, PRESETS & HIMALAYAN FALLBACK DATASET
# =============================================================================
GBIF_USER_AGENT = "EcoPulse-WildlifeRadar/1.0 (https://github.com/ecopulse-radar)"
ESRI_DARK_BASE_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
)
ESRI_DARK_REF_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}"
)

SPECIES_PRESETS: Dict[str, Optional[str]] = {
    "Snow Leopard (Panthera uncia)": "Panthera uncia",
    "Bengal Tiger (Panthera tigris)": "Panthera tigris",
    "Giant Panda (Ailuropoda melanoleuca)": "Ailuropoda melanoleuca",
    "Gray Wolf (Canis lupus)": "Canis lupus",
    "Custom Input...": None,
}

REGION_CONFIG: Dict[str, Dict[str, Any]] = {
    "Himalayas / Ladakh & Nepal": {
        "type": "bbox",
        "decimalLatitude": "26.5,36.5",
        "decimalLongitude": "75.0,92.0",
    },
    "India (IN)": {"type": "country", "country": "IN"},
    "Nepal (NP)": {"type": "country", "country": "NP"},
    "China (CN)": {"type": "country", "country": "CN"},
    "United States (US)": {"type": "country", "country": "US"},
    "South Korea (KR)": {"type": "country", "country": "KR"},
}

TIMEFRAME_DAYS: Dict[str, int] = {
    "Last 30 Days": 30,
    "Last 90 Days": 90,
    "Last 1 Year": 365,
}


def get_fallback_snow_leopard_data(limit: int = 15) -> List[Dict[str, Any]]:
    """Built-in Snow Leopard (Panthera uncia) Himalayan sample dataset."""
    today = datetime.now(timezone.utc).date()
    sample_records = [
        {
            "species": "Panthera uncia",
            "lat": 34.1526,
            "lon": 77.5771,
            "elevation": 3850.0,
            "event_date": str(today - timedelta(days=4)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Hemis National Park, Rumbak Valley, Ladakh, India",
            "country": "IN",
        },
        {
            "species": "Panthera uncia",
            "lat": 32.2996,
            "lon": 78.0349,
            "elevation": 4205.0,
            "event_date": str(today - timedelta(days=9)),
            "basis_of_record": "MACHINE_OBSERVATION",
            "locality": "Kibber Wildlife Sanctuary, Spiti Valley, Himachal Pradesh, India",
            "country": "IN",
        },
        {
            "species": "Panthera uncia",
            "lat": 28.6667,
            "lon": 84.0167,
            "elevation": 3920.0,
            "event_date": str(today - timedelta(days=14)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Manang Ridge, Annapurna Conservation Area, Nepal",
            "country": "NP",
        },
        {
            "species": "Panthera uncia",
            "lat": 29.1972,
            "lon": 82.9486,
            "elevation": 4410.0,
            "event_date": str(today - timedelta(days=18)),
            "basis_of_record": "MACHINE_OBSERVATION",
            "locality": "Shey Phoksundo National Park, Upper Dolpo, Nepal",
            "country": "NP",
        },
        {
            "species": "Panthera uncia",
            "lat": 27.8825,
            "lon": 86.7136,
            "elevation": 4650.0,
            "event_date": str(today - timedelta(days=23)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Gokyo Valley, Sagarmatha National Park, Nepal",
            "country": "NP",
        },
        {
            "species": "Panthera uncia",
            "lat": 34.2268,
            "lon": 77.2654,
            "elevation": 3680.0,
            "event_date": str(today - timedelta(days=29)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Ulley Valley, West Ladakh, India",
            "country": "IN",
        },
        {
            "species": "Panthera uncia",
            "lat": 28.2139,
            "lon": 85.5586,
            "elevation": 4120.0,
            "event_date": str(today - timedelta(days=35)),
            "basis_of_record": "MACHINE_OBSERVATION",
            "locality": "Kyanjin Gompa Scree Slope, Langtang National Park, Nepal",
            "country": "NP",
        },
        {
            "species": "Panthera uncia",
            "lat": 32.2281,
            "lon": 78.0725,
            "elevation": 4280.0,
            "event_date": str(today - timedelta(days=44)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Chicham Gorge, Spiti Valley, India",
            "country": "IN",
        },
        {
            "species": "Panthera uncia",
            "lat": 27.7025,
            "lon": 87.9261,
            "elevation": 4520.0,
            "event_date": str(today - timedelta(days=52)),
            "basis_of_record": "MACHINE_OBSERVATION",
            "locality": "Kanchenjunga Conservation Area, Ghunsa Valley, Nepal",
            "country": "NP",
        },
        {
            "species": "Panthera uncia",
            "lat": 33.9721,
            "lon": 77.7042,
            "elevation": 3740.0,
            "event_date": str(today - timedelta(days=61)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Markha Valley Trail, Hemis National Park, India",
            "country": "IN",
        },
        {
            "species": "Panthera uncia",
            "lat": 28.7844,
            "lon": 83.7228,
            "elevation": 3590.0,
            "event_date": str(today - timedelta(days=74)),
            "basis_of_record": "HUMAN_OBSERVATION",
            "locality": "Muktinath Alpine Ridge, Mustang, Nepal",
            "country": "NP",
        },
        {
            "species": "Panthera uncia",
            "lat": 27.8550,
            "lon": 88.6250,
            "elevation": 4380.0,
            "event_date": str(today - timedelta(days=83)),
            "basis_of_record": "MACHINE_OBSERVATION",
            "locality": "Lachen High Plateau, North Sikkim, India",
            "country": "IN",
        },
    ]
    return sample_records[:limit]


# =============================================================================
# 3. GBIF OPEN API CLIENT
# =============================================================================
def resolve_taxon_key(scientific_name: str) -> Tuple[Optional[int], str]:
    """Resolve a scientific name to a GBIF taxonKey via /v1/species/match."""
    url = "https://api.gbif.org/v1/species/match"
    headers = {"User-Agent": GBIF_USER_AGENT}
    try:
        resp = requests.get(
            url,
            params={"name": scientific_name.strip()},
            headers=headers,
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        taxon_key = data.get("usageKey") or data.get("speciesKey")
        canonical = data.get("canonicalName") or data.get("scientificName") or scientific_name
        return taxon_key, canonical
    except requests.RequestException:
        return None, scientific_name


def fetch_gbif_occurrences(
    scientific_name: str,
    region_label: str,
    timeframe_label: str,
    max_records: int,
) -> Tuple[List[Dict[str, Any]], bool, str]:
    """
    Fetch live GBIF occurrence records with coordinates.
    Returns: (records, used_fallback, status_message)
    """
    taxon_key, resolved_name = resolve_taxon_key(scientific_name)
    if not taxon_key:
        fallback = get_fallback_snow_leopard_data(limit=max_records)
        return (
            fallback,
            True,
            f"Could not resolve '{scientific_name}' on GBIF. Loaded Himalayan Snow Leopard fallback dataset.",
        )

    days = TIMEFRAME_DAYS.get(timeframe_label, 90)
    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=days)

    params: Dict[str, Any] = {
        "taxonKey": taxon_key,
        "hasCoordinate": "true",
        "hasGeospatialIssue": "false",
        "eventDate": f"{start_date.isoformat()},{end_date.isoformat()}",
        "limit": min(max(max_records * 2, 20), 100),
    }

    region_spec = REGION_CONFIG.get(region_label, {})
    if region_spec.get("type") == "country":
        params["country"] = region_spec["country"]
    elif region_spec.get("type") == "bbox":
        params["decimalLatitude"] = region_spec["decimalLatitude"]
        params["decimalLongitude"] = region_spec["decimalLongitude"]

    headers = {"User-Agent": GBIF_USER_AGENT}
    try:
        resp = requests.get(
            "https://api.gbif.org/v1/occurrence/search",
            params=params,
            headers=headers,
            timeout=12,
        )
        resp.raise_for_status()
        raw_results = resp.json().get("results", [])
    except requests.RequestException as exc:
        fallback = get_fallback_snow_leopard_data(limit=max_records)
        return (
            fallback,
            True,
            f"GBIF API timeout/error ({type(exc).__name__}). Switched to Himalayan Snow Leopard fallback dataset.",
        )

    cleaned: List[Dict[str, Any]] = []
    for item in raw_results:
        lat = item.get("decimalLatitude")
        lon = item.get("decimalLongitude")
        if lat is None or lon is None:
            continue

        elev_raw = item.get("elevation")
        elevation: Optional[float] = None
        if elev_raw is not None:
            try:
                elevation = float(elev_raw)
            except (ValueError, TypeError):
                elevation = None

        raw_date = item.get("eventDate") or ""
        event_date = raw_date[:10] if len(raw_date) >= 10 else (raw_date or "Unknown")

        locality_parts = [
            item.get("locality"),
            item.get("stateProvince"),
            item.get("country"),
        ]
        locality = ", ".join([p for p in locality_parts if p]) or "Unspecified Locality"

        cleaned.append(
            {
                "species": item.get("species") or resolved_name,
                "lat": round(float(lat), 5),
                "lon": round(float(lon), 5),
                "elevation": elevation,
                "event_date": event_date,
                "basis_of_record": item.get("basisOfRecord") or "OBSERVATION",
                "locality": locality,
                "country": item.get("countryCode") or item.get("country") or "N/A",
            }
        )
        if len(cleaned) >= max_records:
            break

    if not cleaned:
        fallback = get_fallback_snow_leopard_data(limit=max_records)
        return (
            fallback,
            True,
            f"GBIF returned 0 verified sightings for {resolved_name} in {region_label} ({timeframe_label}). "
            "Loaded Himalayan Snow Leopard sample dataset.",
        )

    return (
        cleaned,
        False,
        f"Live GBIF telemetry acquired: {len(cleaned)} sightings for {resolved_name} in {region_label}.",
    )


# =============================================================================
# 4. AI FIELD BRIEFING ENGINE (GROQ LLAMA 3 + VALIDATION + RULE-BASED FALLBACK)
# =============================================================================
def get_secret_groq_key() -> str:
    """Safely read GROQ_API_KEY from st.secrets without crashing if absent."""
    try:
        return str(st.secrets.get("GROQ_API_KEY", "")).strip()
    except Exception:
        return ""


def compute_elevation_stats(records: List[Dict[str, Any]]) -> Tuple[Optional[float], Optional[float], str]:
    """Compute min/max elevation from records and return formatted elevation band."""
    elevs = [r["elevation"] for r in records if r.get("elevation") is not None]
    if not elevs:
        return None, None, "Unrecorded (Verify local topography)"
    min_e = min(elevs)
    max_e = max(elevs)
    if abs(max_e - min_e) < 1:
        return min_e, max_e, f"{int(round(min_e)):,}m"
    return min_e, max_e, f"{int(round(min_e)):,}m – {int(round(max_e)):,}m"


def truncate_words(text: str, max_words: int) -> str:
    """Enforce strict word count guardrail."""
    words = text.strip().split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(",;:") + "."


def build_rule_based_briefing(
    records: List[Dict[str, Any]],
    species_name: str,
    region_label: str,
    reason: str,
) -> Dict[str, Any]:
    """Deterministic statistical fallback briefing when Groq is unavailable."""
    min_e, max_e, elev_band = compute_elevation_stats(records)

    species_lower = species_name.lower()
    if "uncia" in species_lower or "tigris" in species_lower or "lupus" in species_lower:
        peak_window = "Dawn (05:30 – 08:00) & Dusk (17:00 – 19:30)"
    else:
        peak_window = "Early Morning (06:00 – 09:30)"

    lats = [r["lat"] for r in records]
    lons = [r["lon"] for r in records]
    lat_span = max(lats) - min(lats) if lats else 0.0
    lon_span = max(lons) - min(lons) if lons else 0.0

    if lat_span > lon_span:
        trend = f"Sightings cluster along a north-south corridor across {region_label}."
    else:
        trend = f"Sightings disperse along an east-west ridge corridor across {region_label}."

    ethical_warning = (
        "Respect protected zones, maintain 100m minimum distance, "
        "and strictly prohibit flash photography, drones, or baiting."
    )

    return {
        "optimal_elevation": elev_band,
        "peak_activity_window": peak_window,
        "movement_trend": truncate_words(trend, 15),
        "ethical_warning": truncate_words(ethical_warning, 25),
        "engine_mode": f"Rule-Based Statistical Engine ({reason})",
        "elevation_check": "Computed directly from GBIF telemetry" if min_e is not None else "No elevation in records",
    }


def validate_and_guardrail_briefing(
    ai_json: Dict[str, Any],
    records: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Cross-check AI optimal_elevation against actual GBIF min/max elevation
    and enforce strict schema & word-count guardrails.
    """
    required_keys = [
        "optimal_elevation",
        "peak_activity_window",
        "movement_trend",
        "ethical_warning",
    ]
    for key in required_keys:
        if key not in ai_json or not isinstance(ai_json[key], str) or not ai_json[key].strip():
            raise ValueError(f"Missing or invalid JSON key: {key}")

    min_e, max_e, actual_band = compute_elevation_stats(records)
    ai_elev_str = ai_json["optimal_elevation"].strip()
    elevation_check = "Verified against GBIF records"

    if min_e is not None and max_e is not None:
        raw_nums = re.findall(r"\d[\d,]*", ai_elev_str)
        parsed_nums = [int(n.replace(",", "")) for n in raw_nums]
        tolerance = 250.0
        if not parsed_nums or any(
            val < (min_e - tolerance) or val > (max_e + tolerance) for val in parsed_nums
        ):
            ai_elev_str = actual_band
            elevation_check = f"Guardrail overridden to actual GBIF range ({actual_band})"
    else:
        elevation_check = "No numeric elevation in GBIF records"

    ethical_text = ai_json["ethical_warning"].strip()
    if "100m" not in ethical_text.lower() and "100 m" not in ethical_text.lower():
        ethical_text = (
            "Respect protected zones, keep 100m minimum distance, "
            "and avoid flash photography or baiting."
        )

    return {
        "optimal_elevation": ai_elev_str,
        "peak_activity_window": ai_json["peak_activity_window"].strip(),
        "movement_trend": truncate_words(ai_json["movement_trend"], 15),
        "ethical_warning": truncate_words(ethical_text, 25),
        "engine_mode": "Groq Llama-3.1-8b-instant (Live AI)",
        "elevation_check": elevation_check,
    }


def generate_field_briefing(
    records: List[Dict[str, Any]],
    species_name: str,
    region_label: str,
    api_key: str,
) -> Dict[str, Any]:
    """Generate strict JSON photographer briefing via Groq SDK with automatic fallback."""
    if not api_key:
        return build_rule_based_briefing(records, species_name, region_label, "No Groq API Key")
    if Groq is None:
        return build_rule_based_briefing(records, species_name, region_label, "groq SDK not installed")

    subset = records[:15]
    compact_records = [
        {
            "lat": r["lat"],
            "lon": r["lon"],
            "elevation_m": r["elevation"],
            "date": r["event_date"],
            "locality": r["locality"],
        }
        for r in subset
    ]

    system_prompt = (
        "You are an expert wildlife field biologist and conservation photography advisor. "
        "Analyze the provided GBIF wildlife sighting records and return ONLY a valid JSON object "
        "with exactly these 4 string keys:\n"
        "- optimal_elevation: Elevation band in meters based strictly on the provided records (e.g., \"3,500m – 4,200m\").\n"
        "- peak_activity_window: Best photography activity window (e.g., \"Dawn (05:30 – 08:00)\").\n"
        "- movement_trend: Concise spatial/temporal movement summary (MAX 15 words).\n"
        "- ethical_warning: Conservation ethics warning highlighting protected zones, 100m minimum distance, "
        "and no flash or baiting (MAX 25 words).\n"
        "Output raw JSON only. No markdown, no extra keys."
    )

    user_prompt = (
        f"Species: {species_name}\n"
        f"Region: {region_label}\n"
        f"Sighting Records ({len(compact_records)} entries):\n"
        f"{json.dumps(compact_records, ensure_ascii=False)}"
    )

    try:
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=300,
            response_format={"type": "json_object"},
        )
        raw_content = completion.choices[0].message.content or ""
        cleaned_content = raw_content.strip().strip("`")
        if cleaned_content.startswith("json"):
            cleaned_content = cleaned_content[4:].strip()
        parsed = json.loads(cleaned_content)
        return validate_and_guardrail_briefing(parsed, records)
    except Exception as exc:
        return build_rule_based_briefing(
            records,
            species_name,
            region_label,
            f"Fallback triggered: {type(exc).__name__}",
        )


def format_briefing_txt(
    species_name: str,
    region_label: str,
    timeframe_label: str,
    briefing: Dict[str, Any],
    records: List[Dict[str, Any]],
) -> str:
    """Create downloadable plain-text field briefing sheet."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "================================================================",
        "          ECO-PULSE: GLOBAL WILDLIFE RADAR BRIEFING             ",
        "================================================================",
        f"Generated At       : {timestamp}",
        f"Target Species     : {species_name}",
        f"Target Region      : {region_label}",
        f"Timeframe          : {timeframe_label}",
        f"Sightings Analyzed : {len(records)}",
        f"Briefing Engine    : {briefing['engine_mode']}",
        f"Elevation Audit    : {briefing['elevation_check']}",
        "----------------------------------------------------------------",
        f"OPTIMAL ELEVATION    : {briefing['optimal_elevation']}",
        f"PEAK ACTIVITY WINDOW : {briefing['peak_activity_window']}",
        f"MOVEMENT TREND       : {briefing['movement_trend']}",
        f"ETHICAL WARNING      : {briefing['ethical_warning']}",
        "----------------------------------------------------------------",
        "RECENT SIGHTING COORDINATES:",
    ]
    for idx, rec in enumerate(records, start=1):
        elev_str = f"{int(round(rec['elevation'])):,}m" if rec["elevation"] is not None else "N/A"
        lines.append(
            f"  {idx:02d}. [{rec['event_date']}] ({rec['lat']}, {rec['lon']}) | "
            f"Elev: {elev_str} | {rec['basis_of_record']} | {rec['locality']}"
        )
    lines.append("================================================================")
    return "\n".join(lines)


# =============================================================================
# 5. INTERACTIVE RADAR MAP BUILDER (FOLIUM + PULSING NEON-GREEN RINGS)
# =============================================================================
def build_radar_map(records: Optional[List[Dict[str, Any]]] = None) -> folium.Map:
    """Build dark-mode Esri radar map. Global view if records is None, zoomed radar if populated."""
    if records:
        avg_lat = sum(r["lat"] for r in records) / len(records)
        avg_lon = sum(r["lon"] for r in records) / len(records)
        center = [avg_lat, avg_lon]
        zoom = 6
    else:
        center = [20.0, 10.0]
        zoom = 2

    m = folium.Map(
        location=center,
        zoom_start=zoom,
        tiles=None,
        control_scale=True,
        prefer_canvas=False,
    )

    folium.TileLayer(
        tiles=ESRI_DARK_BASE_URL,
        attr="Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ",
        name="Esri Dark Gray Canvas",
        overlay=False,
        control=False,
    ).add_to(m)

    folium.TileLayer(
        tiles=ESRI_DARK_REF_URL,
        attr="Labels &copy; Esri",
        name="Dark Labels",
        overlay=True,
        control=False,
        opacity=0.65,
    ).add_to(m)

    # Inject CSS animation for pulsing neon-green radar rings
    pulse_css = """
    <style>
        @keyframes ecoRadarPulseOuter {
            0%   { stroke-opacity: 0.75; fill-opacity: 0.22; }
            50%  { stroke-opacity: 0.15; fill-opacity: 0.04; }
            100% { stroke-opacity: 0.75; fill-opacity: 0.22; }
        }
        @keyframes ecoRadarPulseMid {
            0%   { stroke-opacity: 0.90; fill-opacity: 0.35; }
            50%  { stroke-opacity: 0.35; fill-opacity: 0.10; }
            100% { stroke-opacity: 0.90; fill-opacity: 0.35; }
        }
        .radar-ring-outer {
            animation: ecoRadarPulseOuter 2.4s ease-in-out infinite;
        }
        .radar-ring-mid {
            animation: ecoRadarPulseMid 2.4s ease-in-out infinite 0.35s;
        }
        .leaflet-popup-content-wrapper {
            background: #0a141d !important;
            color: #e6f7ef !important;
            border: 1px solid #00ff88 !important;
            border-radius: 8px !important;
        }
        .leaflet-popup-tip {
            background: #0a141d !important;
        }
    </style>
    """
    m.get_root().html.add_child(folium.Element(pulse_css))

    if records:
        for rec in records:
            elev_str = (
                f"{int(round(rec['elevation'])):,} m"
                if rec["elevation"] is not None
                else "N/A"
            )
            popup_html = f"""
            <div style="font-family: -apple-system, BlinkMacSystemFont, sans-serif;
                        font-size: 12.5px; line-height: 1.5; min-width: 220px;">
                <div style="color: #00ff88; font-weight: 700; font-size: 13.5px;
                            border-bottom: 1px solid #1d4436; padding-bottom: 4px; margin-bottom: 6px;">
                    📡 {html.escape(str(rec['species']))}
                </div>
                <div><b style="color:#85b8a1;">Coordinates:</b> {rec['lat']}, {rec['lon']}</div>
                <div><b style="color:#85b8a1;">Elevation:</b> {elev_str}</div>
                <div><b style="color:#85b8a1;">Observed Date:</b> {html.escape(str(rec['event_date']))}</div>
                <div><b style="color:#85b8a1;">Verification Source:</b> {html.escape(str(rec['basis_of_record']))}</div>
                <div><b style="color:#85b8a1;">Locality:</b> {html.escape(str(rec['locality']))}</div>
            </div>
            """
            popup = folium.Popup(popup_html, max_width=310)

            # Outer pulsing radar ring
            folium.CircleMarker(
                location=[rec["lat"], rec["lon"]],
                radius=18,
                color="#00ff88",
                weight=1.2,
                fill=True,
                fill_color="#00ff88",
                fill_opacity=0.14,
                class_name="radar-ring-outer",
            ).add_to(m)

            # Middle pulsing radar ring
            folium.CircleMarker(
                location=[rec["lat"], rec["lon"]],
                radius=10,
                color="#00ff88",
                weight=1.5,
                fill=True,
                fill_color="#00ff88",
                fill_opacity=0.28,
                class_name="radar-ring-mid",
            ).add_to(m)

            # Core bright neon-green marker with interactive popup
            folium.CircleMarker(
                location=[rec["lat"], rec["lon"]],
                radius=4.5,
                color="#ffffff",
                weight=1.0,
                fill=True,
                fill_color="#00ff88",
                fill_opacity=0.98,
                popup=popup,
                tooltip=f"{rec['species']} ({rec['event_date']})",
            ).add_to(m)

    return m


# =============================================================================
# 6. SESSION STATE INITIALIZATION
# =============================================================================
if "scan_active" not in st.session_state:
    st.session_state.scan_active = False
if "records" not in st.session_state:
    st.session_state.records = []
if "briefing" not in st.session_state:
    st.session_state.briefing = None
if "status_msg" not in st.session_state:
    st.session_state.status_msg = ""
if "used_fallback" not in st.session_state:
    st.session_state.used_fallback = False
if "active_species" not in st.session_state:
    st.session_state.active_species = "Panthera uncia"
if "active_region" not in st.session_state:
    st.session_state.active_region = "Himalayas / Ladakh & Nepal"
if "active_timeframe" not in st.session_state:
    st.session_state.active_timeframe = "Last 90 Days"


# =============================================================================
# 7. SIDEBAR CONTROLS
# =============================================================================
with st.sidebar:
    st.markdown("### 📡 Radar Control Panel")
    st.caption("Configure target wildlife telemetry and AI field briefing.")

    species_choice = st.selectbox(
        "Target Species",
        options=list(SPECIES_PRESETS.keys()),
        index=0,
    )

    if species_choice == "Custom Input...":
        scientific_name = st.text_input(
            "Scientific Name (GBIF)",
            value="Ursus arctos",
            placeholder="e.g., Panthera pardus",
        ).strip()
    else:
        scientific_name = SPECIES_PRESETS[species_choice] or "Panthera uncia"

    region_choice = st.selectbox(
        "Monitoring Region",
        options=list(REGION_CONFIG.keys()),
        index=0,
    )

    timeframe_choice = st.selectbox(
        "Observation Timeframe",
        options=list(TIMEFRAME_DAYS.keys()),
        index=1,
    )

    max_records = st.slider(
        "Max Records",
        min_value=5,
        max_value=20,
        value=12,
        step=1,
    )

    st.divider()
    groq_input_key = st.text_input(
        "Groq API Key (Optional)",
        type="password",
        placeholder="gsk_...",
        help="Leave blank to use st.secrets['GROQ_API_KEY'] or automatic rule-based briefing.",
    )
    effective_groq_key = groq_input_key.strip() or get_secret_groq_key()

    col_scan, col_reset = st.columns(2)
    scan_clicked = col_scan.button("🔍 Scan Radar", type="primary", use_container_width=True)
    reset_clicked = col_reset.button("🌍 World View", use_container_width=True)

    st.divider()
    st.caption("Data: GBIF Open API v1 | Tiles: Esri Dark Gray | AI: Groq Llama 3.1")


# =============================================================================
# 8. ACTION HANDLERS
# =============================================================================
if reset_clicked:
    st.session_state.scan_active = False
    st.session_state.records = []
    st.session_state.briefing = None
    st.session_state.status_msg = ""
    st.session_state.used_fallback = False

if scan_clicked:
    if not scientific_name:
        st.sidebar.error("Please enter a valid scientific name.")
    else:
        with st.spinner(f"Scanning GBIF telemetry for {scientific_name} in {region_choice}..."):
            recs, used_fb, msg = fetch_gbif_occurrences(
                scientific_name=scientific_name,
                region_label=region_choice,
                timeframe_label=timeframe_choice,
                max_records=max_records,
            )
            display_species = recs[0]["species"] if recs else scientific_name
            briefing_result = generate_field_briefing(
                records=recs,
                species_name=display_species,
                region_label=region_choice,
                api_key=effective_groq_key,
            )

        st.session_state.scan_active = True
        st.session_state.records = recs
        st.session_state.briefing = briefing_result
        st.session_state.status_msg = msg
        st.session_state.used_fallback = used_fb
        st.session_state.active_species = display_species
        st.session_state.active_region = region_choice
        st.session_state.active_timeframe = timeframe_choice


# =============================================================================
# 9. MAIN DASHBOARD LAYOUT
# =============================================================================
mode_badge = "ACTIVE TELEMETRY LOCK" if st.session_state.scan_active else "GLOBAL STANDBY"
st.markdown(
    f"""
    <div class="radar-header">
        <div>
            <p class="radar-title">📡 Eco-Pulse: Global Wildlife Radar</p>
            <p class="radar-subtitle">
                Real-Time GBIF Biodiversity Telemetry &amp; Conservation Photographer Field Briefing
            </p>
        </div>
        <span class="radar-badge">{mode_badge}</span>
    </div>
    """,
    unsafe_allow_html=True,
)

if not st.session_state.scan_active:
    # Initial State: Full-Width Dark-Mode World View
    st.info(
        "Select a target species and region in the sidebar, then click **Scan Radar** "
        "to acquire live GBIF sightings and generate a field briefing."
    )
    world_map = build_radar_map(records=None)
    st_folium(
        world_map,
        use_container_width=True,
        height=580,
        returned_objects=[],
        key="eco_pulse_world_map",
    )
else:
    # Search & Zoom-In State
    if st.session_state.used_fallback:
        st.warning(st.session_state.status_msg)
    else:
        st.success(st.session_state.status_msg)

    map_col, brief_col = st.columns([1.85, 1.15], gap="medium")

    with map_col:
        radar_map = build_radar_map(records=st.session_state.records)
        st_folium(
            radar_map,
            use_container_width=True,
            height=540,
            returned_objects=[],
            key="eco_pulse_active_map",
        )

    with brief_col:
        b = st.session_state.briefing or {}
        st.markdown(
            f"""
            <div class="briefing-panel">
                <div class="briefing-header">📸 Photographer Field Briefing</div>
                <div>
                    <span class="meta-pill">{html.escape(str(b.get('engine_mode', 'Engine')))}</span>
                    <span class="meta-pill">{html.escape(str(b.get('elevation_check', 'Audited')))}</span>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Optimal Elevation</div>
                    <div class="metric-value">{html.escape(str(b.get('optimal_elevation', 'N/A')))}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Peak Activity Window</div>
                    <div class="metric-value">{html.escape(str(b.get('peak_activity_window', 'N/A')))}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Movement Trend</div>
                    <div class="metric-value">{html.escape(str(b.get('movement_trend', 'N/A')))}</div>
                </div>
                <div class="metric-card-warn">
                    <div class="metric-label-warn">⚠ Ethical &amp; Conservation Warning</div>
                    <div class="metric-value">{html.escape(str(b.get('ethical_warning', 'N/A')))}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        briefing_txt = format_briefing_txt(
            species_name=st.session_state.active_species,
            region_label=st.session_state.active_region,
            timeframe_label=st.session_state.active_timeframe,
            briefing=b,
            records=st.session_state.records,
        )
        safe_filename = re.sub(r"[^a-zA-Z0-9_-]+", "_", st.session_state.active_species.lower())
        st.download_button(
            label="⬇ Download Field Briefing Sheet (.txt)",
            data=briefing_txt,
            file_name=f"ecopulse_briefing_{safe_filename}.txt",
            mime="text/plain",
            use_container_width=True,
        )

    # Live Sighting Log Feed
    st.markdown("### 📋 Live Sighting Log Feed")
    df = pd.DataFrame(st.session_state.records)
    df_display = df.rename(
        columns={
            "species": "Species",
            "event_date": "Observed Date",
            "lat": "Latitude",
            "lon": "Longitude",
            "elevation": "Elevation (m)",
            "basis_of_record": "Verification Source",
            "locality": "Locality",
            "country": "Country",
        }
    )[
        [
            "Species",
            "Observed Date",
            "Latitude",
            "Longitude",
            "Elevation (m)",
            "Verification Source",
            "Locality",
            "Country",
        ]
    ]

    st.dataframe(
        df_display,
        use_container_width=True,
        hide_index=True,
    )