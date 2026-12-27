# -*- coding: utf-8 -*-
"""
吞食天地2完全版 卫道篇 v2.65b —— 运行时内存读写工具
地址链来源: Weidao-V2.65b-20261226.CT (Cheat Engine 表, 与游戏版本一致)
条目数据: mem_data.py (由 gen_mem_data_v265.py 从 CT 表生成)

用法:
  python mem_tool.py probe                 # 校验指针链并 dump 各数组头部
  python mem_tool.py dump  [--cat 258]     # 导出槽位原始数据到 JSON
  python mem_tool.py items [--cat 258]     # 列出 CT 条目当前值(道具数量)
  python mem_tool.py fill  --value 30 [--cat 258,2AC,300] [--apply]
  python mem_tool.py set   --cat 258 --k 0 --value 30

CE 地址链: "WD265Base"+010F39D4, Offsets=[tail, k, cat]
  => [[[module+010F39D4]+cat]+k]+tail
注: V2.65b 的 cat=0x204 条目 k=0, tail=游戏数据偏移; cat=0x258/2AC/300 条目 k=槽位, tail=0。
"""
import argparse
import ctypes
import ctypes.wintypes as w
import html
import json
import os
import re
import struct
import sys

import numpy as np

CT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mem_data.py')
CACHE_PATH = os.path.join(os.environ.get('TEMP', os.getcwd()), 'tst2_mem_root.txt')
BASE_OFF = 0x010F39D4   # V2.65b 官方 CT 表根指针静态位置 ("WD265Base"+010F39D4)
STEP = 0x24
CATS = {'204': '游戏数据', '258': '普通/其他道具', '2AC': '武器防具饰品', '300': '防具书籍坐骑'}

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
ROOT_OVERRIDE = None
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD), ('th32ProcessID', w.DWORD),
                ('th32DefaultHeapID', ctypes.POINTER(ctypes.c_ulong)), ('th32ModuleID', w.DWORD),
                ('cntThreads', w.DWORD), ('th32ParentProcessID', w.DWORD), ('pcPriClassBase', w.LONG),
                ('dwFlags', w.DWORD), ('szExeFile', w.WCHAR * 260)]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', w.DWORD), ('th32ModuleID', w.DWORD), ('th32ProcessID', w.DWORD),
                ('GlblcntUsage', w.DWORD), ('ProccntUsage', w.DWORD),
                ('modBaseAddr', ctypes.POINTER(ctypes.c_byte)), ('modBaseSize', w.DWORD),
                ('hModule', w.HMODULE), ('szModule', w.WCHAR * 256), ('szExePath', w.WCHAR * 260)]


