
import os
import html
import pandas as pd
import folium

from folium.plugins import MarkerCluster


# ============================================================
# 1. 项目路径配置
# ============================================================

PROJECT_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

INPUT_FILE = os.path.join(
    PROJECT_DIR,
    "data",
    "processed",
    "coordinate_review.csv"
)

OUTPUT_DIR = os.path.join(
    PROJECT_DIR,
    "outputs"
)

OUTPUT_MAP = os.path.join(
    OUTPUT_DIR,
    "shaoyang_food_map.html"
)

OUTPUT_VALID = os.path.join(
    OUTPUT_DIR,
    "map_valid_coordinates.csv"
)

OUTPUT_INVALID = os.path.join(
    OUTPUT_DIR,
    "map_excluded_records.csv"
)

OUTPUT_REPORT = os.path.join(
    PROJECT_DIR,
    "reports",
    "map_generation_report.txt"
)

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(os.path.dirname(OUTPUT_REPORT), exist_ok=True)


# ============================================================
# 2. 地图配置
# ============================================================

# 邵阳市地图中心位置
MAP_CENTER = [27.2389, 111.4620]

# 邵阳市大致地理范围，用于发现明显异常坐标
LAT_MIN = 26.0
LAT_MAX = 28.5

LON_MIN = 109.5
LON_MAX = 112.5


# Esri World Street Map
ESRI_TILE_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "World_Street_Map/MapServer/tile/{z}/{y}/{x}"
)

# OpenStreetMap 备用底图
OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


# ============================================================
# 3. CSV读取
# ============================================================

def read_data():

    if not os.path.exists(INPUT_FILE):
        raise FileNotFoundError(
            f"找不到输入文件：{INPUT_FILE}"
        )

    df = pd.read_csv(
        INPUT_FILE,
        encoding="utf-8-sig"
    )

    print("\n数据读取成功")
    print("数据字段：")
    print(df.columns.tolist())

    print(f"\n原始记录数量：{len(df)}")

    return df


# ============================================================
# 4. 检查必要字段
# ============================================================

def check_columns(df):

    required_columns = [
        "store_id",
        "store_name",
        "wgs84_latitude",
        "wgs84_longitude"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"CSV文件缺少必要字段：{missing_columns}"
        )


# ============================================================
# 5. 获取字段内容
# ============================================================

def get_value(row, column):

    if column not in row.index:
        return ""

    value = row[column]

    if pd.isna(value):
        return ""

    return str(value).strip()


# ============================================================
# 6. 判断坐标核验状态
# ============================================================

def get_verification_status(row):

    verification = get_value(
        row,
        "verification_status"
    )

    review = get_value(
        row,
        "review_status"
    )

    notes = get_value(
        row,
        "manual_check_notes"
    )

    combined = (
        verification + " " +
        review + " " +
        notes
    ).lower()

    # 只有明确出现核验通过，才作为已核验
    verified_keywords = [
        "已核验",
        "核验通过",
        "人工确认正确",
        "确认无误",
        "verified",
        "confirmed"
    ]

    if any(
        keyword.lower() in combined
        for keyword in verified_keywords
    ):
        return "已核验"

    return "待核验"


# ============================================================
# 7. 坐标清理与分类
# ============================================================

def clean_coordinates(df):

    check_columns(df)

    df = df.copy()

    # 转换经纬度为数字
    df["wgs84_latitude"] = pd.to_numeric(
        df["wgs84_latitude"],
        errors="coerce"
    )

    df["wgs84_longitude"] = pd.to_numeric(
        df["wgs84_longitude"],
        errors="coerce"
    )

    valid_records = []
    excluded_records = []

    for _, row in df.iterrows():

        latitude = row["wgs84_latitude"]
        longitude = row["wgs84_longitude"]

        reason = ""

        # 判断坐标是否为空
        if pd.isna(latitude) or pd.isna(longitude):

            reason = "WGS-84坐标缺失"

        # 判断纬度范围
        elif not -90 <= latitude <= 90:

            reason = "纬度超出合法范围"

        # 判断经度范围
        elif not -180 <= longitude <= 180:

            reason = "经度超出合法范围"

        # 判断是否处于邵阳大致地理范围
        elif not (
            LAT_MIN <= latitude <= LAT_MAX
            and
            LON_MIN <= longitude <= LON_MAX
        ):

            reason = "坐标超出邵阳大致地理范围"

        if reason:

            excluded = row.to_dict()
            excluded["exclusion_reason"] = reason

            excluded_records.append(excluded)

        else:

            valid = row.to_dict()

            valid["latitude"] = float(latitude)
            valid["longitude"] = float(longitude)

            valid["verification_label"] = (
                get_verification_status(row)
            )

            valid_records.append(valid)

    valid_df = pd.DataFrame(valid_records)

    excluded_df = pd.DataFrame(excluded_records)

    print("\n" + "=" * 50)
    print("坐标清理统计")
    print("=" * 50)

    print(f"原始门店数量：{len(df)}")
    print(f"符合坐标范围的记录：{len(valid_df)}")
    print(f"被排除的记录：{len(excluded_df)}")

    if len(excluded_df) > 0:

        print("\n被排除记录及原因：")

        for _, row in excluded_df.iterrows():

            print(
                f"{row.get('store_id', '')} "
                f"{row.get('store_name', '')}："
                f"{row.get('exclusion_reason', '')}"
            )

    if len(valid_df) > 0:

        print("\n坐标核验状态统计：")

        print(
            valid_df["verification_label"].value_counts()
        )

    return valid_df, excluded_df


