"""校園揪團 GO！｜靜宜大學校園揪團平台"""
from datetime import date, time
import math
import os
from urllib.parse import quote_plus

import folium
import requests
import streamlit as st
from streamlit_folium import st_folium
from streamlit_geolocation import streamlit_geolocation


st.set_page_config(
    page_title="校園揪團 GO！",
    page_icon="🎓",
    layout="wide",
)

# 靜宜大學官方 GPS 位置，作為地圖初始中心。
# 這是校園附近的預設中心，不代表思高學苑門口的精確座標；
# 建立活動時仍必須由主揪實際點擊地圖選點。
MAP_START = [24.2257, 120.5772]
CATEGORIES = [
    "校園讀書會",
    "專題討論",
    "運動約戰",
    "共乘／拼車",
]

# 未設定 GAS 時使用空的本機示範資料，避免把假資料誤認為雲端資料。
DEMO = []


def secret(name):
    try:
        return str(st.secrets.get(name, "")).strip()
    except Exception:
        return os.getenv(name, "").strip()


URL = secret("GAS_WEB_APP_URL")
TOKEN = secret("GAS_API_TOKEN")

if "demo_events" not in st.session_state:
    st.session_state.demo_events = [dict(item) for item in DEMO]
if "demo_joins" not in st.session_state:
    st.session_state.demo_joins = []

for key, value in {
    "pick_lat": MAP_START[0],
    "pick_lng": MAP_START[1],
    "picked": False,
    "handled_click": None,
    "map_center": MAP_START[:],
    "map_zoom": 16,
    "map_key_id": 0,
    "place": "",
    "address": "",
    "origin_lat": None,
    "origin_lng": None,
}.items():
    if key not in st.session_state:
        st.session_state[key] = value


def request_api(endpoint, token, payload):
    response = requests.post(
        endpoint,
        json={**payload, "token": token},
        timeout=20,
    )
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(
            "GAS 回傳的不是 JSON，請檢查部署存取權與 /exec 網址"
        ) from exc
    if data.get("status") != "ok":
        raise RuntimeError(data.get("message", "GAS 回傳錯誤"))
    return data


def gas_post(payload):
    return request_api(URL, TOKEN, payload)


@st.cache_data(ttl=20)
def fetch_events(endpoint, token):
    return request_api(
        endpoint,
        token,
        {"action": "listEvents"},
    ).get("events", [])


def get_events():
    if URL:
        if not TOKEN:
            raise RuntimeError("請設定 GAS_API_TOKEN")
        return fetch_events(URL, TOKEN)
    return st.session_state.demo_events


def distance_km(lat1, lng1, lat2, lng2):
    """Haversine 公式：計算兩點間地表直線距離。"""
    earth_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    value = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return 2 * earth_km * math.asin(math.sqrt(value))


def show_flash_message():
    message = st.session_state.pop("success_message", None)
    if message:
        st.success(message)


def is_full(item):
    try:
        return int(item.get("joined", 0)) >= int(item.get("capacity", 0))
    except (TypeError, ValueError):
        return False


st.title("🎓 校園揪團 GO！")
st.caption(
    "靜宜大學校園揪團平台｜讀書、專題、運動、共乘，找夥伴一起完成！"
)
if URL and TOKEN:
    st.success("已連接 Google 試算表雲端資料")
elif URL and not TOKEN:
    st.error("已設定 GAS_WEB_APP_URL，但尚未設定 GAS_API_TOKEN")
else:
    st.warning(
        "目前是本機示範模式，資料只存在程式執行期間。"
        "要正式寫入 Google 試算表，請設定 GAS_WEB_APP_URL 與 GAS_API_TOKEN。"
    )
show_flash_message()


with st.sidebar:
    st.header("📍 我的出發位置")
    mode = st.radio(
        "選擇出發位置",
        ["瀏覽器目前位置", "手動輸入座標"],
    )
    origin_lat = origin_lng = None

    if mode == "瀏覽器目前位置":
        position = streamlit_geolocation()
        if (
            position
            and position.get("latitude") is not None
            and position.get("longitude") is not None
        ):
            st.session_state.origin_lat = float(position["latitude"])
            st.session_state.origin_lng = float(position["longitude"])

        origin_lat = st.session_state.origin_lat
        origin_lng = st.session_state.origin_lng

        if origin_lat is not None and origin_lng is not None:
            st.success("已取得目前位置")
        else:
            st.caption("按定位按鈕並允許瀏覽器存取位置，也可以改用手動輸入。")
    else:
        origin_lat = st.number_input(
            "緯度",
            min_value=-90.0,
            max_value=90.0,
            value=float(MAP_START[0]),
            format="%.6f",
        )
        origin_lng = st.number_input(
            "經度",
            min_value=-180.0,
            max_value=180.0,
            value=float(MAP_START[1]),
            format="%.6f",
        )

    st.divider()
    st.header("🔎 活動篩選")
    category_filter = st.selectbox(
        "活動類別",
        ["全部"] + CATEGORIES,
    )
    keyword = st.text_input(
        "活動名稱／地標關鍵字",
        placeholder="例如：圖書館、讀書會、體育館",
    )
    hide_full = st.checkbox("隱藏已額滿活動", value=False)
    max_km = st.slider("距離範圍（直線）公里", 1, 50, 20)
    include_unknown = st.checkbox("顯示無法計算距離的活動", value=True)
    st.caption("目前位置不會寫入 Google 試算表。距離為直線距離，不是道路里程。")


