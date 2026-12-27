# -*- coding: utf-8 -*-
"""按 msgid->msgstr 字典更新 .po 文件（保留 CRLF 与注释）"""
import ast, json, re, sys

def apply(path, tr):
    raw = open(path, 'rb').read().decode('utf-8')
    nl = '\r\n' if b'\r\n' in raw.encode('utf-8') else '\n'
    lines = raw.splitlines()
    changed = 0
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r'^(msgid )(".*")$', line)
        if m and i + 1 < len(lines):
            nxt = lines[i + 1]
            mt = re.match(r'^(msgstr )(".*")\s*$', nxt)
            if mt:
                try:
                    key = ast.literal_eval(m.group(2))
                    old = ast.literal_eval(mt.group(2))
                except Exception:
                    out.append(line); i += 1; continue
                if key in tr:
                    val = tr[key]
                    # 校验格式占位符一致
                    pk = set(re.findall(r'%[-+ #0-9.*]*[a-zA-Z]', key))
                    pv = set(re.findall(r'%[-+ #0-9.*]*[a-zA-Z]', val))
                    if pk != pv:
                        raise ValueError('占位符不匹配: %r -> %r' % (key, val))
                    if old != val:
                        changed += 1
                        out.append(line)
                        out.append('msgstr ' + json.dumps(val, ensure_ascii=False))
                        i += 2
                        continue
        out.append(line)
        i += 1
    open(path, 'wb').write(nl.join(out).encode('utf-8'))
    return changed

if __name__ == '__main__':
    import importlib
    path, mod = sys.argv[1], sys.argv[2]
    m = importlib.import_module(mod)
    print('updated %d entries in %s' % (apply(path, m.TR), path))