# ============================================================
# 8. 美食类别颜色
# ============================================================

def get_color(category):

    category = str(category)

    color_map = {
        "米粉": "red",
        "小吃": "orange",
        "湘菜": "blue",
        "农家菜": "green",
        "烧烤": "purple",
        "火锅": "darkred",
        "甜品": "pink",
        "其他": "gray"
    }

    for key, color in color_map.items():

        if key in category:
            return color

    return "gray"


# ============================================================
# 9. 生成门店弹窗
# ============================================================

def create_popup(row):

    store_id = html.escape(
        get_value(row, "store_id")
    )

    store_name = html.escape(
        get_value(row, "store_name")
    )

    district = html.escape(
        get_value(row, "district_county")
    )

    address = html.escape(
        get_value(row, "detailed_address")
    )

    food_name = html.escape(
        get_value(row, "food_name")
    )

    category = html.escape(
        get_value(row, "food_category")
    )

    source = html.escape(
        get_value(row, "source_name")
    )

    coordinate_system = html.escape(
        get_value(row, "coordinate_system")
    )

    verification = html.escape(
        get_value(row, "verification_label")
    )

    latitude = row["latitude"]
    longitude = row["longitude"]

    popup_html = f"""
    <div style="width:280px;font-family:Arial,sans-serif;">

        <h3 style="color:#2c5f8a;">
            {store_name}
        </h3>

        <hr>

        <b>门店编号：</b>{store_id}<br>

        <b>代表美食：</b>{food_name or "暂无"}<br>

        <b>美食类别：</b>{category or "暂无"}<br>

        <b>所属区县：</b>{district or "暂无"}<br>

        <b>详细地址：</b>{address or "暂无"}<br>

        <hr>

        <b>纬度：</b>{latitude:.6f}<br>

        <b>经度：</b>{longitude:.6f}<br>

        <b>坐标系：</b>WGS-84<br>

        <b>核验状态：</b>{verification}<br>

        <b>坐标来源：</b>{source or "暂无"}

    </div>
    """

    return folium.Popup(
        popup_html,
        max_width=330
    )


# ============================================================
# 10. 生成地图
# ============================================================

def generate_map(df):

    # 初始化地图，不使用默认底图
    food_map = folium.Map(
        location=MAP_CENTER,
        zoom_start=10,
        tiles=None,
        control_scale=True
    )

    # 添加 Esri 底图
    folium.TileLayer(
        tiles=ESRI_TILE_URL,
        attr="Tiles © Esri",
        name="Esri街道地图",
        overlay=False,
        control=True
    ).add_to(food_map)

    # 添加 OpenStreetMap 备用底图
    folium.TileLayer(
        tiles=OSM_TILE_URL,
        attr="© OpenStreetMap contributors",
        name="OpenStreetMap",
        overlay=False,
        control=True,
        show=False
    ).add_to(food_map)

    # 门店聚合
    marker_cluster = MarkerCluster(
        name="美食门店",
        options={
            "showCoverageOnHover": False,
            "maxClusterRadius": 45
        }
    ).add_to(food_map)

    # 分别统计核验状态
    verified_count = 0
    pending_count = 0

    for _, row in df.iterrows():

        latitude = float(row["latitude"])
        longitude = float(row["longitude"])

        store_name = get_value(
            row,
            "store_name"
        )

        category = get_value(
            row,
            "food_category"
        )

        verification = row["verification_label"]

        # 按核验状态区分标记颜色
        if verification == "已核验":

            icon_color = "green"
            verified_count += 1

        else:

            icon_color = "orange"
            pending_count += 1

        # 不同美食类别显示不同颜色提示
        category_color = get_color(category)

        popup = create_popup(row)

        folium.Marker(

            location=[
                latitude,
                longitude
            ],

            popup=popup,

            tooltip=store_name,

            icon=folium.Icon(
                color=icon_color,
                icon="cutlery",
                prefix="fa"
            )

        ).add_to(marker_cluster)

    # 添加地图标题
    title_html = """
    <div style="
        position: fixed;
        top: 10px;
        left: 50%;
        transform: translateX(-50%);
        z-index: 9999;
        background-color: white;
        padding: 10px 20px;
        border-radius: 6px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.3);
        font-size: 18px;
        font-weight: bold;
    ">
        邵阳市特色美食门店分布地图
    </div>
    """

    food_map.get_root().html.add_child(
        folium.Element(title_html)
    )

    # 添加图例
    legend_html = """
    <div style="
        position: fixed;
        bottom: 30px;
        left: 30px;
        z-index: 9999;
        background-color: white;
        padding: 12px;
        border: 1px solid #999;
        border-radius: 5px;
        font-size: 13px;
    ">

        <b>门店坐标核验状态</b><br><br>

        <span style="color:green;">●</span>
        已核验<br>

        <span style="color:orange;">●</span>
        待核验<br>

    </div>
    """

    food_map.get_root().html.add_child(
        folium.Element(legend_html)
    )

    # 添加图层控制器
    folium.LayerControl(
        collapsed=False
    ).add_to(food_map)

    # 自动调整地图视野
    if len(df) > 0:

        locations = df[
            ["latitude", "longitude"]
        ].values.tolist()

        if len(locations) == 1:

            food_map.location = locations[0]
            food_map.zoom_start = 14

        else:

            food_map.fit_bounds(locations)

    # 保存地图
    food_map.save(OUTPUT_MAP)

    print("\n地图生成成功！")
    print(f"地图文件：{OUTPUT_MAP}")

    print(f"地图门店数量：{len(df)}")
    print(f"已核验坐标数量：{verified_count}")
    print(f"待核验坐标数量：{pending_count}")


