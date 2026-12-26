
import pandas as pd
import folium
from pathlib import Path

# 项目根目录
BASE_DIR = Path(__file__).resolve().parent.parent

# 读取数据
data_path = BASE_DIR / "data" / "cleaned_food_data.csv"
df = pd.read_csv(data_path)

# 检查必要字段
required_columns = [
    "store_name",
    "detailed_address",
    "per_capita_price_cny",
    "taste_features",
    "signature_dishes",
    "latitude",
    "longitude"
]

for col in required_columns:
    if col not in df.columns:
        raise ValueError(f"缺少必要字段：{col}")

# 删除没有有效坐标的记录
df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")

df = df.dropna(subset=["latitude", "longitude"])

# 检查邵阳地区大致坐标范围
df = df[
    df["latitude"].between(25, 29)
    & df["longitude"].between(109, 113)
]

# 创建地图
food_map = folium.Map(
    location=[27.24, 111.47],
    zoom_start=11,
    tiles="OpenStreetMap"
)

# 创建门店标记
for _, row in df.iterrows():

    popup_text = f"""
    <b>门店名称：</b>{row['store_name']}<br>
    <b>详细地址：</b>{row['detailed_address']}<br>
    <b>人均价格：</b>{row['per_capita_price_cny']}元<br>
    <b>口味特点：</b>{row['taste_features']}<br>
    <b>特色菜品：</b>{row['signature_dishes']}
    """

    folium.Marker(
        location=[
            row["latitude"],
            row["longitude"]
        ],
        popup=folium.Popup(
            popup_text,
            max_width=300
        ),
        tooltip=row["store_name"],
        icon=folium.Icon(
            color="red",
            icon="cutlery",
            prefix="fa"
        )
    ).add_to(food_map)

# 保存地图
output_path = BASE_DIR / "outputs" / "shaoyang_food_map.html"
output_path.parent.mkdir(parents=True, exist_ok=True)

food_map.save(str(output_path))

print("美食地图生成成功！")
print(f"成功标注门店数量：{len(df)}")
print(f"地图保存位置：{output_path}")
