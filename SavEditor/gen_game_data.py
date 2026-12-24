# -*- coding: utf-8 -*-
"""从 GitHub CT 表 V2.35.CT 提取武将/技能/装备/道具字典，生成 game_data.py"""
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "V2.35.CT")
DST = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "game_data.py")

r = ET.parse(SRC).getroot()
scripts = [e.findtext("AssemblerScript") or "" for e in r.findall(".//CheatEntry")]
script = max(scripts, key=lambda s: sum(1 for k in ("heroList", "weaponList", "shieldList", "armorList", "helmetList", "skillList") if "local " + k in s))


def extract_list(name):
    m = re.search(r"local\s+" + name + r"\s*=\s*\[\[(.*?)\]\]", script, re.S)
    if not m:
        m = re.search(r"local\s+" + name + r"\s*=\s*\"(.*?)\"\s*\n", script, re.S)
    if not m:
        raise RuntimeError("missing " + name)
    return m.group(1)


def parse_pairs(text):
    out = {}
    for line in text.replace("\\n", "\n").splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        if k.lstrip("-").isdigit():
            out[int(k)] = v.strip()
    return out


DATA = {
    "HEROES_BY_ID": parse_pairs(extract_list("heroList")),
    "SKILLS": parse_pairs(extract_list("skillList")),
    "WEAPONS": parse_pairs(extract_list("weaponList")),
    "SHIELDS": parse_pairs(extract_list("shieldList")),
    "ARMORS": parse_pairs(extract_list("armorList")),
    "HELMETS": parse_pairs(extract_list("helmetList")),
    "ACCESSORIES": parse_pairs(extract_list("accessoryList")),
    "BOOKS": parse_pairs(extract_list("bookList")),
    "MOUNTS": parse_pairs(extract_list("mountList")),
    "WEAPON_TYPES": {0: "剑", 1: "长刀", 2: "长枪", 3: "斧头", 4: "弓箭"},
    "JOIN_STATUS": {-1: "未加入", 1: "已加入"},
}

# 道具持有数量列表（来自 CT 表条目：描述 + 内存槽位偏移）
CATS = ("普通道具", "其他道具", "学习道具", "任务道具-盡量不要改")
items = []
cur = None
for e in r.findall(".//CheatEntry"):
    d = (e.findtext("Description") or "").strip('"')
    if d in CATS:
        cur = d
        continue
    if cur and (e.findtext("VariableType") or "").strip() == "4 Bytes":
        offs = [o.text for o in e.findall("./Offsets/Offset")]
        if len(offs) >= 2 and offs[-1] in ("258", "2AC", "300"):
            items.append((cur, d, int(offs[-2], 16), offs[-1]))
DATA["ITEM_SLOTS"] = items

with open(DST, "w", encoding="utf-8") as f:
    f.write("# -*- coding: utf-8 -*-\n")
    f.write('"""武将/技能/装备/道具字典，自动提取自 GitHub CT 表 V2.35.CT"""\n\n')
    for k, v in DATA.items():
        f.write(f"{k} = ")
        f.write(repr(v))
        f.write("\n\n")
for k, v in DATA.items():
    print(k, len(v))
