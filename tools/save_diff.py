# -*- coding: utf-8 -*-
"""游戏保存后对比存档, 定位道具数量数组 (配合 mem_tool.py 使用)

用法: python save_diff.py <保存前.sav> <保存后.sav>
输出: 差异区段 + 值为 30 的 u8/u32 聚集位置
"""
import sys
import numpy as np
from wolf_save_codec import decrypt


def load(p):
    hdr, payload = decrypt(open(p, 'rb').read(), verbose=False)
    print('%s: payload %d bytes' % (p, len(payload)))
    return payload


def runs(mask, minlen=1):
    idx = np.nonzero(mask)[0]
    if not len(idx):
        return []
    cuts = np.nonzero(np.diff(idx) > 1)[0]
    return [(int(s), int(e)) for s, e in
            zip(np.r_[idx[0], idx[cuts + 1]], np.r_[idx[cuts], idx[-1]]) if e - s + 1 >= minlen]


def main(a, b):
    x, y = np.frombuffer(load(a), dtype=np.uint8), np.frombuffer(load(b), dtype=np.uint8)
    n = min(len(x), len(y))
    diff = x[:n] != y[:n]
    print('共同长度 %d, 差异字节 %d, 区段 %d' % (n, int(diff.sum()), len(runs(diff))))
    for s, e in runs(diff)[:80]:
        print('  0x%06X..0x%06X  %d B   old=%s new=%s' %
              (s, e, e - s + 1, x[s:min(e + 1, s + 16)].tobytes().hex(' '),
               y[s:min(e + 1, s + 16)].tobytes().hex(' ')))
    # 值 30 的字节 / u32
    print('\n新档中值为 30 的字节: %d, 连续段:' % int((y == 30).sum()))
    for s, e in runs(y == 30, 2)[:40]:
        print('  0x%06X..0x%06X (%d)' % (s, e, e - s + 1))
    m = len(y) // 4 * 4
    u = np.frombuffer(y[:m].tobytes(), dtype=np.uint32)
    print('\n新档中值为 30 的 u32: %d' % int((u == 30).sum()))
    for s, e in runs(u == 30, 2)[:40]:
        print('  off 0x%06X..0x%06X (%d 个)' % (s * 4, e * 4, e - s + 1))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