left, right = st.columns([1.4, 1])

with left:
    st.header("🧭 附近活動")
    try:
        events = get_events()
    except Exception as exc:
        st.error(f"讀取活動失敗：{exc}")
        events = []

    shown = []
    search_text = keyword.strip().casefold()

    for item in events:
        lat, lng = item.get("lat"), item.get("lng")
        try:
            if (
                origin_lat is not None
                and origin_lng is not None
                and lat is not None
                and lng is not None
            ):
                item["distance"] = distance_km(
                    float(origin_lat),
                    float(origin_lng),
                    float(lat),
                    float(lng),
                )
            else:
                item["distance"] = None
        except (TypeError, ValueError):
            item["distance"] = None

        if category_filter != "全部" and item.get("category") != category_filter:
            continue

        if search_text:
            searchable = " ".join(
                str(item.get(field, ""))
                for field in ("title", "place", "address", "category")
            ).casefold()
            if search_text not in searchable:
                continue

        if hide_full and is_full(item):
            continue

        if item["distance"] is None:
            if include_unknown:
                shown.append(item)
        elif item["distance"] <= max_km:
            shown.append(item)

    shown.sort(
        key=lambda item: (
            item["distance"] if item["distance"] is not None else math.inf
        )
    )

    st.caption(f"符合條件的活動：{len(shown)} 筆")

    if not shown:
        st.info("目前沒有符合條件的活動。可以調整關鍵字、距離或篩選條件。")

    for item in shown:
        with st.container(border=True):
            st.subheader(item.get("title", "未命名活動"))
            st.write(
                f"**{item.get('category', '')}**　｜　"
                f"{item.get('date', '')} {item.get('time', '')}"
            )
            st.write(
                f"📍 {item.get('place', '')}｜{item.get('address', '')}"
            )
            st.write(
                f"主揪：{item.get('host', '')}　"
                f"名額：{item.get('joined', 0)} / {item.get('capacity', 0)}"
            )

            if is_full(item):
                st.error("此活動已額滿")
            else:
                st.success("尚有名額")

            dist = item.get("distance")
            st.metric(
                "直線距離",
                f"{dist:.2f} 公里"
                if dist is not None
                else "尚無座標或尚未定位",
            )

            destination = (
                f"{item.get('lat')},{item.get('lng')}"
                if item.get("lat") is not None
                and item.get("lng") is not None
                else item.get("address", "")
            )
            if origin_lat is not None and origin_lng is not None:
                maps_url = (
                    "https://www.google.com/maps/dir/?api=1"
                    f"&origin={quote_plus(f'{origin_lat},{origin_lng}')}"
                    f"&destination={quote_plus(str(destination))}"
                )
            else:
                maps_url = (
                    "https://www.google.com/maps/search/?api=1"
                    f"&query={quote_plus(str(destination))}"
                )
            st.link_button("開啟 Google Maps 導航", maps_url)

            with st.form(f"join_{item.get('id')}"):
                name = st.text_input(
                    "報名暱稱",
                    key=f"name_{item.get('id')}",
                )
                join = st.form_submit_button(
                    "報名",
                    disabled=is_full(item),
                )

            if join:
                try:
                    if not name.strip():
                        raise ValueError("請填寫報名暱稱")

                    if URL:
                        gas_post(
                            {
                                "action": "joinEvent",
                                "eventId": item["id"],
                                "name": name.strip(),
                            }
                        )
                        fetch_events.clear()
                    else:
                        target = next(
                            row
                            for row in st.session_state.demo_events
                            if row["id"] == item["id"]
                        )
                        already_joined = any(
                            row["eventId"] == item["id"]
                            and row["name"].casefold()
                            == name.strip().casefold()
                            for row in st.session_state.demo_joins
                        )
                        if already_joined:
                            raise ValueError("這個暱稱已經報名")
                        if is_full(target):
                            raise ValueError("活動已額滿")
                        target["joined"] += 1
                        st.session_state.demo_joins.append(
                            {
                                "eventId": item["id"],
                                "name": name.strip(),
                            }
                        )

                    st.session_state.success_message = "報名完成！"
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))


