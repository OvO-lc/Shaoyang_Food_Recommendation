
import csv
import os
import time
import requests

from datetime import datetime


# ============================================================
# 1. 路径配置
# ============================================================

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

INPUT_FILE = os.path.join(
    PROJECT_DIR,
    "data",
    "processed",
    "missing_coordinates.csv"
)

OUTPUT_FILE = os.path.join(
    PROJECT_DIR,
    "data",
    "processed",
    "photon_geocode_candidates.csv"
)

REPORT_FILE = os.path.join(
    PROJECT_DIR,
    "reports",
    "geocoding_query_report.txt"
)


# ============================================================
# 2. Photon API 配置
# ============================================================

PHOTON_URL = "https://photon.komoot.io/api/"

HEADERS = {
    "User-Agent": "ShaoyangFoodRecommendation/1.0 (educational project)"
}

REQUEST_TIMEOUT = 30

# 每次请求之间等待，避免频繁访问公共服务
REQUEST_INTERVAL = 1.5

# 每家门店最多保留的候选数量
MAX_CANDIDATES = 5


# ============================================================
# 3. 创建目录
# ============================================================

os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
os.makedirs(os.path.dirname(REPORT_FILE), exist_ok=True)


# ============================================================
# 4. 读取 CSV 文件
# ============================================================

def read_csv_file(file_path):
    """
    读取 CSV 文件，兼容 UTF-8 BOM 编码。
    """

    if not os.path.exists(file_path):
        raise FileNotFoundError(
            f"找不到输入文件：{file_path}"
        )

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if not reader.fieldnames:
            raise ValueError("CSV 文件没有表头。")

        rows = list(reader)

    return rows


# ============================================================
# 5. 构造查询关键词
# ============================================================

def build_queries(row):
    """
    为每家门店构造多个查询关键词。

    优先使用门店名称和详细地址。
    不使用过于宽泛的行政区名称单独查询。
    """

    store_name = (row.get("store_name") or "").strip()
    district = (row.get("district_county") or "").strip()
    town = (row.get("town_street") or "").strip()
    address = (row.get("detailed_address") or "").strip()

    queries = []

    # 查询1：门店名称 + 详细地址
    if store_name and address:
        queries.append(
            f"{store_name} {address} 邵阳市 湖南省 中国"
        )

    # 查询2：门店名称 + 乡镇街道 + 区县
    if store_name and town and district:
        queries.append(
            f"{store_name} {town} {district} 邵阳市 湖南省 中国"
        )

    # 查询3：门店名称 + 区县
    if store_name and district:
        queries.append(
            f"{store_name} {district} 邵阳市 湖南省 中国"
        )

    # 查询4：仅门店名称
    if store_name:
        queries.append(store_name)

    # 去重，同时保持原有顺序
    unique_queries = []

    for query in queries:
        query = " ".join(query.split())

        if query and query not in unique_queries:
            unique_queries.append(query)

    return unique_queries


# ============================================================
# 6. 判断候选结果是否可能为门店位置
# ============================================================

def classify_candidate(properties):
    """
    过滤道路、行政区等明显不适合作为门店坐标的结果。

    注意：
    通过此判断只表示候选结果值得进一步核验，
    并不代表已经确认是门店的真实位置。
    """

    osm_key = str(properties.get("osm_key") or "").lower()
    osm_value = str(properties.get("osm_value") or "").lower()

    result_type = str(properties.get("type") or "").lower()

    # 道路类结果
    road_values = {
        "motorway",
        "trunk",
        "primary",
        "secondary",
        "tertiary",
        "residential",
        "service",
        "unclassified",
        "road",
        "street",
        "living_street"
    }

    if osm_key == "highway" or osm_value in road_values:
        return False, "道路结果，不可作为门店坐标"

    # 行政区类结果
    if osm_key in {"boundary", "place"}:
        if osm_value in {
            "administrative",
            "region",
            "county",
            "state",
            "district",
            "city",
            "town",
            "village",
            "suburb"
        }:
            return False, "行政区或地名结果，不可直接作为门店坐标"

    # 明显的道路类型
    if result_type in {
        "street",
        "road",
        "county",
        "state",
        "city"
    }:
        return False, "道路或行政区域结果，不可直接使用"

    return True, "候选结果，仍需人工核验"


# ============================================================
# 7. Photon 地理编码查询
# ============================================================