k32.CreateToolhelp32Snapshot.restype = w.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
k32.Process32FirstW.argtypes = [w.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Module32FirstW.argtypes = [w.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
k32.Module32NextW.argtypes = [w.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
k32.OpenProcess.restype = w.HANDLE
k32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
k32.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.POINTER(ctypes.c_size_t)]
k32.IsWow64Process.argtypes = [w.HANDLE, ctypes.POINTER(w.BOOL)]
k32.CloseHandle.argtypes = [w.HANDLE]


def find_process():
    names = ('卫道篇.exe', 'Gamepro.exe', 'Game.exe', 'game.exe')
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE:
        raise RuntimeError('CreateToolhelp32Snapshot 失败')
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    found = []
    try:
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile in names:
                found.append((e.th32ProcessID, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return found


def module_base(pid):
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap == INVALID_HANDLE_VALUE:
        return None
    m = MODULEENTRY32W()
    m.dwSize = ctypes.sizeof(m)
    try:
        if k32.Module32FirstW(snap, ctypes.byref(m)):
            return ctypes.cast(m.modBaseAddr, ctypes.c_void_p).value, m.szModule, m.modBaseSize
    finally:
        k32.CloseHandle(snap)
    return None


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', w.DWORD), ('RegionSize', ctypes.c_size_t),
                ('State', w.DWORD), ('Protect', w.DWORD), ('Type', w.DWORD)]


k32.VirtualQueryEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
READABLE = (0x02, 0x04, 0x20, 0x40)


def snapshot(g, lo=0x10000, hi=0x7FFF0000):
    """把进程可读的已提交内存整块读回, 返回 [(base, np.uint32 array), ...]"""
    blocks = []
    addr = lo
    mb = MBI()
    while addr < hi:
        if not k32.VirtualQueryEx(g.h, ctypes.c_void_p(addr), ctypes.byref(mb), ctypes.sizeof(mb)):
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

    def u32(self, a):
        if a is None or a < 0:
            return None
        i = np.searchsorted(self.starts, a, side='right') - 1
        if i < 0:
            return None
        st, arr = self.blocks[i]
        off = a - st
        if off < 0 or off + 4 > len(arr) * 4:
            return None
        return int(arr[off // 4])

    def where(self, value):
        out = []
        for st, arr in self.blocks:
            idx = np.nonzero(arr == np.uint32(value))[0]
            out.extend((st + int(i) * 4) for i in idx)
        return out


def auto_root(g):
    """V2.41a 静态基址与 V2.35.CT 不同: 用游戏数据结构特征反推根指针"""
    v = View(snapshot(g))
    cands = []
    for st, arr in v.blocks:
        # 金币结构: [金币, 0, 等级(1..99), 2, -1, -1, -1, -1, 1]
        ok = ((arr[:-8] < 10000000) & (np.roll(arr, -1)[:-8] == 0) &
              (np.roll(arr, -2)[:-8] >= 1) & (np.roll(arr, -2)[:-8] <= 99) &
              (np.roll(arr, -3)[:-8] == 2) & (np.roll(arr, -4)[:-8] == 0xFFFFFFFF) &
              (np.roll(arr, -5)[:-8] == 0xFFFFFFFF) & (np.roll(arr, -6)[:-8] == 0xFFFFFFFF) &
              (np.roll(arr, -7)[:-8] == 0xFFFFFFFF))
        for i in np.nonzero(ok)[0]:
            cands.append(st + int(i) * 4)
    roots = set()
    for p in cands:
        for a in v.where(p):
            for y in v.where(a):
                r = y - 0x204
                arr = v.u32(r + 0x2AC)
                if arr and v.u32(arr) and v.u32(arr + 0x24):
                    roots.add(r)
    if not roots:
        return None, None
    # 真正的根指针存放在主模块 .data 段; 堆上的同构结构是镜像/缓存
    scored = []
    for r in roots:
        hs = v.where(r)
        static = [h for h in hs if 0x400000 <= h < 0x400000 + g.mod_size]
        scored.append((0 if static else 1, r, static[0] if static else (hs[0] if hs else None)))
    scored.sort()
    return scored[0][1], scored[0][2]


class GameMem:
    def __init__(self):
        plist = find_process()
        if not plist:
            raise RuntimeError('未找到游戏进程 (卫道篇.exe / Gamepro.exe)，请先启动游戏并进入存档')
        self.pid, self.pname = plist[0]
        self.h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ |
                                 PROCESS_VM_WRITE | PROCESS_VM_OPERATION, False, self.pid)
        if not self.h:
            raise RuntimeError('OpenProcess 失败, err=%d' % ctypes.get_last_error())
        wow = w.BOOL()
        k32.IsWow64Process(self.h, ctypes.byref(wow))
        self.ptr_size = 4 if wow.value else 8
        mb = module_base(self.pid)
        if not mb:
            raise RuntimeError('无法枚举主模块')
        self.mod_base, self.mod_name, self.mod_size = mb
        self.base_addr = self.mod_base + BASE_OFF
        self.root, self.root_holder = self._find_root(ROOT_OVERRIDE)

    def _root_ok(self, r):
        if not r or r < 0x10000:
            return False
        a = self.read_ptr(r + 0x204)
        if not a:
            return False
        s = self.read_ptr(a)
        return bool(s) and self.read_u32(s) is not None

    def _find_root(self, override=None):
        if override:
            return override, None
        # V2.41a 官方 CT 表给出静态位置, 优先直接使用 (root 会随存档载入变化)
        r = self.read_ptr(self.base_addr)
        if self._root_ok(r):
            with open(CACHE_PATH, 'w', encoding='utf-8') as f:
                f.write('%d %X' % (self.pid, r))
            return r, self.base_addr
        try:
            txt = open(CACHE_PATH, encoding='utf-8').read().split()
            if int(txt[0]) == self.pid and self._root_ok(int(txt[1], 16)):
                return int(txt[1], 16), 'cache'
        except Exception:
            pass
        # 静态位置失效时走内存扫描定位根指针 (GUI 中由状态栏提示)
        r, holder = auto_root(self)
        if r:
            with open(CACHE_PATH, 'w', encoding='utf-8') as f:
                f.write('%d %X' % (self.pid, r))
            return r, holder
        return None, None

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        ok = k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
        if not ok or got.value != size:
            return None
        return buf.raw

    def read_ptr(self, addr):
        b = self.read(addr, self.ptr_size)
        if b is None:
            return None
        return int.from_bytes(b, 'little')

    def read_u32(self, addr):
        b = self.read(addr, 4)
        return None if b is None else struct.unpack('<I', b)[0]

    def write_u32(self, addr, val):
        b = struct.pack('<I', val & 0xffffffff)
        wrote = ctypes.c_size_t()
        ok = k32.WriteProcessMemory(self.h, ctypes.c_void_p(addr), b, 4, ctypes.byref(wrote))
        return bool(ok) and wrote.value == 4

    def cat_ptr(self, cat):
        """[root+cat] -> 数组基址指针"""
        return self.root, (self.read_ptr(self.root + cat) if self.root else None)

    def resolve(self, cat, k, tail=0):
        """CE 链 [[root+cat]+k]+tail"""
        if not self.root:
            return None
        arr = self.read_ptr(self.root + cat)
        if not arr:
            return None
        slot = self.read_ptr(arr + k)
        if not slot:
            return None
        return slot + tail


def parse_ct():
    """条目来自打包在 exe 内的 mem_data.py（由 Weidao-V2.41a-20260912.CT 提取）"""
    from mem_data import ENTRIES
    return [dict(e) for e in ENTRIES]


def cat_label(cat):
    return CATS.get('%03X' % cat, hex(cat))


def cmd_probe(g, args):
    print('进程: %s (pid=%d)  模块: %s base=0x%X size=0x%X  指针宽=%d' %
          (g.pname, g.pid, g.mod_name, g.mod_base, g.mod_size, g.ptr_size))
    print('根指针 root = 0x%X  (来源: %s)' % (g.root or 0, hex(g.root_holder) if isinstance(g.root_holder, int) else g.root_holder))
    print('[0x%X] CT静态位置 = 0x%X' % (g.base_addr, g.read_ptr(g.base_addr) or 0))
    root = g.root
    for cat in (0x204, 0x258, 0x2AC, 0x300):
        arr = g.read_ptr(root + cat) if root else None
        print('  +0x%03X %-16s -> 0x%X' % (cat, cat_label(cat), arr or 0))
        if not arr:
            continue
        # 前 4 个槽: 36 字节结构 + 指向的结构前 64 字节
        for i in range(4):
            slot = g.read_ptr(arr + i * STEP)
            raw = g.read(arr + i * STEP, STEP)
            hd = raw.hex(' ') if raw else '-'
            p = g.read(slot, 64) if slot else None
            vals = struct.unpack('<16I', p) if p and len(p) >= 64 else ()
            print('    [%2d] k=0x%04X slotPtr=0x%-10X raw=%s' % (i, i * STEP, slot or 0, hd))
            print('         -> u32: %s' % ' '.join('%d' % v for v in vals[:12]))
    ents = parse_ct()
    print('\nCT 条目抽样 (当前 4 字节值):')
    for e in ents[:6] + ents[100:106]:
        a = g.resolve(e['cat'], e['k'], e['tail'])
        v = g.read_u32(a) if a else None
        print('  +0x%03X k=0x%04X %-28s addr=%s val=%s' %
              (e['cat'], e['k'], e['name'][:28], hex(a) if a else 'None', v))


def cmd_items(g, args):
    ents = [e for e in parse_ct() if e['cat'] in args.cats]
    print('%-5s %-7s %-34s %-12s %s' % ('cat', 'k', 'name', 'addr', 'value'))
    n_ok = 0
    for e in ents:
        a = g.resolve(e['cat'], e['k'], e['tail'])
        v = g.read_u32(a) if a else None
        if v is not None:
            n_ok += 1
        print('0x%03X 0x%04X %-34s %-12s %s' %
              (e['cat'], e['k'], e['name'][:34], hex(a) if a else '-', v))
    print('共 %d 条, 可读 %d 条' % (len(ents), n_ok))


def cmd_dump(g, args):
    root = g.root
    out = {}
    for cat in args.cats:
        arr = g.read_ptr(root + cat) if root else None
        if not arr:
            print('分类 0x%03X 无数组' % cat)
            continue
        n = args.count or 130
        slots = []
        for i in range(n):
            k = i * STEP
            sp = g.read_ptr(arr + k)
            raw = g.read(arr + k, STEP)
            body = g.read(sp, 64) if sp else None
            slots.append({'i': i, 'k': k, 'slotPtr': sp,
                          'raw': raw.hex() if raw else None,
                          'body': body.hex() if body else None,
                          'u32': list(struct.unpack('<16I', body)) if body and len(body) >= 64 else []})
        out['%03X' % cat] = {'arr': arr, 'slots': slots}
        print('0x%03X %s arr=0x%X %d 槽' % (cat, cat_label(cat), arr, n))
    p = os.path.join(os.path.dirname(CT_PATH), 'mem_dump.json')
    json.dump(out, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('已导出', p)


def cmd_fill(g, args):
    ents = [e for e in parse_ct() if e['cat'] in args.cats]
    seen = set()
    todo = []
    for e in ents:
        if e['k'] % STEP:      # CT 中极少数非 0x24 对齐的条目, 链无效, 跳过
            continue
        key = (e['cat'], e['k'], e['tail'])
        if key in seen:
            continue
        seen.add(key)
        todo.append(e)
    print('目标条目 %d 个, 写入值 %d, 模式=%s' % (len(todo), args.value, 'APPLY' if args.apply else 'DRY-RUN'))
    ok = fail = 0
    for e in todo:
        a = g.resolve(e['cat'], e['k'], e['tail'])
        if a is None:
            print('  [跳过] 0x%03X k=0x%04X %s (链无效)' % (e['cat'], e['k'], e['name']))
            fail += 1
            continue
        old = g.read_u32(a)
        if args.apply:
            if g.write_u32(a, args.value):
                new = g.read_u32(a)
                ok += 1
                print('  [写入] 0x%03X k=0x%04X %-30s %s -> %s' %
                      (e['cat'], e['k'], e['name'][:30], old, new))
            else:
                fail += 1
                print('  [失败] %s' % e['name'])
        else:
            ok += 1
            print('  [预览] 0x%03X k=0x%04X %-30s %s -> %d' %
                  (e['cat'], e['k'], e['name'][:30], old, args.value))
    print('完成: 成功 %d, 失败/跳过 %d' % (ok, fail))


def cmd_set(g, args):
    a = g.resolve(args.cat_i, args.k, 0)
    if a is None:
        print('地址链无效')
        return
    old = g.read_u32(a)
    print('addr=%s old=%s new=%s' % (hex(a), old, args.value))
    if args.apply:
        print('写入结果:', g.write_u32(a, args.value), '回读:', g.read_u32(a))
    else:
        print('(DRY-RUN, 加 --apply 才真正写)')


def main():
    ap = argparse.ArgumentParser(description='卫道篇运行时内存修改工具')
    ap.add_argument('cmd', choices=['probe', 'dump', 'items', 'fill', 'set'])
    ap.add_argument('--cat', default='')
    ap.add_argument('--cats', default='')
    ap.add_argument('--count', type=int, default=0)
    ap.add_argument('--value', type=int, default=30)
    ap.add_argument('--k', type=lambda x: int(x, 0), default=0)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--root', default='')
    args = ap.parse_args()
    global ROOT_OVERRIDE
    ROOT_OVERRIDE = int(args.root, 16) if args.root else None
    if args.cat:
        args.cats = [int(x, 16) for x in args.cat.split(',')]
    elif args.cats:
        args.cats = [int(x, 16) for x in args.cats.split(',')]
    else:
        args.cats = [0x258, 0x2AC, 0x300]
    if args.cmd == 'set':
        args.cat_i = args.cats[0]
        args.cats = []
    g = GameMem()
    {'probe': cmd_probe, 'dump': cmd_dump, 'items': cmd_items,
     'fill': cmd_fill, 'set': cmd_set}[args.cmd](g, args)


if __name__ == '__main__':
    try:
        main()
    except Exception as ex:
        print('错误:', ex)
        sys.exit(1)
