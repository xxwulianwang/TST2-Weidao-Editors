# -*- coding: utf-8 -*-
"""由 Weidao-V2.41a-20260912.CT + game_item_names.json 生成 mem_data.py。

用法: python gen_mem_data_v241.py [CT路径]
"""
import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
CT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'Weidao-V2.41a-20260912.CT')
NAMES = json.load(open(os.path.join(HERE, 'game_item_names.json'), encoding='utf-8'))['names']
GID_BASE = {0x258: 196, 0x2AC: 296, 0x300: 396}
BASE_OFF = 0x010F39D4

root = ET.parse(CT).getroot()
entries = []
for e in root.findall('.//CheatEntry'):
    if e.findtext('VariableType') != '4 Bytes':
        continue
    o = [x.text for x in e.findall('./Offsets/Offset')]
    addr = e.findtext('Address') or ''
    if len(o) < 3 or '010F39D4' not in addr.upper():
        continue
    try:
        tail = int(o[-3], 16)
        k = int(o[-2], 16)
        cat = int(o[-1], 16)
    except ValueError:
        continue
    if cat not in (0x204, 0x258, 0x2AC, 0x300):
        continue
    # 道具数量链固定为 [[root+cat]+k]+0；非 0x24 对齐或 tail!=0 的条目链无效
    if cat != 0x204 and (tail != 0 or k % 0x24):
        continue
    name = (e.findtext('Description') or '').strip('"')
    d = {'cat': cat, 'k': k, 'tail': tail, 'name': name}
    if cat in GID_BASE:
        gid = GID_BASE[cat] + k // 0x24
        d['gid'] = gid
        d['gname'] = NAMES.get(str(gid), '')
    entries.append(d)

entries.sort(key=lambda d: (d['cat'], d['k'], d['tail']))
# 去重
seen = set()
uniq = []
for d in entries:
    key = (d['cat'], d['k'], d['tail'])
    if key in seen:
        continue
    seen.add(key)
    uniq.append(d)

items = [d for d in uniq if d['cat'] in GID_BASE]
named = [d for d in items if d.get('gname')]
print('CT: %s' % CT)
print('条目 %d (游戏数据 %d / 道具 %d), 游戏内有名称 %d, 空名 %d' %
      (len(uniq), len(uniq) - len(items), len(items), len(named), len(items) - len(named)))

out = ['# -*- coding: utf-8 -*-',
       '"""Weidao-V2.41a-20260912.CT 提取的地址链条目 (共 %d 条)' % len(uniq),
       '游戏内简体名称来自 V2.41a 进程内存道具名称表 (gid -> name)。',
       'gid = GID_BASE[cat] + k // STEP；gname 为空表示游戏内该道具不显示名字。',
       '"""', '',
       "CATS = {'204': '游戏数据', '258': '普通/其他道具', '2AC': '武器防具饰品', '300': '防具书籍坐骑'}",
       'STEP = 0x24',
       'BASE_OFF = 0x%08X   # "Game.exe"+010F39D4, V2.41a 根指针静态位置' % BASE_OFF,
       'GID_BASE = %r' % GID_BASE,
       '', 'ENTRIES = [']
for d in uniq:
    if 'gid' in d:
        out.append("    {'cat':0x%03X,'k':0x%X,'tail':0x%X,'gid':%d,'name':%r,'gname':%r}," %
                   (d['cat'], d['k'], d['tail'], d['gid'], d['name'], d['gname']))
    else:
        out.append("    {'cat':0x%03X,'k':0x%X,'tail':0x%X,'name':%r}," %
                   (d['cat'], d['k'], d['tail'], d['name']))
out += [']', '']
p = os.path.join(HERE, 'mem_data.py')
open(p, 'w', encoding='utf-8').write('\n'.join(out))
print('已写入', p)
