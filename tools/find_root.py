# -*- coding: utf-8 -*-
"""通过已知游戏数值(金币/等级/经验)反推 V2.41a 的 CT 指针根, 并验证道具数组链"""
import ctypes
import ctypes.wintypes as w
import numpy as np
import mem_tool as m

MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
READABLE = (0x02, 0x04, 0x20, 0x40)


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', w.DWORD), ('RegionSize', ctypes.c_size_t),
                ('State', w.DWORD), ('Protect', w.DWORD), ('Type', w.DWORD)]


m.k32.VirtualQueryEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]


def snapshot(g, lo=0x10000, hi=0x7FFF0000):
    blocks = []
    addr = lo
    mb = MBI()
    while addr < hi:
        if not m.k32.VirtualQueryEx(g.h, ctypes.c_void_p(addr), ctypes.byref(mb), ctypes.sizeof(mb)):
            break
        base = ctypes.cast(mb.BaseAddress, ctypes.c_void_p).value or addr
        size = mb.RegionSize
        nxt = base + size
        if mb.State == MEM_COMMIT and not (mb.Protect & PAGE_GUARD) and (mb.Protect & 0xFF) in READABLE:
            data = g.read(base, size)
            if data is not None and len(data) >= 4:
                n = len(data) // 4 * 4
                blocks.append((base, np.frombuffer(data[:n], dtype=np.uint32)))
        addr = nxt if nxt > addr else addr + 0x1000
    blocks.sort()
    return blocks


class View:
    def __init__(self, blocks):
        self.blocks = blocks
        self.starts = np.array([b[0] for b in blocks], dtype=np.uint64)
        self.total = sum(len(b[1]) * 4 for b in blocks)

    def u32(self, a):
        if a is None or a < 0:
            return None
        i = np.searchsorted(self.starts, a, side='right') - 1
        if i < 0:
            return None
        st, arr = self.blocks[i]
        off = a - st
        if off + 4 > len(arr) * 4:
            return None
        return int(arr[off // 4])

    def where(self, value):
        out = []
        for st, arr in self.blocks:
            idx = np.nonzero(arr == np.uint32(value))[0]
            out.extend((st + int(i) * 4) for i in idx)
        return out


def main():
    g = m.GameMem()
    v = View(snapshot(g))
    print('快照 %d 块, %.1f MB' % (len(v.blocks), v.total / 1048576))
    # 已知: 金币 104, 等级 1 (偏移 +0x20), 经验 16 (+0x24)
    gold, lv, exp = 104, 1, 16
    cands = [p for p in v.where(gold) if v.u32(p + 0x20) == lv and v.u32(p + 0x24) == exp]
    print('金币结构候选:', [hex(x) for x in cands])
    roots = set()
    for p in cands:
        for a in v.where(p):          # [a+0] = p  => a = [root+204]
            for y in v.where(a):      # [y] = a   => y = root+204
                roots.add(y - 0x204)
    print('根候选:', [hex(x) for x in sorted(roots)])
    for root in sorted(roots):
        print('\n== root=0x%X (若为CT指针值, 其存放地址应接近 0x1107703C/0x147703C)' % root)
        holders = v.where(root)
        print('  存放该值的位置:', [hex(x) for x in holders[:20]])
        for cat in (0x204, 0x258, 0x2AC, 0x300):
            a = v.u32(root + cat)
            s0 = v.u32(a) if a else None
            s1 = v.u32(a + 0x24) if a else None
            s2 = v.u32(a + 0x48) if a else None
            b0 = v.u32(s0) if s0 else None
            print('  +0x%03X -> 0x%-10X slots: 0x%X,0x%X,0x%X  首槽u32[0..4]=%s' %
                  (cat, a or 0, s0 or 0, s1 or 0, s2 or 0,
                   [v.u32(s0 + i * 4) for i in range(5)] if s0 else []))


if __name__ == '__main__':
    main()
