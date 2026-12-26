
from pathlib import Path
import math
import pandas as pd


# ============================================================
# 1. 路径配置
# ============================================================

# 项目根目录：当前脚本位于项目根目录/src/下
PROJECT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = PROJECT_DIR / "data" / "raw" / "geocoded_food_data.csv"
OUTPUT_DIR = PROJECT_DIR / "data" / "processed"
REPORT_DIR = PROJECT_DIR / "reports"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 2. GCJ-02 转 WGS-84
# 说明：仅用于中国大陆境内坐标的近似转换
# ============================================================

PI = math.pi
A = 6378245.0
EE = 0.00669342162296594323


def transform_lat(x, y):
    ret = (
        -100.0 + 2.0 * x + 3.0 * y
        + 0.2 * y * y
        + 0.1 * x * y
        + 0.2 * math.sqrt(abs(x))
    )
    ret += (
        (20.0 * math.sin(6.0 * x * PI)
         + 20.0 * math.sin(2.0 * x * PI)) * 2.0 / 3.0
    )
    ret += (
        (20.0 * math.sin(y * PI)
         + 40.0 * math.sin(y / 3.0 * PI)) * 2.0 / 3.0
    )
    ret += (
        (160.0 * math.sin(y / 12.0 * PI)
         + 320 * math.sin(y * PI / 30.0)) * 2.0 / 3.0
    )
    return ret


def transform_lon(x, y):
    ret = (
        300.0 + x + 2.0 * y
        + 0.1 * x * x
        + 0.1 * x * y
        + 0.1 * math.sqrt(abs(x))
    )
    ret += (
        (20.0 * math.sin(6.0 * x * PI)
         + 20.0 * math.sin(2.0 * x * PI)) * 2.0 / 3.0
    )
    ret += (
        (20.0 * math.sin(x * PI)
         + 40.0 * math.sin(x / 3.0 * PI)) * 2.0 / 3.0
    )
    ret += (
        (150.0 * math.sin(x / 12.0 * PI)
         + 300.0 * math.sin(x / 30.0 * PI)) * 2.0 / 3.0
    )
    return ret


def gcj02_to_wgs84(lon, lat):
    """
    GCJ-02 转 WGS-84 近似反算。
    输入、输出顺序均为 longitude, latitude。
    """
    dlat = transform_lat(lon - 105.0, lat - 35.0)
    dlon = transform_lon(lon - 105.0, lat - 35.0)

    radlat = lat / 180.0 * PI
    magic = math.sin(radlat)
    magic = 1 - EE * magic * magic
    sqrt_magic = math.sqrt(magic)

    dlat = (
        dlat * 180.0
        / ((A * (1 - EE)) / (magic * sqrt_magic) * PI)
    )
    dlon = (
        dlon * 180.0
        / (A / sqrt_magic * math.cos(radlat) * PI)
    )

    gcj_lat = lat + dlat
    gcj_lon = lon + dlon

    # 近似反算
    return (
        lon * 2 - gcj_lon,
        lat * 2 - gcj_lat
    )


# ============================================================
# 3. 根据备注和来源判断坐标系
# ============================================================

def identify_coordinate_system(row):
    remarks = str(row.get("remarks", ""))
    source = str(row.get("source_name", ""))
    text = remarks + " " + source

    # 明确说明使用 OSM Photon WGS-84
    if "OSM Photon" in text:
        return "WGS-84", "按来源判断", "OSM Photon地理编码来源，采用WGS-84"
    # 备注明确写明GCJ-02
    if "GCJ-02" in text:
        return "GCJ-02", "明确", "备注明确写明GCJ-02"

    # 携程页面内嵌高德坐标
    if "携程" in text and "高德坐标" in text:
        return "GCJ-02", "按来源推定", "携程页面内嵌高德坐标，需复核来源说明"

    # 360地图坐标，但没有明确说明坐标系
    if "360地图" in text or "360坐标" in text:
        return "待人工确认", "不确定", "360地图来源，但备注未明确标注坐标系"

    return "待人工确认", "不确定", "未能从备注中明确判断坐标系"


# ============================================================
# 4. 读取并检查原始数据
# ============================================================

if not INPUT_FILE.exists():
    raise FileNotFoundError(
        f"找不到输入文件：{INPUT_FILE}\n"
        "请确认CSV已放入 data/raw 文件夹。"
    )

df = pd.read_csv(INPUT_FILE, encoding="utf-8-sig")

required_columns = [
    "store_id",
    "store_name",
    "detailed_address",
    "latitude",
    "longitude",
    "remarks",
    "source_name",
    "source_url",
    "verification_status",
    "geocode_status"
]

missing_columns = [
    col for col in required_columns if col not in df.columns
]

if missing_columns:
    raise ValueError(f"原始CSV缺少必要字段：{missing_columns}")

# 经纬度转为数值，无法转换的内容按缺失处理
df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")

has_coordinates = (
    df["latitude"].notna()
    & df["longitude"].notna()
)

existing = df.loc[has_coordinates].copy()
missing = df.loc[~has_coordinates].copy()


# ============================================================
# 5. 整理已有坐标
# ============================================================

