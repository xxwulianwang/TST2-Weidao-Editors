"""WOLF RPG Editor v3.3x/3.5 Mode 3 存档编解码器

支持《吞食天地2完全版 卫道篇正式版 v2.41》存档（savedata01.sav 等）：
  - 外层：20 字节明文头 + 块交换 + MT19937 128 字节密钥流 XOR (从 0x14 起)
  - 内层：标准 LZ4 block 压缩 + Wolf 16 位校验
  - 可完整还原、修改后重新打包为游戏可读取的 .sav（字节级往返一致）

用法:
  python wolf_save_codec.py <input.sav> [output_payload.bin]
  from wolf_save_codec import decrypt, pack_save
"""
import sys
import struct
from collections import Counter

HEADER_SIZE = 28
CRYPT_START = 20


def gen_mt_seed(seeds):
    x = (seeds[0] << 16) | (seeds[1] << 8) | seeds[2]
    y = ((x << 13) ^ x) & 0xFFFFFFFF
    z = ((y >> 17) ^ y) & 0xFFFFFFFF
    return (z ^ (z << 5)) & 0xFFFFFFFF


class MT19937:
    N, M = 624, 397
    MATRIX_A = 0x9908B0DF
    UPPER_MASK = 0x80000000
    LOWER_MASK = 0x7FFFFFFF

    def __init__(self, seed):
        self.state = [0] * self.N
        self.state[0] = seed & 0xFFFFFFFF
        for i in range(1, self.N):
            prev = self.state[i - 1]
            self.state[i] = (1812433253 * (prev ^ (prev >> 30)) + i) & 0xFFFFFFFF
        self.index = self.N

    def _twist(self):
        for i in range(self.N):
            y = (self.state[i] & self.UPPER_MASK) | (self.state[(i + 1) % self.N] & self.LOWER_MASK)
            nxt = self.state[(i + self.M) % self.N] ^ (y >> 1)
            if y & 1:
                nxt ^= self.MATRIX_A
            self.state[i] = nxt & 0xFFFFFFFF
        self.index = 0

    def next(self):
        if self.index >= self.N:
            self._twist()
        y = self.state[self.index]
        self.index += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        return (y ^ (y >> 18)) & 0xFFFFFFFF


def keystream(seed, n=128):
    mt = MT19937(seed)
    return bytes(mt.next() & 0xFF for _ in range(n))


def checksum16(data, seed):
    acc = 0
    for b in data:
        acc ^= b
    n = seed & 0xFF
    r = n % 3
    if r == 0:
        v = (n ^ acc) & 0xFFFF
        return ((v << 3) - v + 17) & 0xFFFF
    if r == 1:
        v = (((n >> 4) | (n << 4 & 0xFFFF)) & 0xFFFF) ^ acc ^ 85
        return (v + n) & 0xFFFF
    v = ((~n) & 0xFFFFFFFF) ^ acc
    return ((v + 51) * 3 ^ n) & 0xFFFF


def lz4_decompress(src, expected):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0 or off > len(out):
            raise ValueError(f"bad LZ4 offset {off} at {i}")
        mlen = (token & 0xF) + 4
        if (token & 0xF) == 15:
            while True:
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        if len(out) + mlen > expected:
            mlen = expected - len(out)
        st = len(out) - off
        for k in range(mlen):
            out.append(out[st + k])
        if len(out) >= expected:
            break
    if len(out) != expected:
        raise ValueError(f"LZ4 size {len(out)} != {expected}")
    return bytes(out)


