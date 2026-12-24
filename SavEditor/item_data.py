# -*- coding: utf-8 -*-
"""扫描 WOLF 存档中的道具条目

存档内道具条目结构 (实测):
  [u32 道具ID][u32 标志 0/1][u32 持有数量][u32 ...][u32 ...][u32 ...][u32 0x0E160501]
  ... 中文名称 / 描述文本 ...
ID 10000~19999 为普通道具, 20000~30100 为武器/防具/饰品/书籍/坐骑。
数量字段位于 ID 偏移 +8。
"""
import re
from array import array

try:
    from game_data import (WEAPONS, SHIELDS, ARMORS, HELMETS,
                           ACCESSORIES, BOOKS, MOUNTS)
    NAMES = {}
    for d in (WEAPONS, SHIELDS, ARMORS, HELMETS, ACCESSORIES, BOOKS, MOUNTS):
        NAMES.update({int(k): v for k, v in d.items() if int(k) != 0xFFFFFFFF})
except ImportError:
    NAMES = {}

MAGIC = 0x0E160501
CN = re.compile(rb'(?:[\xe4-\xe9][\x80-\xbf]{2}){2,}')
NAME_CTRL = re.compile(rb'\x01\x05\x16[\x00-\x40]{0,4}?((?:[\xe4-\xe9][\x80-\xbf]{2}){2,10})')


def _name_near(payload, off):
    # 名称控制码位于数量字段之前 (描述文本在其后), 取窗口内最后一个
    w = payload[max(0, off - 260):off + 8]
    cands = [m.group(1).decode('utf-8', 'ignore') for m in NAME_CTRL.finditer(w)]
    if not cands:
        cands = [x.decode('utf-8', 'ignore') for x in CN.findall(w)]
    return cands[-1] if cands else ''


def scan_items(payload: bytes):
    """返回 [{off, id, flag, qty, name}]，off 为数量字段在 payload 中的字节偏移"""
    n = len(payload) // 4 * 4
    u = array('I')
    u.frombytes(payload[:n])
    out = []
    for i, magic in enumerate(u):
        if magic != MAGIC:
            continue
        a = i - 6                 # 道具 ID 的 u32 索引
        if a < 0 or a + 6 >= len(u):
            continue
        iid, flag, qty = int(u[a]), int(u[a + 1]), int(u[a + 2])
        if not (10000 <= iid <= 30100) or flag not in (0, 1) or qty > 99:
            continue
        off = a * 4 + 8
        name = NAMES.get(iid) or _name_near(payload, off)
        out.append({'off': off, 'id': iid, 'flag': flag, 'qty': qty,
                    'name': name or ('(ID %d)' % iid)})
    out.sort(key=lambda r: r['off'])
    return out
