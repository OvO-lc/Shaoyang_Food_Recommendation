# -*- coding: utf-8 -*-
"""
邵阳美食数据集 · 经纬度补全辅助脚本（可选，需自备高德 Web 服务 Key）

背景：本次采集在无 Key 环境下无法取得门店级坐标（OSM Nominatim 超时、
高德地图/百度地图详情页不内嵌坐标、Baidu 检索接口要求验证码），
按"宁可留空不编造"的口径，raw_food_data.csv 的 latitude/longitude 一律留空。
本脚本用于在拿到高德 Key 后一次性补齐坐标。

用法（Windows PowerShell）：
    $env:AMAP_KEY="你的高德Web服务Key"
    python geocode_stores.py

说明：
1. 高德返回的是 GCJ-02 坐标（火星坐标系），与高德/腾讯地图一致；若要在
   OpenStreetMap / QGIS 的 WGS-84 底图上使用，需再做 GCJ-02 → WGS-84 转换。
2. 只有地理编码精度达到"门牌号/兴趣点/单元号/住宅区/楼栋/村庄"才写入，
   精度为"道路/乡镇/区县/城市"的一律跳过，避免制造虚假定位。
3. 写入后会在该行 remarks 追加坐标口径说明，并把 latitude/longitude 写回
   raw_food_data.csv；建议随后人工抽检 5~10 条。
"""
import csv, json, os, ssl, sys, time, urllib.parse, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE, "raw_food_data.csv")
KEY = os.environ.get("AMAP_KEY", "").strip()

GOOD_LEVEL = {"门牌号", "兴趣点", "单元号", "住宅区", "楼栋", "村庄", "热点商圈"}
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

if not KEY:
    print("未设置 AMAP_KEY 环境变量，脚本退出。申请地址：https://lbs.amap.com/")
    sys.exit(1)
if not os.path.exists(CSV_PATH):
    print("找不到 raw_food_data.csv:", CSV_PATH)
    sys.exit(1)

with open(CSV_PATH, "r", encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))
head, data = rows[0], rows[1:]
i_addr, i_lat, i_lng, i_rem = head.index("detailed_address"), head.index("latitude"), head.index("longitude"), head.index("remarks")
i_dist, i_town = head.index("district_county"), head.index("town_street")

filled = skipped = failed = 0
for r in data:
    if r[i_lat].strip() and r[i_lng].strip():
        continue
    addr = "湖南省邵阳市" + r[i_dist] + (r[i_town] or "") + r[i_addr]
    q = urllib.parse.urlencode({"key": KEY, "address": addr, "city": "邵阳"})
    try:
        with urllib.request.urlopen("https://restapi.amap.com/v3/geocode/geo?" + q, timeout=15, context=CTX) as resp:
            d = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print("请求失败", r[0], type(e).__name__)
        failed += 1
        time.sleep(0.4)
        continue
    time.sleep(0.3)
    if d.get("status") != "1" or not d.get("geocodes"):
        print("无结果", r[0], d.get("info"))
        failed += 1
        continue
    g = d["geocodes"][0]
    level = g.get("level", "")
    if level not in GOOD_LEVEL:
        print("精度不足，跳过", r[0], level)
        skipped += 1
        continue
    lng, lat = g["location"].split(",")
    r[i_lng], r[i_lat] = lng, lat
    note = "坐标为高德地理编码所得（%s，GCJ-02），未实地核验" % level
    r[i_rem] = (r[i_rem] + "；" + note) if r[i_rem].strip() else note
    filled += 1
    print("已补", r[0], r[1], lat, lng, level)

with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(head)
    w.writerows(data)

print("完成：补齐 %d 条，精度不足跳过 %d 条，失败 %d 条。" % (filled, skipped, failed))