def lz4_compress_wolf(src: bytes) -> bytes:
    """Wolf / NirasCode 的 LZ4 block 压缩，保证与原存档字节级一致。"""
    t = len(src)
    if t == 0:
        return b""
    out = bytearray()
    table = [-1] * 65536
    r = 0
    o = 0
    limit = t - 12

    def emit_length(v):
        while v >= 255:
            out.append(255)
            v -= 255
        out.append(v)

    def u32(p):
        return struct.unpack_from("<I", src, p)[0]

    while o <= limit:
        s = u32(o)
        c = (((s * 2654435761) & 0xFFFFFFFF) >> 16) & 0xFFFF
        d = table[c]
        table[c] = o
        if d < 0 or o - d > 65535 or u32(d) != s:
            o += 1 + ((o - r) >> 5)
            continue
        p = o - r
        m = t - 5 - o
        f = 4
        while f < m and src[d + f] == src[o + f]:
            f += 1
        u = min(p, 15)
        v = min(f - 4, 15)
        out.append((u << 4) | v)
        if p >= 15:
            emit_length(p - 15)
        out += src[r:o]
        h = o - d
        out.append(h & 0xFF)
        out.append(h >> 8)
        if f - 4 >= 15:
            emit_length(f - 4 - 15)
        o += f
        r = o
    c = t - r
    out.append(min(c, 15) << 4)
    if c >= 15:
        emit_length(c - 15)
    out += src[r:]
    return bytes(out)


def _swap_blocks(e):
    t = CRYPT_START + e[11] % 30
    a = 80 + e[14] % 40
    if a + 20 > len(e):
        raise ValueError("Mode 3 block swap out of range")
    for n in range(20):
        e[t + n], e[a + n] = e[a + n], e[t + n]


def _crypt(e, seed):
    ks = keystream(seed)
    for n in range(CRYPT_START, len(e)):
        e[n] ^= ks[n % 128]


def decrypt(raw: bytes, verbose=True):
    if len(raw) < HEADER_SIZE or raw[8] != 3:
        raise ValueError("not a Wolf RPG Mode 3 save")
    e = bytearray(raw)
    seed = gen_mt_seed([e[0], e[1], e[5]])
    _swap_blocks(e)
    _crypt(e, seed)
    s8 = sum(e[CRYPT_START:]) & 0xFF
    if s8 != e[3]:
        raise ValueError(f"sum8 mismatch: {s8} != {e[3]}")
    dec_len, enc_len = struct.unpack_from("<II", e, CRYPT_START)
    if enc_len <= 0 or HEADER_SIZE + enc_len != len(e):
        raise ValueError(f"size mismatch: enc_len={enc_len}, actual={len(e)-HEADER_SIZE}")
    payload = lz4_decompress(bytes(e[HEADER_SIZE:HEADER_SIZE + enc_len]), dec_len)
    ck = checksum16(payload, e[9])
    expected = (e[4] << 8) | e[7]
    if ck != expected:
        raise ValueError(f"checksum16 mismatch: {ck:#06x} != {expected:#06x}")
    if payload[0] != 0x19 or payload[-1] != 0x19:
        raise ValueError("missing 0x19 stream marker")
    if verbose:
        print("OK: seed", hex(seed), "dec_len", dec_len, "enc_len", enc_len,
              "sum8", hex(s8), "ck16", hex(ck))
    return bytes(e[:CRYPT_START]), payload


def pack_save(original_raw: bytes, payload: bytes) -> bytes:
    """基于原存档头，把修改后的 payload 重新加密为可加载的 .sav。"""
    h = bytearray(original_raw[:CRYPT_START])
    block = lz4_compress_wolf(payload)
    dec_len = len(payload)
    enc_len = len(block)
    e = bytearray(HEADER_SIZE + enc_len)
    e[:CRYPT_START] = h
    struct.pack_into("<II", e, CRYPT_START, dec_len, enc_len)
    e[HEADER_SIZE:] = block
    e[3] = sum(e[CRYPT_START:]) & 0xFF
    ck = checksum16(payload, e[9])
    e[4] = (ck >> 8) & 0xFF
    e[7] = ck & 0xFF
    seed = gen_mt_seed([e[0], e[1], e[5]])
    _crypt(e, seed)
    _swap_blocks(e)  # 自逆操作
    return bytes(e)


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "savedata01.sav"
    dst = sys.argv[2] if len(sys.argv) > 2 else src.rsplit(".", 1)[0] + "_payload.bin"
    raw = open(src, "rb").read()
    hdr, payload = decrypt(raw)
    open(dst, "wb").write(payload)
    print("payload:", len(payload), "->", dst)
    repacked = pack_save(raw, payload)
    print("round-trip byte-exact:", repacked == raw, "len", len(repacked), len(raw))
