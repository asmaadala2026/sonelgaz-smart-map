import streamlit as st
import osmnx as ox
import networkx as nx
import folium
from streamlit_folium import st_folium
from collections import deque
import random

st.set_page_config(page_title="نظام الإنذار التلقائي للغاز - السانيا", layout="wide")

st.title("🚨 نظام الكشف التلقائي والعزل الذكي لتسربات الغاز - السانيا (وهران)")
st.markdown("يقوم النظام بمراقبة ضغط الشبكة **تلقائياً**؛ وبمجرد رصد هبوط مفاجئ في الضغط، يحدد مكان التسرب والصمامات الواجب غلقها فوراً.")

# 1. تحميل خريطة بلدية السانيا وتحويلها لشبكة غاز وصمامات
@st.cache_resource
def load_es_senia_network():
    center_point = (35.6478, -0.6240)
    G_raw = ox.graph_from_point(center_point, dist=450, network_type='drive')
    G = G_raw.to_undirected()
    for node in G.nodes():
        G.nodes[node]['has_valve'] = (G.degree(node) >= 3)
        G.nodes[node]['valve_id'] = f"V-{str(node)[-4:]}"
    return G

# 2. خوارزمية العزل الذكي
def isolate_leak(G, leak_edge, broken_valves=set()):
    u, v = leak_edge[0], leak_edge[1]
    valves_to_close = set()
    isolated_nodes = set()
    isolated_edges = set()
    queue = deque([u, v])
    isolated_edges.add(tuple(sorted((u, v))))
    
    while queue:
        curr = queue.popleft()
        if curr in isolated_nodes:
            continue
        if G.nodes[curr].get('has_valve', False) and curr not in broken_valves:
            valves_to_close.add(curr)
            continue
        isolated_nodes.add(curr)
        for neighbor in G.neighbors(curr):
            edge_key = tuple(sorted((curr, neighbor)))
            isolated_edges.add(edge_key)
            if neighbor not in isolated_nodes and neighbor not in valves_to_close:
                queue.append(neighbor)
    return valves_to_close, isolated_edges

with st.spinner("جاري فحص مستشعرات الضغط في شبكة بلدية السانيا تلقائياً..."):
    G = load_es_senia_network()

all_edges = list(G.edges(data=True))

# 3. الكشف التلقائي عن التسرب عند فتح التطبيق (أو عند الضغط على فحص جديد)
if "detected_leak" not in st.session_state:
    st.session_state.detected_leak = random.choice(all_edges)

# زر في الأعلى لمحاكاة رصد تسرب تلقائي جديد أمام أستاذكِ
if st.button("📡 فحص تلقائي جديد للشبكة (محاكاة إنذار مستشعر جديد)"):
    st.session_state.detected_leak = random.choice(all_edges)

u_leak, v_leak, data_leak = st.session_state.detected_leak
street_name = data_leak.get('name', 'شارع فرعي - السانيا')
if isinstance(street_name, list):
    street_name = street_name[0]

# إظهار الإنذار الأحمر تلقائياً
st.error(f"🚨 **تنبيه طارئ تلقائي!** تم رصد هبوط حاد في ضغط الغاز (0.8 Bar) في: **{street_name}** | رمز الأنبوب: `{str(u_leak)[-3:]}-{str(v_leak)[-3:]}`")

# تشغيل خوارزمية العزل تلقائياً
valves_to_close, isolated_edges = isolate_leak(G, (u_leak, v_leak))

# خيار ذكي في حال وجد العامل صماماً عالقاً
broken_selected = st.multiselect(
    "⚠️ في حال وجود صمام عالق/معطل في الميدان، حدده هنا لإعادة حساب خطة العزل فوراً:",
    options=list(valves_to_close),
    format_func=lambda n: f"صمام {G.nodes[n]['valve_id']}"
)

if broken_selected:
    valves_to_close, isolated_edges = isolate_leak(G, (u_leak, v_leak), set(broken_selected))

# مؤشرات الحالة الفورية
col1, col2, col3 = st.columns(3)
col1.metric("🔴 الأنابيب المعزولة", f"{len(isolated_edges)} أنبوب")
col2.metric("🟠 الصمامات المطلوب غلقها", f"{len(valves_to_close)} صمام")
col3.metric("🟢 الأنابيب الآمنة", f"{G.number_of_edges() - len(isolated_edges)} أنبوب")

# 4. رسم الخريطة والتمركز تلقائياً فوق مكان التسرب
leak_lat = (G.nodes[u_leak]['y'] + G.nodes[v_leak]['y']) / 2
leak_lon = (G.nodes[u_leak]['x'] + G.nodes[v_leak]['x']) / 2
m = folium.Map(location=[leak_lat, leak_lon], zoom_start=17, tiles="CartoDB positron")

# رسم الأنابيب
for u, v, data in G.edges(data=True):
    edge_key = tuple(sorted((u, v)))
    coords = [(lat, lon) for lon, lat in data['geometry'].coords] if 'geometry' in data else [(G.nodes[u]['y'], G.nodes[u]['x']), (G.nodes[v]['y'], G.nodes[v]['x'])]
    is_isolated = edge_key in isolated_edges
    folium.PolyLine(coords, color="#E63946" if is_isolated else "#2A9D8F", weight=6 if is_isolated else 3, opacity=0.85).add_to(m)

# علامة حمراء بارزة في نقطة التسرب المكتشفة تلقائياً
folium.Marker(
    location=[leak_lat, leak_lon],
    popup=f"🚨 مصدر التسرب: {street_name}",
    icon=folium.Icon(color="red", icon="exclamation-sign")
).add_to(m)

# رسم الصمامات المطلوب غلقها باللون البرتقالي مع رابط GPS
for v_node in valves_to_close:
    lat, lon = G.nodes[v_node]['y'], G.nodes[v_node]['x']
    v_id = G.nodes[v_node]['valve_id']
    gps_url = f"https://www.google.com/maps/dir/?api=1&destination={lat},{lon}"
    popup_html = f"""
    <div dir="rtl" style="font-family: Arial; width: 180px;">
        <b>صمام عزل: {v_id}</b><br>
        الإجراء: <b>إغلاق فوري (يمين 90°)</b><br>
        <a href="{gps_url}" target="_blank" style="color: #0077B6; font-weight: bold;">📍 افتح المسار في GPS</a>
    </div>
    """
    folium.CircleMarker(
        location=[lat, lon], radius=9, color="#F77F00", fill=True,
        fill_color="#F77F00", fill_opacity=1, popup=folium.Popup(popup_html, max_width=220)
    ).add_to(m)

st_folium(m, width=1100, height=500)

# خطة التدخل الميداني للعمال
st.subheader("📋 أوامر التدخل الميداني الفورية للعمال")
for v_node in valves_to_close:
    lat, lon = G.nodes[v_node]['y'], G.nodes[v_node]['x']
    v_id = G.nodes[v_node]['valve_id']
    gps_link = f"https://www.google.com/maps/dir/?api=1&destination={lat},{lon}"
    st.warning(f"**الصمام `{v_id}`** | الإحداثيات: `{lat:.5f}, {lon:.5f}` | الإجراء: إغلاق كامل | [📍 التوجه عبر GPS]({gps_link})")
