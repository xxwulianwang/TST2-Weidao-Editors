# -*- coding: utf-8 -*-
"""从 V2.35.CT 的 Lua 脚本提取武将列表 / 属性偏移 / 装备字典 -> hero_data.py"""
import html
import os
import re

CT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'V2.35.CT')
s = open(CT, encoding='utf-8', errors='replace').read()
script = ''
for b in re.findall(r'<CheatEntry>(.*?)</CheatEntry>', s, re.S):
    d = re.search(r'<Description>(.*?)</Description>', b, re.S)
    if d and '人物數值及編輯所修改' in html.unescape(d.group(1)):
        sc = re.search(r'<AssemblerScript>(.*?)</AssemblerScript>', b, re.S)
        if sc:
            script = html.unescape(sc.group(1))
        break
assert script, '未找到人物数值脚本'

# 武将列表
m = re.search(r'local heroList = \[\[(.*?)\]\]', script, re.S)
assert m
heroes = {}
for line in m.group(1).strip().splitlines():
    if ':' not in line:
        continue
    a, b = line.split(':', 1)
    heroes[int(a)] = b.strip()

# 属性偏移表（list 可能是变量名，也可能是内联字符串）
def parse_list(body):
    d = {}
    for line in body.replace('\\n', '\n').splitlines():
        if ':' not in line:
            continue
        a, b = line.split(':', 1)
        try:
            d[int(a)] = b.strip()
        except ValueError:
            pass
    return d


fields = []
lists = {}
for desc, off, lst in re.findall(
        r'\{desc="([^"]+)",\s*off="([0-9A-Fa-f]+)"(?:,\s*list=("[^"]*"|\w+))?[^}]*\}', script):
    off = int(off, 16)
    if lst and lst.startswith('"'):
        name = 'inline_%X' % off
        lists[name] = parse_list(lst.strip('"'))
        lst = name
    fields.append((desc, off, lst or None))

# 装备/技能字典
for name, body in re.findall(r'local (\w+List) = "([^"]*)"', script):
    lists[name] = parse_list(body)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hero_data.py')
with open(out, 'w', encoding='utf-8') as f:
    f.write('# -*- coding: utf-8 -*-\n"""武将列表 / 属性偏移 / 下拉字典（由 V2.35.CT 的 Lua 脚本生成）"""\n\n')
    f.write('HEROES = {\n')
    for k, v in sorted(heroes.items()):
        f.write('    %d: %r,\n' % (k, v))
    f.write('}\n\nFIELDS = [\n')
    for desc, off, lst in fields:
        f.write('    (%r, 0x%X, %r),\n' % (desc, off, lst))
    f.write(']\n\nLISTS = {\n')
    for name, d in lists.items():
        f.write('    %r: {\n' % name)
        for k, v in sorted(d.items()):
            f.write('        %d: %r,\n' % (k, v))
        f.write('    },\n')
    f.write('}\n')
print('生成', out)
print('武将', len(heroes), '字段', len(fields), '字典', {k: len(v) for k, v in lists.items()})
