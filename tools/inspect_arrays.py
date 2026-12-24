# -*- coding: utf-8 -*-
"""检查两个 root 的各分类槽位内容, 定位道具数量字段"""
import numpy as np
import mem_tool as m
from find_root import snapshot, View

g = m.GameMem()
v = View(snapshot(g))
ROOTS = (0x37D229E0, 0x40385F40)
CATS = (0x204, 0x258, 0x2AC, 0x300)

for root in ROOTS:
    print('\n############ root = 0x%X' % root)
    for cat in CATS:
        arr = v.u32(root + cat)
        if not arr:
            print(' +0x%03X 空' % cat)
            continue
        nz = []
        for i in range(130):
            sp = v.u32(arr + i * 0x24)
            if not sp:
                continue
            u = [v.u32(sp + j * 4) for j in range(9)]
            if any(x for x in u):
                nz.append((i, sp, u))
        print(' +0x%03X arr=0x%X 非零槽 %d 个' % (cat, arr, len(nz)))
        for i, sp, u in nz[:25]:
            print('   [%3d] k=0x%04X sp=0x%X u32=%s' % (i, i * 0x24, sp, u))

print('\n############ 已知道具 ID 出现位置')
for name, val in [('草鞋', 30094), ('寒江雪氅', 30098), ('短剑', 20001),
                  ('赤心丹?', 0), ('木牛流马', 30089)]:
    if val == 0:
        continue
    ps = v.where(val)
    print('%s(%d): %d 处 %s' % (name, val, len(ps), [hex(x) for x in ps[:12]]))
