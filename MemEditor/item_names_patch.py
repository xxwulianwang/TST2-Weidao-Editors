# -*- coding: utf-8 -*-
"""V2.65b 道具名称补丁：把 CT 表里有描述名、但游戏名称表为空的 ID
补进运行中的游戏数据库（内存里的 std::string 名称数组），让背包显示名字。

说明：
- 游戏道具名称表是 0x18 步长的 32 位 std::string 数组；空槽为 size=0, cap=0x0F。
- 游戏存档只保存「持有数量」，不保存名称，因此本补丁不能靠游戏内「记录」固化；
  每次重新启动游戏后需再次注入（内存编辑器可设为连接时自动补全）。
- 实测局限：名称表补名**不会**让未收录的 ID 出现在游戏道具列表里。
  游戏的道具列表文本是打开菜单时生成的 WOLF 绘制脚本缓存，不实时读名称表；
  重新打开菜单后缓存里带名字的项全部显示，空白「: 30」是旧菜单文本重影。
  要真正新增道具需改加密 DB 文件。
- 磁盘上的 Data/BasicData/<sha256> 为 WOLF Pro V3.5 加密数据（AES-128-CTR +
  SHA-512 派生密钥 + xorshift32 混淆），直接改文件需要完整复现加解密并重建文件哈希，
  风险高，故采用运行时注入这一等价且可逆的方式。
"""
import ctypes
import struct

import mem_tool as M

# 已用锚点验证过的 gid -> 游戏内简体名（用于自动定位名称数组）
CHECK = {196: '赤心丹', 242: '老树枝', 296: '短剑', 297: '短剑',
         396: '木盾', 487: '传国玉玺', 490: '草鞋', 494: '寒江雪氅',
         496: '▼道具301-999', 497: '八卦阵图', 517: '马具'}

# 21 个空名槽：gid -> 补入的简体名（均 <= 15 字节，可用 std::string SSO）
PATCH = {
    335: '昂龙颚闪',
    361: '青龙刀',
    362: '虎头枪',
    363: '麒麟弓',
    364: '钩镰刀',
    366: '丈八蛇矛',
    368: '秀霸剑',
    369: '青龙偃月刀',
    370: '虎龙湛金枪',
    371: '八宝麒麟弓',
    372: '黄龙钩镰刀',
    374: '破邪蛇矛',
    376: '真龙双牙剑',
    377: '雌雄双股剑',
    378: '冷艳锯',
    379: '点钢蛇矛',
    381: '方天铁戟',
    382: '方天画戟',
    383: '绿沉枪',
    384: '天变绿沉枪',
    388: '龙舌弓',
}

# 两个已知版本的名称表首址与「CT gid -> 名称槽」偏移
# 旧版 (卫道篇.exe / V2.65b)：槽号 = gid
# 新版 (Gamepro.exe)：槽号 = gid + 196
FIXED_BASES = ((0x37E5E000, 0), (0x2B75E3E0, 196))
FIXED_BASE = FIXED_BASES[0][0]
STRIDE = 0x18
COUNT = 800
MIN_SCORE = 6
_LOC_CACHE = {}


def parse_array(g, start, count=COUNT, offset=0):
    """读取名称数组，返回 {CT gid: name}（仅含非空名称）"""
    data = g.read(start, STRIDE * count)
    if not data:
        return {}
    out = {}
    for p in range(0, len(data) - 24, STRIDE):
        gid = p // STRIDE - offset
        if gid < 0:
            continue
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
            out[gid] = s
    return out


def _score(names):
    return sum(1 for gid, s in CHECK.items() if names.get(gid) == s)


def _locate_full(g):
    """返回 (base, offset, {CT gid: name})；固定地址优先，失败则扫描 '草鞋' 反推"""
    cached = _LOC_CACHE.get(g.pid)
    if cached:
        base, offset = cached
        names = parse_array(g, base, offset=offset)
        if _score(names) >= MIN_SCORE:
            return base, offset, names
        _LOC_CACHE.pop(g.pid, None)

    best = None
    for base, offset in FIXED_BASES:
        names = parse_array(g, base, offset=offset)
        sc = _score(names)
        if best is None or sc > best[0]:
            best = (sc, base, offset, names)
        if sc >= len(CHECK) - 2:
            _LOC_CACHE[g.pid] = (base, offset)
            return base, offset, names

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
    for p in pts:
        for anchor in (490, 490 + 196):
            start = p - anchor * STRIDE
            if start < 0x10000 or start % STRIDE:
                continue
            offset = anchor - 490
            names = parse_array(g, start, offset=offset)
            sc = _score(names)
            if best is None or sc > best[0]:
                best = (sc, start, offset, names)
            if sc >= len(CHECK) - 2:
                _LOC_CACHE[g.pid] = (start, offset)
                return start, offset, names
    if not best or best[0] < MIN_SCORE:
        raise RuntimeError('未找到道具名称数组')
    _LOC_CACHE[g.pid] = (best[1], best[2])
    return best[1], best[2], best[3]


def locate(g):
    """返回 (base, {CT gid: name})；固定地址优先，失败则扫描 '草鞋' 反推"""
    base, _offset, names = _locate_full(g)
    return base, names


def _write_slot(g, base, slot, name):
    b = name.encode('utf-8')
    if len(b) > 15:
        raise ValueError('名称超过 15 字节，需改用堆式 std::string: %s' % name)
    payload = b + b'\x00' * (16 - len(b)) + struct.pack('<II', len(b), 0x0F)
    n = ctypes.c_size_t()
    ok = M.k32.WriteProcessMemory(g.h, ctypes.c_void_p(base + slot * STRIDE),
                                  payload, 24, ctypes.byref(n))
    return bool(ok) and n.value == 24


def inject(g, patch=None, overwrite=False):
    """向空名称槽写入名称。返回 dict(base, ok, skip, fail, names)"""
    patch = patch or PATCH
    base, offset, names = _locate_full(g)
    ok = skip = fail = 0
    for gid, name in sorted(patch.items()):
        if names.get(gid) and not overwrite:
            skip += 1
            continue
        if _write_slot(g, base, gid + offset, name):
            names[gid] = name
            ok += 1
        else:
            fail += 1
    return {'base': base, 'ok': ok, 'skip': skip, 'fail': fail, 'names': names}


def clear(g, patch=None):
    """把补入的名称清空，恢复原状（可逆）"""
    patch = patch or PATCH
    base, offset, names = _locate_full(g)
    ok = fail = 0
    for gid in patch:
        if not names.get(gid):
            continue
        if _write_slot(g, base, gid + offset, ''):
            names.pop(gid, None)
            ok += 1
        else:
            fail += 1
    return {'base': base, 'ok': ok, 'fail': fail, 'names': names}


if __name__ == '__main__':
    g = M.GameMem()
    base, names = locate(g)
    print('名称数组 0x%X, 现有名称 %d, 空名槽 %d' %
          (base, len(names), sum(1 for gid in PATCH if not names.get(gid))))
    r = inject(g)
    print('注入: 成功 %d, 已有 %d, 失败 %d' % (r['ok'], r['skip'], r['fail']))
    for gid in sorted(PATCH):
        print('  gid %3d = %s' % (gid, r['names'].get(gid, '<空>')))
