# -*- coding: utf-8 -*-
"""从运行中的 V2.41a 游戏进程导出道具名称表 (0x18 步长 std::string 数组)。

数组基址通过已知名称锚点自动定位: 在可读内存页中搜索 '草鞋' 的 UTF-8,
再向前找到 24 字节对齐的连续 std::string 数组起点。
输出: game_item_names.json  {gid: name}
"""
import ctypes
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mem_tool as M

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'game_item_names.json')
ANCHORS = ('草鞋', '寒江雪氅', '赤心丹', '短剑', '传国玉玺')


def parse_array(g, start, size):
    """从 0x18 对齐的 start 读取 std::string 数组, 返回 {index: name}"""
    data = g.read(start, size)
    out = {}
    for p in range(0, len(data) - 24, 0x18):
        idx = p // 0x18
        sz, cap = struct.unpack_from('<II', data, p + 16)
        raw = data[p:p + 16]
        if cap == 0x0f and sz <= 15:
            s = raw[:sz].decode('utf-8', 'ignore')
        elif cap == 0x1f and sz <= 0x40:
            ptr = struct.unpack_from('<I', data, p)[0]
            b = g.read(ptr, sz) if ptr > 0x10000 else b''
            s = b.decode('utf-8', 'ignore') if b else ''
        else:
            s = ''
        if s:
            out[idx] = s
    return out


# 已验证的锚点: gid -> 游戏内简体名 (来自 V2.41a 道具名称表)
CHECK = {196: '赤心丹', 242: '老树枝', 296: '短剑', 297: '短剑',
         396: '木盾', 487: '传国玉玺', 490: '草鞋', 494: '寒江雪氅',
         496: '▼道具301-999', 497: '八卦阵图', 517: '马具'}


def find_name_array(g):
    """优先用已验证起点直接解析; 失败再搜索 '草鞋' 反推起点并用锚点打分"""
    fixed = 0x37E5E000
    names = parse_array(g, fixed, 0x18 * 600)
    score = sum(1 for gid, s in CHECK.items() if names.get(gid) == s)
    if score >= 6:
        print('名称数组起点 0x%X (固定), 锚点校验 %d/%d, 有效名称 %d' %
              (fixed, score, len(CHECK), len(names)))
        return fixed, names
    key = '草鞋'.encode('utf-8')
    pts = []
    addr = 0x10000
    mb = M.MBI()
    while addr < 0x7FFF0000:
        if not M.k32.VirtualQueryEx(g.h, ctypes.c_void_p(addr), ctypes.byref(mb), ctypes.sizeof(mb)):
            break
        base = ctypes.cast(mb.BaseAddress, ctypes.c_void_p).value or addr
        size = mb.RegionSize
        addr = base + size
        if mb.State != M.MEM_COMMIT or (mb.Protect & M.PAGE_GUARD) or (mb.Protect & 0xFF) not in M.READABLE:
            continue
        if size > 64 * 1024 * 1024:
            continue
        data = g.read(base, size)
        if not data:
            continue
        st = 0
        while True:
            i = data.find(key, st)
            if i < 0:
                break
            pts.append(base + i)
            st = i + 1
    best = None
    for p in pts:
        # 草鞋位于 gid 490, 数组步长 0x18
        start = p - 490 * 0x18
        if start < 0x10000 or start % 0x18:
            continue
        names = parse_array(g, start, 0x18 * 600)
        score = sum(1 for gid, s in CHECK.items() if names.get(gid) == s)
        if best is None or score > best[0]:
            best = (score, start, names)
        if score >= len(CHECK) - 1:
            break
    if not best or best[0] < 6:
        raise RuntimeError('未找到道具名称数组 (最佳得分 %s)' % (best[0] if best else None))
    score, start, names = best
    print('名称数组起点 0x%X, 锚点校验 %d/%d, 有效名称 %d' %
          (start, score, len(CHECK), len(names)))
    return start, names


def main():
    g = M.GameMem()
    start, names = find_name_array(g)
    json.dump({'base': start, 'names': names}, open(OUT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('导出 %d 个名称 -> %s' % (len(names), OUT))
    for i in (196, 242, 296, 297, 396, 490, 494, 496, 497, 517):
        print('  gid %3d = %s' % (i, names.get(i, '<空>')))


if __name__ == '__main__':
    main()