review_records = []

for _, row in existing.iterrows():

    coord_system, confidence, reason = identify_coordinate_system(row)

    lat = float(row["latitude"])
    lon = float(row["longitude"])

    # 基本经纬度范围检查
    coordinate_range_ok = (
        -90 <= lat <= 90
        and -180 <= lon <= 180
    )

    # 只对明确识别的坐标系执行转换
    if coord_system == "GCJ-02" and coordinate_range_ok:
        wgs_lon, wgs_lat = gcj02_to_wgs84(lon, lat)
        conversion_status = "已转换（近似反算）"

    elif coord_system == "WGS-84" and coordinate_range_ok:
        wgs_lon, wgs_lat = lon, lat
        conversion_status = "无需转换"

    else:
        # 不明确时不擅自转换
        wgs_lon, wgs_lat = None, None
        conversion_status = "待人工确认"

    # 地址与点位仍需人工核验
    if confidence == "不确定":
        review_status = "坐标系待确认"
    elif not coordinate_range_ok:
        review_status = "经纬度范围异常"
    else:
        review_status = "待核验点位准确性"

    review_records.append({
        "store_id": row["store_id"],
        "store_name": row["store_name"],
        "district_county": row.get("district_county", ""),
        "detailed_address": row["detailed_address"],

        "original_latitude": lat,
        "original_longitude": lon,

        "coordinate_system": coord_system,
        "system_confidence": confidence,
        "coordinate_source_reason": reason,

        "wgs84_latitude": wgs_lat,
        "wgs84_longitude": wgs_lon,

        "conversion_status": conversion_status,
        "coordinate_range_check": (
            "正常" if coordinate_range_ok else "异常"
        ),

        "verification_status": row["verification_status"],
        "source_name": row["source_name"],
        "source_url": row["source_url"],
        "remarks": row["remarks"],

        "review_status": review_status,
        "manual_check_notes": ""
    })


review_df = pd.DataFrame(review_records)


# ============================================================
# 6. 整理21家缺失坐标的门店
# ============================================================

missing_columns_to_export = [
    "store_id",
    "store_name",
    "food_name",
    "food_category",
    "district_county",
    "town_street",
    "detailed_address",
    "source_name",
    "source_url",
    "remarks",
    "latitude",
    "longitude"
]

missing_export = missing[
    [c for c in missing_columns_to_export if c in missing.columns]
].copy()

missing_export["geocoding_status"] = "待补充"
missing_export["coordinate_source"] = ""
missing_export["coordinate_system"] = ""
missing_export["manual_verification"] = "待核验"
missing_export["manual_notes"] = ""


# ============================================================
# 7. 保存文件
# ============================================================

review_file = OUTPUT_DIR / "coordinate_review.csv"
missing_file = OUTPUT_DIR / "missing_coordinates.csv"
report_file = REPORT_DIR / "coordinate_processing_report.txt"

review_df.to_csv(
    review_file,
    index=False,
    encoding="utf-8-sig"
)

missing_export.to_csv(
    missing_file,
    index=False,
    encoding="utf-8-sig"
)


# ============================================================
# 8. 生成统计报告
# ============================================================

system_counts = (
    review_df["coordinate_system"]
    .value_counts(dropna=False)
    .to_dict()
)

conversion_counts = (
    review_df["conversion_status"]
    .value_counts(dropna=False)
    .to_dict()
)

with open(report_file, "w", encoding="utf-8") as f:

    f.write("邵阳美食门店坐标整理报告\n")
    f.write("=" * 45 + "\n\n")

    f.write(f"原始门店总数：{len(df)}\n")
    f.write(f"已有经纬度门店数：{len(existing)}\n")
    f.write(f"缺失经纬度门店数：{len(missing)}\n\n")

    f.write("已有坐标的坐标系识别情况：\n")
    for key, value in system_counts.items():
        f.write(f"  {key}：{value}\n")

    f.write("\n坐标处理情况：\n")
    for key, value in conversion_counts.items():
        f.write(f"  {key}：{value}\n")

    f.write("\n注意事项：\n")
    f.write("1. 原始CSV未被修改。\n")
    f.write("2. 只有明确识别为GCJ-02的坐标才执行近似反算。\n")
    f.write("3. 坐标系不明确的记录没有擅自转换。\n")
    f.write("4. 转换结果不代表门店点位已经实地核验。\n")
    f.write("5. 后续用于Folium地图前，应完成坐标系和点位审核。\n")


# ============================================================
# 9. 控制台输出
# ============================================================

print("=" * 55)
print("邵阳美食门店坐标整理完成")
print("=" * 55)

print(f"门店总数：{len(df)}")
print(f"已有坐标：{len(existing)}")
print(f"缺失坐标：{len(missing)}")

print("\n坐标系识别统计：")
print(review_df["coordinate_system"].value_counts(dropna=False))

print("\n转换情况：")
print(review_df["conversion_status"].value_counts(dropna=False))

print("\n生成文件：")
print(review_file)
print(missing_file)
print(report_file)

print("\n下一步：打开 coordinate_review.csv，检查坐标系待确认的记录。")