with right:
    st.header("🗺️ 地圖選點開團")
    st.caption(
        "地圖預設顯示靜宜大學校園附近。"
        "主揪必須實際點擊地圖選擇活動位置，才能建立活動。"
    )

    map_obj = folium.Map(
        location=st.session_state.map_center,
        zoom_start=st.session_state.map_zoom,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    if st.session_state.picked:
        selected = [
            float(st.session_state.pick_lat),
            float(st.session_state.pick_lng),
        ]
        folium.Marker(
            selected,
            tooltip="目前選取的活動位置",
            popup="活動地點",
            icon=folium.Icon(color="red", icon="map-marker"),
        ).add_to(map_obj)

    map_key = f"place_picker_{st.session_state.map_key_id}"
    result = st_folium(
        map_obj,
        height=390,
        width=None,
        key=map_key,
        returned_objects=["last_clicked", "bounds", "zoom"],
    )

    if result:
        bounds = result.get("bounds") or {}
        southwest = bounds.get("_southWest")
        northeast = bounds.get("_northEast")
        if southwest and northeast:
            try:
                st.session_state.map_center = [
                    (
                        float(southwest["lat"])
                        + float(northeast["lat"])
                    ) / 2,
                    (
                        float(southwest["lng"])
                        + float(northeast["lng"])
                    ) / 2,
                ]
            except (KeyError, TypeError, ValueError):
                pass

        zoom = result.get("zoom")
        if isinstance(zoom, (int, float)):
            st.session_state.map_zoom = int(zoom)

        click = result.get("last_clicked")
        if (
            click
            and click.get("lat") is not None
            and click.get("lng") is not None
        ):
            new_click = (
                round(float(click["lat"]), 7),
                round(float(click["lng"]), 7),
            )
            if new_click != st.session_state.handled_click:
                st.session_state.handled_click = new_click
                st.session_state.pick_lat = new_click[0]
                st.session_state.pick_lng = new_click[1]
                st.session_state.picked = True
                st.rerun()

    if st.session_state.picked:
        st.success(
            "已選取座標："
            f"{st.session_state.pick_lat:.6f}, "
            f"{st.session_state.pick_lng:.6f}"
        )
    else:
        st.warning("尚未選擇地點，請先在地圖上點擊聚會位置。")

    with st.form("create_event"):
        title = st.text_input("活動名稱")
        category = st.selectbox("活動類別", CATEGORIES)
        event_date = st.date_input(
            "活動日期",
            value=date.today(),
            min_value=date.today(),
        )
        event_time = st.time_input(
            "活動時間",
            value=time(18, 0),
        )
        place = st.text_input(
            "地標／校園建築名稱",
            key="place",
            placeholder="例如：思高學苑、蓋夏圖書館",
        )
        address = st.text_input(
            "地址或補充說明",
            key="address",
            placeholder="例如：靜宜大學校園內",
        )
        host = st.text_input("主揪暱稱")
        capacity = st.number_input(
            "名額（含主揪）",
            min_value=2,
            max_value=30,
            value=5,
        )
        submit = st.form_submit_button(
            "建立活動",
            type="primary",
        )

    if submit:
        if not st.session_state.picked:
            st.warning("請先在地圖上點擊位置，再建立活動。")
        elif not all(
            [
                title.strip(),
                place.strip(),
                address.strip(),
                host.strip(),
            ]
        ):
            st.warning("請填寫活動名稱、地標、地址及主揪暱稱。")
        else:
            payload = {
                "action": "createEvent",
                "title": title.strip(),
                "category": category,
                "date": event_date.isoformat(),
                "time": event_time.strftime("%H:%M"),
                "place": place.strip(),
                "address": address.strip(),
                "capacity": int(capacity),
                "host": host.strip(),
                "lat": st.session_state.pick_lat,
                "lng": st.session_state.pick_lng,
            }

            try:
                if URL:
                    if not TOKEN:
                        raise RuntimeError("請設定 GAS_API_TOKEN")
                    gas_post(payload)
                    fetch_events.clear()
                else:
                    event_id = (
                        f"D{len(st.session_state.demo_events) + 1:03}"
                    )
                    st.session_state.demo_events.append(
                        {
                            **payload,
                            "id": event_id,
                            "joined": 1,
                        }
                    )
                    st.session_state.demo_joins.append(
                        {
                            "eventId": event_id,
                            "name": host.strip(),
                        }
                    )

                st.session_state.picked = False
                st.session_state.handled_click = None
                st.session_state.map_key_id += 1
                st.session_state.success_message = (
                    "活動已建立！主揪已自動占用一個名額。"
                    "若要再開一團，請重新在地圖上選點。"
                )
                st.rerun()
            except Exception as exc:
                st.error(f"建立失敗：{exc}")


st.divider()
st.caption(
    "地圖資料 © OpenStreetMap contributors。"
    "距離使用 Haversine 公式計算球面直線距離，不是開車或步行路程。"
    "活動地點座標會存入試算表；使用者目前位置不會存入試算表。"
)