# ============================================================
# 11. 保存坐标检查文件
# ============================================================

def save_check_files(valid_df, excluded_df):

    # 保存有效坐标
    if len(valid_df) > 0:

        valid_df.to_csv(
            OUTPUT_VALID,
            index=False,
            encoding="utf-8-sig"
        )

    # 保存被排除记录
    if len(excluded_df) > 0:

        excluded_df.to_csv(
            OUTPUT_INVALID,
            index=False,
            encoding="utf-8-sig"
        )

    print("\n坐标检查文件已保存：")

    print(OUTPUT_VALID)

    if len(excluded_df) > 0:
        print(OUTPUT_INVALID)


# ============================================================
# 12. 生成统计报告
# ============================================================

def save_report(original_df, valid_df, excluded_df):

    with open(
        OUTPUT_REPORT,
        "w",
        encoding="utf-8"
    ) as file:

        file.write("邵阳美食门店地图生成报告\n")
        file.write("=" * 50 + "\n\n")

        file.write(
            f"原始门店数量：{len(original_df)}\n"
        )

        file.write(
            f"符合坐标范围的门店：{len(valid_df)}\n"
        )

        file.write(
            f"被排除的门店：{len(excluded_df)}\n"
        )

        if len(valid_df) > 0:

            verified = (
                valid_df["verification_label"] == "已核验"
            ).sum()

            pending = (
                valid_df["verification_label"] == "待核验"
            ).sum()

            file.write(
                f"已核验坐标：{verified}\n"
            )

            file.write(
                f"待核验坐标：{pending}\n"
            )

        file.write("\n被排除记录：\n")

        for _, row in excluded_df.iterrows():

            file.write(
                f"{row.get('store_id', '')} "
                f"{row.get('store_name', '')}："
                f"{row.get('exclusion_reason', '')}\n"
            )

        file.write("\n说明：\n")

        file.write(
            "1. 地图读取 coordinate_review.csv 中的 WGS-84 坐标。\n"
        )

        file.write(
            "2. 坐标范围检查仅用于排除明显异常坐标。\n"
        )

        file.write(
            "3. 坐标范围正常不代表门店位置已经核验。\n"
        )

        file.write(
            "4. 绿色标记表示审核字段中存在明确的核验通过信息。\n"
        )

        file.write(
            "5. 橙色标记表示仍需人工核验。\n"
        )

        file.write(
            "6. 未取得有效坐标的门店不会显示在地图上。\n"
        )

    print("\n地图统计报告已生成：")
    print(OUTPUT_REPORT)


# ============================================================
# 13. 主程序
# ============================================================

def main():

    print("=" * 55)
    print("邵阳美食门店地图生成程序")
    print("=" * 55)

    # 读取数据
    df = read_data()

    # 清理和分类坐标
    valid_df, excluded_df = clean_coordinates(df)

    # 保存坐标检查文件
    save_check_files(
        valid_df,
        excluded_df
    )

    # 生成报告
    save_report(
        df,
        valid_df,
        excluded_df
    )

    # 没有有效坐标时停止
    if len(valid_df) == 0:

        print("\n没有符合条件的坐标，无法生成地图。")
        return

    # 生成地图
    generate_map(valid_df)

    print("\n" + "=" * 55)
    print("全部任务执行完成！")
    print("=" * 55)


if __name__ == "__main__":
    main()
