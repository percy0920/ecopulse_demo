import json
import os
import folium
from groq import Groq
import requests
import streamlit as st
from streamlit_folium import st_folium

# 1. 페이지 기본 설정 (다크 테마 느낌)
st.set_page_config(page_title="Eco-Pulse: Global Wildlife Radar", layout="wide")
st.title("📡 Eco-Pulse: Global Wildlife Radar")
st.caption("Real-time open biodiversity data (GBIF) + AI Field Briefings")

# 2. 사이드바: 검색 필터 & API 키 입력
with st.sidebar:
    st.header("🔍 Search & Filter")
    groq_api_key = st.text_input("Groq API Key (Free)", type="password")
    species_name = st.text_input("Species (Scientific Name)", value="Panthera uncia")
    country_code = st.selectbox("Region (Country Code)", ["IN", "NP", "US", "KR", "JP", "ZA"], index=0)
    limit = st.slider("Max Records", 5, 20, 10)
    run_btn = st.button("Scan Radar", type="primary", use_container_width=True)

# 3. GBIF Open API 데이터 조회 함수 (무료, 키 불필요)
@st.cache_data(ttl=600)
def fetch_gbif_occurrences(scientific_name, country, max_records):
    url = "https://api.gbif.org/v1/occurrence/search"
    params = {
        "scientificName": scientific_name,
        "country": country,
        "hasCoordinate": "true",
        "limit": max_records,
    }
    try:
        res = requests.get(url, params=params, timeout=10)
        res.raise_for_status()
        results = res.json().get("results", [])
        cleaned = []
        for r in results:
            cleaned.append({
                "species": r.get("species", scientific_name),
                "lat": r.get("decimalLatitude"),
                "lon": r.get("decimalLongitude"),
                "elevation": r.get("elevation", "N/A"),
                "date": r.get("eventDate", "Unknown Date")[:10],
                "basis": r.get("basisOfRecord", "OBSERVATION")
            })
        return cleaned
    except Exception as e:
        st.error(f"GBIF API Error: {e}")
        return []

# 4. Groq AI 브리핑 생성 함수 (JSON 스키마 강제 + Fallback 로직 포함)
def generate_ai_briefing(api_key, species, region, records):
    # Fallback 기본값 (API 키 없거나 JSON 파싱 실패 시 작동)
    elevations = [r["elevation"] for r in records if isinstance(r["elevation"], (int, float))]
    elev_summary = f"{min(elevations)}m - {max(elevations)}m" if elevations else "Data unavailable"
    fallback_data = {
        "optimal_elevation": elev_summary,
        "peak_activity_window": "Dawn (05:30 - 08:00) [Estimated]",
        "movement_trend": "Clustered along high-altitude ridges based on recent logs.",
        "ethical_warning": "Maintain at least 100m distance and avoid disturbing natural habitats."
    }

    if not api_key:
        return fallback_data, "Fallback Mode (No API Key)"

    client = Groq(api_key=api_key)
    prompt = f"""
    You are a wildlife data analyst and conservation officer.
    Analyze these GBIF occurrence records for {species} in {region}: {json.dumps(records[:15])}
    Return STRICT JSON ONLY with these exact 4 keys:
    {{
      "optimal_elevation": "string",
      "peak_activity_window": "string",
      "movement_trend": "string (max 15 words)",
      "ethical_warning": "string (max 25 words)"
    }}
    """
    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        parsed = json.loads(completion.choices[0].message.content)
        # 필수 키 검증
        required_keys = ["optimal_elevation", "peak_activity_window", "movement_trend", "ethical_warning"]
        if all(k in parsed and parsed[k] for k in required_keys):
            return parsed, "AI Generated (Llama 3 via Groq)"
        return fallback_data, "Fallback Mode (Schema Validation Failed)"
    except Exception:
        return fallback_data, "Fallback Mode (API Error)"

# 5. 메인 화면 렌더링 (레이더 지도 + AI 브리핑 + 로그 피드)
records = fetch_gbif_occurrences(species_name, country_code, limit)

if not records:
    st.warning("No recent sightings found for this region. Try expanding the search or changing the country code.")
else:
    col_map, col_info = st.columns([1.4, 1])

    with col_map:
        st.subheader("🗺️ Interactive Radar Map")
        center_lat = sum(r["lat"] for r in records) / len(records)
        center_lon = sum(r["lon"] for r in records) / len(records)
        
        # CartoDB Dark Matter 타일 적용
        m = folium.Map(location=[center_lat, center_lon], zoom_start=6, tiles="CartoDB dark_matter")
        for r in records:
            popup_text = f"<b>{r['species']}</b><br>Date: {r['date']}<br>Elev: {r['elevation']}m"
            folium.CircleMarker(
                location=[r["lat"], r["lon"]],
                radius=8,
                color="#00ff88",
                fill=True,
                fill_color="#00ff88",
                fill_opacity=0.6,
                popup=popup_text,
            ).add_to(m)
        st_folium(m, width=700, height=450)

    with col_info:
        st.subheader("📋 Photographer Field Briefing")
        briefing, mode_label = generate_ai_briefing(groq_api_key, species_name, country_code, records)
        st.caption(f"Status: {mode_label}")

        c1, c2 = st.columns(2)
        c1.metric("Optimal Elevation", briefing["optimal_elevation"])
        c2.metric("Peak Activity", briefing["peak_activity_window"])
        
        st.info(f"**Movement Trend:** {briefing['movement_trend']}")
        st.warning(f"⚠️ **Ethical Note:** {briefing['ethical_warning']}")

        # PDF 대용 텍스트 브리핑 다운로드 버튼
        report_text = f"ECO-PULSE FIELD BRIEFING\nSpecies: {species_name} ({country_code})\nElevation: {briefing['optimal_elevation']}\nPeak Time: {briefing['peak_activity_window']}\nTrend: {briefing['movement_trend']}\nEthical Rule: {briefing['ethical_warning']}"
        st.download_button("⬇️ Download Field Briefing (.txt)", data=report_text, file_name="field_briefing.txt")

    st.subheader("📡 Live Sighting Log Feed")
    st.dataframe(records, use_container_width=True)