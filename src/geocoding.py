
import pandas as pd
import requests
import time
from pathlib import Path

# 项目路径
BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = BASE_DIR / "data" / "raw_food_data.csv"
OUTPUT_FILE = BASE_DIR / "data" / "geocoded_food_data.csv"

# 读取门店数据
df = pd.read_csv(INPUT_FILE, encoding="utf-8-sig")

# 检查必要字段
required = ["store_name", "detailed_address"]

for col in required:
    if col not in df.columns:
        raise ValueError(f"CSV缺少字段：{col}")

# 确保坐标和状态字段存在
for col in ["latitude", "longitude"]:
    if col not in df.columns:
        df[col] = pd.NA

for col in ["geocode_status", "geocode_result"]:
    if col not in df.columns:
        df[col] = ""

# Nominatim API
url = "https://nominatim.openstreetmap.org/search"

headers = {
    "User-Agent": "ShaoyangFoodRecommendation/1.0 (student project)"
}

session = requests.Session()
session.headers.update(headers)

last_request_time = 0

def get_coordinates(address):

    global last_request_time

    # 控制请求频率：每次至少间隔1.1秒
    elapsed = time.time() - last_request_time

    if elapsed < 1.1:
        time.sleep(1.1 - elapsed)

    params = {
        "q": address,
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "cn"
    }

    try:
        last_request_time = time.time()

        response = session.get(
            url,
            params=params,
            timeout=20
        )

        response.raise_for_status()
        results = response.json()

        if not results:
            return None, None, "未找到"

        result = results[0]

        return (
            float(result["lat"]),
            float(result["lon"]),
            result.get("display_name", "")
        )

    except requests.RequestException as e:
        print("请求失败：", e)
        return None, None, "请求异常"


# 逐条处理门店
for index, row in df.iterrows():

    # 已有坐标则不重复查询
    if pd.notna(row["latitude"]) and pd.notna(row["longitude"]):
        continue

    store_name = str(row["store_name"])
    address = str(row["detailed_address"])

    if not address.strip() or address.lower() == "nan":
        df.at[index, "geocode_status"] = "地址缺失"
        continue

    # 补充省市信息，提高地址识别率
    query = f"中国湖南省邵阳市{address}"

    print(f"正在查询：{store_name}")

    lat, lon, result = get_coordinates(query)

    if lat is not None:
        df.at[index, "latitude"] = lat
        df.at[index, "longitude"] = lon
        df.at[index, "geocode_status"] = "待人工核验"
        df.at[index, "geocode_result"] = result

        print(f"坐标：{lat}, {lon}")

    else:
        df.at[index, "geocode_status"] = result
        print("未获得坐标，需要人工处理")

    # 每处理一条就保存，避免中途退出丢失结果
    df.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

print("\n地址转换任务完成！")
print("结果保存位置：", OUTPUT_FILE)

print("\n坐标处理情况：")
print(df["geocode_status"].value_counts(dropna=False))