def photon_search(query):
    """
    调用 Photon API。

    Photon 返回的 GeoJSON 坐标顺序为：
    [longitude, latitude]

    Photon 坐标按 WGS-84 处理。
    """

    params = {
        "q": query,
        "limit": 5
    }

    try:

        response = requests.get(
            PHOTON_URL,
            params=params,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        data = response.json()

        return data.get("features", []), None

    except requests.exceptions.Timeout:

        return [], "请求超时"

    except requests.exceptions.HTTPError as error:

        status_code = (
            error.response.status_code
            if error.response is not None
            else "未知"
        )

        return [], f"HTTP错误：{status_code}"

    except requests.exceptions.RequestException as error:

        return [], f"网络请求失败：{error}"

    except ValueError:

        return [], "服务器返回的内容不是有效 JSON"


# ============================================================
# 8. 提取候选结果
# ============================================================

def extract_candidate(feature, store_id, store_name, query):
    """
    提取 Photon 返回的候选信息。
    """

    properties = feature.get("properties", {})

    geometry = feature.get("geometry", {})

    coordinates = geometry.get("coordinates", [])

    if len(coordinates) < 2:
        return None

    # GeoJSON 顺序为 longitude、latitude
    longitude = coordinates[0]
    latitude = coordinates[1]

    try:
        longitude = float(longitude)
        latitude = float(latitude)
    except (TypeError, ValueError):
        return None

    # 经纬度范围检查
    if not (-180 <= longitude <= 180):
        return None

    if not (-90 <= latitude <= 90):
        return None

    usable, judgment = classify_candidate(properties)

    return {
        "store_id": store_id,
        "store_name": store_name,

        "query_used": query,

        "candidate_name": properties.get("name", ""),
        "candidate_type": properties.get("type", ""),
        "osm_key": properties.get("osm_key", ""),
        "osm_value": properties.get("osm_value", ""),
        "osm_id": properties.get("osm_id", ""),

        "latitude": latitude,
        "longitude": longitude,

        "coordinate_system": "WGS-84",
        "coordinate_source": "Photon",

        "candidate_usable": usable,
        "judgment": judgment,

        "district": properties.get("district", ""),
        "city": properties.get("city", ""),
        "county": properties.get("county", ""),
        "state": properties.get("state", ""),

        "manual_verification": "待人工核验"
    }


# ============================================================
# 9. 处理单家门店
# ============================================================

def process_store(row):
    """
    对单家门店执行多个关键词查询。
    最多保留5个去重后的候选结果。
    """

    store_id = (row.get("store_id") or "").strip()
    store_name = (row.get("store_name") or "").strip()

    queries = build_queries(row)

    candidates = []
    seen = set()

    request_errors = []
    successful_requests = 0

    print("\n" + "=" * 60)
    print(f"正在查询：{store_id} - {store_name}")

    for query in queries:

        if len(candidates) >= MAX_CANDIDATES:
            break

        print(f"查询关键词：{query}")

        features, error = photon_search(query)

        if error:
            print(f"查询失败：{error}")
            request_errors.append(error)

            time.sleep(REQUEST_INTERVAL)
            continue

        successful_requests += 1

        print(f"返回候选数量：{len(features)}")

        for feature in features:

            candidate = extract_candidate(
                feature,
                store_id,
                store_name,
                query
            )

            if candidate is None:
                continue

            # 使用 OSM ID 和坐标去重
            unique_key = (
                str(candidate["osm_id"]),
                round(candidate["latitude"], 6),
                round(candidate["longitude"], 6)
            )

            if unique_key in seen:
                continue

            seen.add(unique_key)

            candidates.append(candidate)

            if len(candidates) >= MAX_CANDIDATES:
                break

        time.sleep(REQUEST_INTERVAL)

    # 统计可用候选
    usable_candidates = [
        item for item in candidates
        if item["candidate_usable"]
    ]

    # 确定查询状态
    if usable_candidates:

        status = "FOUND_CANDIDATES"

    elif candidates:

        status = "ONLY_UNSUITABLE_RESULTS"

    elif successful_requests > 0:

        status = "NO_RESULT"

    else:

        status = "REQUEST_ERROR"

    # 没有候选结果时，也保留一条记录
    if not candidates:

        candidates.append({
            "store_id": store_id,
            "store_name": store_name,

            "query_used": " | ".join(queries),

            "candidate_name": "",
            "candidate_type": "",
            "osm_key": "",
            "osm_value": "",
            "osm_id": "",

            "latitude": "",
            "longitude": "",

            "coordinate_system": "",
            "coordinate_source": "",

            "candidate_usable": False,
            "judgment": "未获得有效候选，不能填写坐标",

            "district": "",
            "city": "",
            "county": "",
            "state": "",

            "manual_verification": "需要人工查找"
        })

    # 每条结果补充门店查询状态
    for candidate in candidates:
        candidate["query_status"] = status
        candidate["request_errors"] = "；".join(
            sorted(set(request_errors))
        )

    print(f"查询状态：{status}")
    print(f"候选结果：{len(candidates)}")
    print(f"可进一步核验：{len(usable_candidates)}")

    return candidates, status


# ============================================================
# 10. 保存候选结果 CSV
# ============================================================

def save_candidates(all_candidates):
    """
    保存所有门店的候选结果。
    """

    fieldnames = [
        "store_id",
        "store_name",
        "query_used",

        "candidate_name",
        "candidate_type",
        "osm_key",
        "osm_value",
        "osm_id",

        "latitude",
        "longitude",

        "coordinate_system",
        "coordinate_source",

        "candidate_usable",
        "judgment",

        "district",
        "city",
        "county",
        "state",

        "manual_verification",
        "query_status",
        "request_errors"
    ]

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()

        writer.writerows(all_candidates)

    print("\n候选结果已保存：")
    print(OUTPUT_FILE)


# ============================================================
# 11. 生成查询报告
# ============================================================

def save_report(total, status_count, all_candidates):
    """
    生成地理编码查询报告。
    """

    usable_count = sum(
        1 for item in all_candidates
        if item.get("candidate_usable") is True
    )

    unsuitable_count = sum(
        1 for item in all_candidates
        if item.get("candidate_usable") is False
        and item.get("candidate_name")
    )

    no_candidate_count = sum(
        1 for item in all_candidates
        if not item.get("candidate_name")
    )

    with open(
        REPORT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        file.write("邵阳美食门店地理编码查询报告\n")
        file.write("=" * 50 + "\n\n")

        file.write(
            f"报告生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        )

        file.write(f"待查询门店数量：{total}\n\n")

        file.write("门店查询状态统计：\n")

        for status, count in status_count.items():
            file.write(f"{status}：{count}\n")

        file.write("\n候选结果统计：\n")
        file.write(f"可进一步核验的候选记录：{usable_count}\n")
        file.write(f"道路或行政区等不适用候选：{unsuitable_count}\n")
        file.write(f"没有候选结果的门店记录：{no_candidate_count}\n")

        file.write("\n重要说明：\n")
        file.write("1. Photon 返回的坐标按 WGS-84 处理。\n")
        file.write("2. GeoJSON 坐标顺序为 longitude、latitude。\n")
        file.write("3. 候选坐标不等于门店真实坐标。\n")
        file.write("4. 道路和行政区结果不可直接作为门店坐标。\n")
        file.write("5. 所有候选结果均需要人工核验。\n")
        file.write("6. 本程序不会修改原始门店数据中的经纬度。\n")

    print("\n查询报告已保存：")
    print(REPORT_FILE)


# ============================================================
# 12. 主程序
# ============================================================

def main():

    print("=" * 60)
    print("邵阳美食门店缺失坐标补全程序")
    print("=" * 60)

    print("\n正在读取缺失坐标数据...")

    rows = read_csv_file(INPUT_FILE)

    total = len(rows)

    print(f"读取成功，共 {total} 家门店。")

    all_candidates = []

    status_count = {
        "FOUND_CANDIDATES": 0,
        "ONLY_UNSUITABLE_RESULTS": 0,
        "NO_RESULT": 0,
        "REQUEST_ERROR": 0
    }

    for index, row in enumerate(rows, start=1):

        print(f"\n进度：{index}/{total}")

        candidates, status = process_store(row)

        all_candidates.extend(candidates)

        status_count[status] += 1

    # 保存结果
    save_candidates(all_candidates)

    # 生成报告
    save_report(
        total,
        status_count,
        all_candidates
    )

    print("\n" + "=" * 60)
    print("全部门店查询完成！")
    print("=" * 60)

    print(f"总门店数量：{total}")

    for status, count in status_count.items():
        print(f"{status}：{count}")

    print("\n请检查以下文件：")
    print(OUTPUT_FILE)
    print(REPORT_FILE)

    print("\n注意：候选坐标必须经过人工核验后才能使用。")


if __name__ == "__main__":
    main()
