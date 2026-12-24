# -*- coding: utf-8 -*-
"""《吞食天地2完全版 卫道篇正式版 v2.41》存档编辑器 v2

功能：
  - 全武将列表（自动从存档识别武将记录与姓名，支持搜索）
  - 属性数值编辑 + 装备/技能/道具全部下拉选择（含 ID 与中文名）
  - 载入 .sav -> 解密/解压 -> 编辑 -> 重新加密打包（含备份与回读校验）

存档格式：WOLF RPG Editor Mode 3（块交换 + MT19937 128 字节密钥流 + LZ4）。
运行: python sav_editor.py [存档路径]
"""
import os
import re
import struct
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from wolf_save_codec import decrypt, pack_save
from item_data import scan_items
import game_data as G

RECORD_SIZE = 519
NAME_RE = re.compile(rb"\\c\[15\](.*?)\\c\[0\]")


def _norm_dict(d):
    """把 CT 表里的无符号 -1 (4294967295) 归一为 -1，并按 ID 排序返回列表。"""
    out = {}
    for k, v in d.items():
        kk = -1 if k in (4294967295, 0xFFFFFFFF) else int(k)
        out[kk] = str(v).strip()
    return out


SKILLS = _norm_dict(G.SKILLS)
WEAPONS = _norm_dict(G.WEAPONS)
SHIELDS = _norm_dict(G.SHIELDS)
ARMORS = _norm_dict(G.ARMORS)
HELMETS = _norm_dict(G.HELMETS)
ACCESSORIES = _norm_dict(G.ACCESSORIES)
BOOKS = _norm_dict(G.BOOKS)
MOUNTS = _norm_dict(G.MOUNTS)
WEAPON_TYPES = _norm_dict(G.WEAPON_TYPES)
JOIN_STATUS = {-1: "未加入", 1: "已加入"}
LEAVE_STATUS = {0: "不可离队", 1: "可以离队"}
EXTRA_WEAPON_TYPES = {-1: "无", **WEAPON_TYPES}

EQUIP_SLOTS = (0x5C, 0x60, 0x64, 0x68, 0x6C, 0x70, 0x12C, 0x138)
SLOT_CANDIDATES = {
    0x5C: (("武器", WEAPONS),),
    0x60: (("盾牌", SHIELDS), ("头盔", HELMETS), ("铠甲", ARMORS)),
    0x64: (("铠甲", ARMORS), ("盾牌", SHIELDS), ("头盔", HELMETS)),
    0x68: (("头盔", HELMETS), ("盾牌", SHIELDS), ("铠甲", ARMORS)),
    0x6C: (("饰品1", ACCESSORIES),),
    0x70: (("饰品2", ACCESSORIES),),
    0x12C: (("坐骑", MOUNTS),),
    0x138: (("书籍", BOOKS),),
}

# 数值字段：(显示名, 偏移, 最小, 最大, 提示)
NUM_FIELDS = (
    ("最大兵士数", 0x0C, 0, 99999, "兵力上限（升级恢复）"),
    ("当前兵士数", 0x08, 0, 99999, "当前兵力"),
    ("最大策略点", 0x10, 0, 9999, "策略点上限"),
    ("当前策略点", 0x14, 0, 9999, "当前策略点"),
    ("智力", 0x20, 0, 999, "影响计策伤害/命中"),
    ("速度", 0x28, 0, 999, "影响行动顺序"),
    ("武力", 0x38, 0, 999, "影响物理伤害"),
    ("会心率", 0x34, 0, 999, "隐藏数值"),
    ("经验值", 0x4C, 0, 99999999, "当前累计经验"),
    ("兵种ID", 0x50, -1, 99999, "兵种/阵型编号"),
    ("地图计策等级", 0x00, 0, 99, "最多 99"),
)
# 下拉字段：(显示名, 偏移, 选项字典)
COMBO_FIELDS = (
    ("加入状态", 0x74, JOIN_STATUS),
    ("可否离队", 0x54, LEAVE_STATUS),
    ("技能", 0x40, SKILLS),
    ("主武器类型", 0x7C, WEAPON_TYPES),
    ("额外武器类型", 0x94, EXTRA_WEAPON_TYPES),
)


def _is_hero_record(payload: bytes, p: int) -> bool:
    """按记录结构特征校验 p 处是否是一条有效武将记录（不依赖具体数值）。"""
    if p < 0 or p + 0x140 > len(payload):
        return False
    v = lambda o: struct.unpack_from("<i", payload, p + o)[0]
    if (v(0x00), v(0x04), v(0x18), v(0x1C), v(0x3C)) != (1, 99, 1, 4, 1):
        return False
    mh, ch, ms, cs = v(0x08), v(0x0C), v(0x10), v(0x14)
    if not (1 <= mh <= 99999 and 0 <= ch <= mh and 0 <= ms <= 9999 and 0 <= cs <= ms):
        return False
    if not (0 <= v(0x20) <= 999 and 0 <= v(0x28) <= 999 and 0 <= v(0x38) <= 999):
        return False
    if not (80 <= v(0x24) <= 300 and 0 <= v(0x2C) <= 300 and 0 <= v(0x30) <= 300):
        return False
    if not (0 <= v(0x4C) <= 99999999):
        return False
    for o in EQUIP_SLOTS[:6]:
        x = v(o)
        if not (x == -1 or 1 <= x <= 39999):
            return False
    return True


def scan_heroes(payload: bytes):
    """返回 [(记录起点, 姓名), ...]，按存档中的原始顺序。"""
    pat = struct.pack("<II", 1, 99)
    pos, i = [], 0
    while True:
        i = payload.find(pat, i)
        if i < 0:
            break
        pos.append(i)
        i += 1
    out = []
    for p in pos:
        if not _is_hero_record(payload, p):
            continue
        m = NAME_RE.search(payload[p:p + RECORD_SIZE])
        name = m.group(1).decode("utf-8", "replace") if m else ""
        out.append((p, name))
    return out


def find_heroes(payload: bytes) -> dict:
    """兼容旧接口：返回刘关张三人起点。"""
    found = {name: base for base, name in scan_heroes(payload) if name in ("刘备", "关羽", "张飞")}
    if len(found) < 3:
        raise ValueError("未找到刘关张三人记录（共识别 %d 条）" % len(scan_heroes(payload)))
    return found


def detect_slot_categories(heroes):
    """根据存档实际装备 ID 分布，自动判定各装备槽对应的类别与名称。"""
    result = {}
    # heroes 元素是 (payload, base)；仅用于统计 ID 命中数
    for off, candidates in SLOT_CANDIDATES.items():
        best = candidates[0]
        if len(candidates) > 1:
            scores = []
            for label, mapping in candidates:
                score = sum(1 for payload, base in heroes
                            if struct.unpack_from("<i", payload, base + off)[0] in mapping)
                scores.append((score, label, mapping))
            scores.sort(reverse=True)
            best = (scores[0][1], scores[0][2])
        result[off] = best
    return result


def build_fields(slot_cats):
    """返回 (基础字段列表, 下拉字段列表)，每项含 (显示名, 偏移, 选项/范围, 提示)。"""
    base = [(label, off, lo, hi, tip) for label, off, lo, hi, tip in NUM_FIELDS]
    combos = [(label, off, mapping, "") for label, off, mapping in COMBO_FIELDS]
    for off in EQUIP_SLOTS:
        label, mapping = slot_cats[off]
        combos.append((label, off, mapping, "装备下拉选择，-1 表示无"))
    return base, combos


class SavEditor(tk.Tk):
    def __init__(self, initial_path=None):
        super().__init__()
        self.title("吞食天地2 卫道篇 v2.41 存档编辑器")
        self.geometry("1180x740")
        self.minsize(1000, 640)
        self.configure(bg="#f4f5f7")

        self.path = None
        self.raw = None
        self.header = None
        self.payload = None
        self.heroes = []            # [(base, name)]
        self.slot_cats = {}
        self.base_fields = []
        self.combo_fields = []
        self.edits = {}             # base -> {offset: int}
        self.current_idx = None
        self.vars = {}              # (base, offset) -> StringVar
        self.widgets = {}           # (base, offset) -> widget
        self.combo_maps = {}        # (base, offset) -> {display: int}
        self._filling = False
        self.search_var = tk.StringVar(value="")
        self.show_unnamed = tk.BooleanVar(value=False)
        self.all_heroes = []        # [(base, name)] 含无名记录
        self.items = []             # 道具条目 [{off,id,flag,qty,name}]
        self.item_edits = {}        # 数量字段偏移 -> 新数量

        self._build_ui()
        if initial_path and os.path.isfile(initial_path):
            self.after(100, lambda: self.load(initial_path))

    # ---------- UI ----------
    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        font = ("Microsoft YaHei UI", 10)
        style.configure("TButton", font=font, padding=(9, 5))
        style.configure("TLabel", font=font)
        style.configure("TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"), foreground="#244061")
        style.configure("Treeview", font=("Microsoft YaHei UI", 9), rowheight=24)
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))

        bar = ttk.Frame(self, padding=(12, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text="载入 .sav", command=self.cmd_load).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="另存为 .sav", command=self.cmd_save_as).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="保存并备份原文件", command=self.cmd_save_backup).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="还原本武将", command=self.cmd_revert).pack(side="left")

        self.info = tk.Label(self, text="未载入存档，请点击「载入 .sav」",
                             anchor="w", bg="#e8edf3", fg="#244061",
                             font=("Microsoft YaHei UI", 10), padx=14, pady=8)
        self.info.pack(fill="x", padx=12)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(10, 4))
        page1 = ttk.Frame(self.nb)
        page2 = ttk.Frame(self.nb)
        self.nb.add(page1, text="武将属性")
        self.nb.add(page2, text="道具 / 仓库")

        main = ttk.PanedWindow(page1, orient="horizontal")
        main.pack(fill="both", expand=True)

        # 左侧：全武将列表
        left = ttk.Frame(main, width=460)
        main.add(left, weight=0)
        search_bar = ttk.Frame(left, padding=(0, 0, 0, 6))
        search_bar.pack(fill="x")
        ttk.Label(search_bar, text="搜索：").pack(side="left")
        ent_search = ttk.Entry(search_bar, textvariable=self.search_var, width=18)
        ent_search.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(search_bar, text="显示无名", variable=self.show_unnamed,
                        command=self._rebuild_hero_list).pack(side="left", padx=(8, 0))
        self.search_var.trace_add("write", lambda *_: self._refresh_list())

        cols = ("no", "name", "str", "int", "spd", "soldier", "join", "off")
        heads = ("#", "姓名", "武力", "智力", "速度", "兵力", "状态", "偏移")
        widths = (36, 86, 46, 46, 46, 52, 62, 74)
        self.tree = ttk.Treeview(left, columns=cols, show="headings", height=26,
                                 selectmode="browse")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="center" if c != "name" else "w")
        self.tree.tag_configure("in", background="#e8f3ff")
        self.tree.tag_configure("out", foreground="#777")
        sy = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=sy.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sy.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # 右侧：滚动编辑区
        right = ttk.Frame(main)
        main.add(right, weight=1)
        self.canvas = tk.Canvas(right, bg="#f4f5f7", highlightthickness=0)
        vs = ttk.Scrollbar(right, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vs.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.form = ttk.Frame(self.canvas, padding=(6, 4))
        self.canvas.create_window((0, 0), window=self.form, anchor="nw")
        self.form.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

        self.hero_title = tk.Label(self.form, text="请先载入存档",
                                   anchor="w", bg="#f4f5f7", fg="#244061",
                                   font=("Microsoft YaHei UI", 12, "bold"), pady=6)
        self.hero_title.pack(fill="x")
        self.grp_base = ttk.LabelFrame(self.form, text="人物属性", padding=(12, 10))
        self.grp_base.pack(fill="x", pady=(2, 10))
        self.grp_base.columnconfigure(1, weight=1)
        self.grp_base.columnconfigure(3, weight=1)
        self.grp_combo = ttk.LabelFrame(self.form, text="属性下拉 / 装备与道具", padding=(12, 10))
        self.grp_combo.pack(fill="x", pady=(0, 10))
        self.grp_combo.columnconfigure(1, weight=1)
        self.grp_combo.columnconfigure(3, weight=1)

        # ---- 道具 / 仓库 页 ----
        itop = ttk.Frame(page2, padding=(8, 8))
        itop.pack(fill="x")
        ttk.Label(itop, text="搜索：").pack(side="left")
        self.item_search = tk.StringVar(value="")
        ttk.Entry(itop, textvariable=self.item_search, width=22).pack(side="left")
        self.item_search.trace_add("write", lambda *_: self._refresh_items())
        ttk.Button(itop, text="全部设为 30", command=self.cmd_items_30).pack(side="left", padx=(14, 4))
        ttk.Button(itop, text="选中项设为", command=self.cmd_item_set).pack(side="left", padx=(6, 0))
        self.item_val = tk.StringVar(value="30")
        ttk.Entry(itop, textvariable=self.item_val, width=6).pack(side="left", padx=4)
        ttk.Button(itop, text="还原改动", command=self.cmd_items_revert).pack(side="left", padx=6)

        self.item_tip = tk.Label(page2, text="未载入存档，请点击「载入 .sav」",
                                 anchor="w", bg="#fff8e6", fg="#7a5b00",
                                 font=("Microsoft YaHei UI", 9), padx=10, pady=4)
        self.item_tip.pack(fill="x", padx=(8, 0))

        icols = ("id", "name", "qty", "off")
        iheads = ("道具 ID", "名称", "数量", "字段偏移")
        iwidths = (90, 260, 80, 130)
        self.itree = ttk.Treeview(page2, columns=icols, show="headings", height=26)
        for c, h, w in zip(icols, iheads, iwidths):
            self.itree.heading(c, text=h)
            self.itree.column(c, width=w, anchor="center" if c != "name" else "w")
        self.itree.tag_configure("mod", background="#fff0d8")
        isy = ttk.Scrollbar(page2, orient="vertical", command=self.itree.yview)
        self.itree.configure(yscroll=isy.set)
        self.itree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        isy.pack(side="right", fill="y", pady=8)
        self.itree.bind("<Double-1>", self._on_item_double)

        self.status = tk.Label(self, text="就绪", anchor="w", bg="#f4f5f7",
                               fg="#555", font=("Microsoft YaHei UI", 9),
                               padx=14, pady=4)
        self.status.pack(fill="x", side="bottom")

    def _on_wheel(self, event):
        if self.canvas.winfo_exists():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    # ---------- 表单构建 ----------
    def _clear_form(self):
        for w in self.grp_base.winfo_children() + self.grp_combo.winfo_children():
            w.destroy()
        self.vars.clear()
        self.widgets.clear()
        self.combo_maps.clear()

    def _build_form(self):
        self._clear_form()
        self.base_fields, self.combo_fields = build_fields(self.slot_cats)
        for idx, (label, off, lo, hi, tip) in enumerate(self.base_fields):
            row, col = divmod(idx, 2)
            lc, ec = col * 2, col * 2 + 1
            ttk.Label(self.grp_base, text="%s  (+0x%02X)" % (label, off)).grid(
                row=row, column=lc, sticky="w", padx=(0, 8), pady=4)
            var = tk.StringVar(value="")
            var.trace_add("write", self._on_value_change)
            ent = ttk.Entry(self.grp_base, textvariable=var, width=16,
                            font=("Consolas", 10))
            ent.grid(row=row, column=ec, sticky="w", padx=(0, 18), pady=4)
            ToolTip(ent, "%s：范围 %d ~ %d；%s" % (label, lo, hi, tip))
            self.widgets[(0, off)] = ent
            self.vars[(0, off)] = var
        for idx, (label, off, mapping, tip) in enumerate(self.combo_fields):
            row, col = divmod(idx, 2)
            lc, ec = col * 2, col * 2 + 1
            ttk.Label(self.grp_combo, text="%s  (+0x%02X)" % (label, off)).grid(
                row=row, column=lc, sticky="w", padx=(0, 8), pady=4)
            var = tk.StringVar(value="")
            var.trace_add("write", self._on_value_change)
            cb = ttk.Combobox(self.grp_combo, textvariable=var, width=24,
                              state="readonly", font=("Microsoft YaHei UI", 9))
            cb.grid(row=row, column=ec, sticky="w", padx=(0, 18), pady=4)
            ToolTip(cb, "%s：下拉选择（%s）" % (label, tip or "可直接在存档中按 ID 定位"))
            self.widgets[(0, off)] = cb
            self.vars[(0, off)] = var

    def _fill_hero_form(self, base):
        """把 base 记录的当前值（含未保存修改）填入表单。"""
        self._filling = True
        try:
            cur_edits = self.edits.get(base, {})
            for label, off, lo, hi, tip in self.base_fields:
                val = cur_edits.get(off, struct.unpack_from("<i", self.payload, base + off)[0])
                self.vars[(0, off)].set(str(val))
            for label, off, mapping, tip in self.combo_fields:
                val = cur_edits.get(off, struct.unpack_from("<i", self.payload, base + off)[0])
                opts = {}
                for k in sorted(mapping):
                    opts["%d %s" % (k, mapping[k])] = k
                if val not in opts:
                    opts["%d (未知ID)" % val] = val
                self.combo_maps[(0, off)] = opts
                cb = self.widgets[(0, off)]
                cb["values"] = list(opts.keys())
                disp = next((d for d, v in opts.items() if v == val), "")
                self.vars[(0, off)].set(disp)
        finally:
            self._filling = False

    # ---------- 数据操作 ----------
    def _on_value_change(self, *_):
        if self._filling or not self.raw or self.current_idx is None:
            return
        self._refresh_info()
        self._refresh_current_row()

    def _commit_current(self):
        """把当前表单的合法值记入 self.edits，切换武将/保存前调用。"""
        if not self.raw or self.current_idx is None:
            return True
        base, _name = self.heroes[self.current_idx]
        ed = self.edits.setdefault(base, {})
        for label, off, lo, hi, tip in self.base_fields:
            text = self.vars[(0, off)].get().strip()
            try:
                val = int(text, 10)
            except ValueError:
                raise ValueError("「%s - %s」不是有效整数：%r" % (self._name_of(base), label, text))
            if not (lo <= val <= hi):
                raise ValueError("「%s - %s」超出范围 %d~%d：%d" % (self._name_of(base), label, lo, hi, val))
            orig = struct.unpack_from("<i", self.payload, base + off)[0]
            if val == orig:
                ed.pop(off, None)
            else:
                ed[off] = val
        for label, off, mapping, tip in self.combo_fields:
            text = self.vars[(0, off)].get()
            opts = self.combo_maps.get((0, off), {})
            if text not in opts:
                raise ValueError("「%s - %s」请选择下拉列表中的项目" % (self._name_of(base), label))
            val = opts[text]
            orig = struct.unpack_from("<i", self.payload, base + off)[0]
            if val == orig:
                ed.pop(off, None)
            else:
                ed[off] = val
        if not ed:
            self.edits.pop(base, None)
        return True

    def _name_of(self, base):
        for b, n in self.heroes:
            if b == base:
                return n or ("偏移%d" % base)
        return "偏移%d" % base

    def _get_val(self, base, off):
        return self.edits.get(base, {}).get(off, struct.unpack_from("<i", self.payload, base + off)[0])

    def _rebuild_hero_list(self):
        if not self.raw:
            return
        try:
            self._commit_current()
        except Exception:
            pass
        self.heroes = list(self.all_heroes) if self.show_unnamed.get() else [
            (b, n) for b, n in self.all_heroes if n]
        self.current_idx = None
        self.tree.selection_remove(*self.tree.get_children())
        self._refresh_list()
        self._refresh_info()
        if self.tree.get_children():
            self.tree.selection_set(self.tree.get_children()[0])
            self._on_select()

    def _refresh_list(self):
        self.tree.delete(*self.tree.get_children())
        if not self.raw:
            return
        kw = self.search_var.get().strip().lower()
        for idx, (base, name) in enumerate(self.heroes):
            if kw and kw not in (name or "").lower() and kw not in str(base):
                continue
            join = self._get_val(base, 0x74)
            tag = "in" if join == 1 else "out"
            self.tree.insert("", "end", iid=str(idx), tags=(tag,), values=(
                idx + 1, name or "(无名)",
                self._get_val(base, 0x38), self._get_val(base, 0x20),
                self._get_val(base, 0x28), self._get_val(base, 0x08),
                "已加入" if join == 1 else "未加入", base))

    def _refresh_current_row(self):
        if self.current_idx is None:
            return
        idx = self.current_idx
        if not self.tree.exists(str(idx)):
            return
        base, name = self.heroes[idx]
        join = self._get_val(base, 0x74)
        self.tree.item(str(idx), tags=("in" if join == 1 else "out",), values=(
            idx + 1, name or "(无名)",
            self._get_val(base, 0x38), self._get_val(base, 0x20),
            self._get_val(base, 0x28), self._get_val(base, 0x08),
            "已加入" if join == 1 else "未加入", base))

    def _refresh_info(self):
        if self.raw is None:
            return
        tag = "  [已修改未保存]" if (self.edits or self.item_edits) else ""
        self.info.config(text="%s  |  %d 字节  |  识别 %d 名武将 / %d 个道具  |  已改 %d 名 + %d 项%s" % (
            os.path.basename(self.path), len(self.raw), len(self.heroes), len(self.items),
            len(self.edits), len(self.item_edits), tag))

    def _set_status(self, text):
        self.status.config(text=text)
        self.update_idletasks()

    def _on_select(self, _evt=None):
        sel = self.tree.selection()
        if not sel or self.raw is None:
            return
        try:
            self._commit_current()
        except ValueError as e:
            messagebox.showerror("数值错误", str(e), parent=self)
            return
        idx = int(sel[0])
        self.current_idx = idx
        base, name = self.heroes[idx]
        self.hero_title.config(text="%s   [记录偏移 %d / 0x%X]   %s" % (
            name or "(无名)", base, base, "（已修改）" if base in self.edits else ""))
        self._fill_hero_form(base)
        self._set_status("当前编辑：%s  |  记录偏移 %d" % (name or "(无名)", base))

    def load(self, path):
        self._set_status("正在解密 " + path + " ...")
        try:
            raw = open(path, "rb").read()
            header, payload = decrypt(raw, verbose=False)
            heroes = scan_heroes(payload)
            if not heroes:
                raise ValueError("未识别出任何武将记录")
            hero_pairs = [(payload, base) for base, _ in heroes]
            self.path = path
            self.raw = raw
            self.header = header
            self.payload = payload
            self.all_heroes = heroes
            self.heroes = list(heroes) if self.show_unnamed.get() else [(b, n) for b, n in heroes if n]
            self.slot_cats = detect_slot_categories(hero_pairs)
            self.edits = {}
            self.current_idx = None
            self._build_form()
            self._refresh_list()
            self.items = scan_items(payload)
            self.item_edits = {}
            self._refresh_items()
            self._refresh_item_tip()
            self._refresh_info()
            if self.tree.get_children():
                self.tree.selection_set(self.tree.get_children()[0])
                self._on_select()
            self._set_status("载入成功：识别 %d 名武将（另有 %d 条无名记录）、%d 个可编辑道具；解密/校验全部通过" % (
                len(self.heroes), len(self.all_heroes) - len(self.heroes), len(self.items)))
        except Exception as e:
            self._set_status("载入失败")
            messagebox.showerror("载入失败", "%s\n\n%s" % (path, e), parent=self)

    def _collect_payload(self):
        """把 self.edits 全部应用到 payload 副本。"""
        self._commit_current()
        out = bytearray(self.payload)
        for base, ed in self.edits.items():
            for off, val in ed.items():
                struct.pack_into("<i", out, base + off, val)
        for off, val in self.item_edits.items():
            struct.pack_into("<i", out, off, val)
        return bytes(out)

    def _save_to(self, dst, backup=False):
        self._set_status("正在加密打包 ...")
        try:
            payload = self._collect_payload()
            new_raw = pack_save(self.raw, payload)
            _, check = decrypt(new_raw, verbose=False)
            if check != payload:
                raise ValueError("回读校验失败：payload 不一致")
            if backup and os.path.abspath(dst) == os.path.abspath(self.path):
                bak = dst + ".bak"
                if not os.path.exists(bak):
                    with open(bak, "wb") as f:
                        f.write(self.raw)
            with open(dst, "wb") as f:
                f.write(new_raw)
            self.path = dst
            self.raw = new_raw
            self.payload = payload
            self.all_heroes = scan_heroes(payload)
            self.heroes = list(self.all_heroes) if self.show_unnamed.get() else [
                (b, n) for b, n in self.all_heroes if n]
            self.edits = {}
            self.current_idx = None
            self.items = scan_items(payload)
            self.item_edits = {}
            self._refresh_list()
            self._refresh_items()
            self._refresh_item_tip()
            self._refresh_info()
            if self.tree.get_children():
                self.tree.selection_set(self.tree.get_children()[0])
                self._on_select()
            self._set_status("已保存：%s（已通过全部加密校验与回读验证）" % dst)
            messagebox.showinfo("保存成功", "已写入并验证：\n%s" % dst, parent=self)
        except Exception as e:
            self._set_status("保存失败")
            messagebox.showerror("保存失败", str(e), parent=self)

    # ---------- 命令 ----------
    def cmd_load(self):
        p = filedialog.askopenfilename(
            title="选择游戏存档", parent=self,
            initialdir=os.path.dirname(self.path) if self.path else None,
            filetypes=[("WOLF 存档", "*.sav"), ("所有文件", "*.*")])
        if p:
            self.load(p)

    def cmd_save_as(self):
        if self.raw is None:
            return messagebox.showwarning("提示", "请先载入存档", parent=self)
        default = os.path.splitext(self.path)[0] + "_mod.sav"
        dst = filedialog.asksaveasfilename(
            title="另存为", parent=self, initialfile=os.path.basename(default),
            initialdir=os.path.dirname(default),
            defaultextension=".sav", filetypes=[("WOLF 存档", "*.sav")])
        if dst:
            self._save_to(dst, backup=False)

    def cmd_save_backup(self):
        if self.raw is None:
            return messagebox.showwarning("提示", "请先载入存档", parent=self)
        if messagebox.askyesno("确认覆盖",
                               "将修改写回原文件：\n%s\n\n自动备份为 .bak（仅首次备份）\n继续？" % self.path,
                               parent=self):
            self._save_to(self.path, backup=True)

    def cmd_revert(self):
        if self.raw is None or self.current_idx is None:
            return
        base, name = self.heroes[self.current_idx]
        self.edits.pop(base, None)
        self._fill_hero_form(base)
        self._refresh_current_row()
        self._refresh_info()
        self.hero_title.config(text="%s   [记录偏移 %d / 0x%X]" % (name or "(无名)", base, base))
        self._set_status("已还原「%s」本武将全部数值" % (name or "(无名)"))


    # ---------- 道具 / 仓库 ----------
    def _refresh_item_tip(self):
        if self.raw is None:
            self.item_tip.config(text="未载入存档，请点击「载入 .sav」")
        elif not self.items:
            self.item_tip.config(
                text="已载入 %s，但此存档没有可编辑的道具数量字段。"
                     "（WOLF 只把改动过的道具数量写入存档；要全道具 ×30，请用运行时内存工具修改后在游戏里保存一次）"
                     % os.path.basename(self.path))
        else:
            self.item_tip.config(
                text="已载入 %s  |  识别到 %d 个可编辑道具条目（数量字段＝ID+8）。"
                     "游戏背包共 262 种，其余道具的数量未在此存档中暴露。"
                     % (os.path.basename(self.path), len(self.items)))

    def _refresh_items(self):
        if not hasattr(self, "itree"):
            return
        self.itree.delete(*self.itree.get_children())
        if not self.items:
            self.itree.insert("", "end", iid="__empty__",
                              values=("—", "未识别到道具数量字段" if self.raw else "请先载入 .sav", "—", "—"))
            return
        q = self.item_search.get().strip()
        for it in self.items:
            if q and q not in it["name"] and q not in str(it["id"]):
                continue
            val = self.item_edits.get(it["off"], it["qty"])
            tag = ("mod",) if it["off"] in self.item_edits else ()
            self.itree.insert("", "end", iid=str(it["off"]),
                              values=(it["id"], it["name"], val, "0x%X" % it["off"]), tags=tag)

    def _set_item_qty(self, off, val):
        orig = next((x["qty"] for x in self.items if x["off"] == off), 0)
        if val == orig:
            self.item_edits.pop(off, None)
        else:
            self.item_edits[off] = val

    def _on_item_double(self, _evt=None):
        self.cmd_item_set()

    def cmd_item_set(self):
        sel = [s for s in self.itree.selection() if s.isdigit()]
        if not sel:
            return messagebox.showwarning("提示", "请先在列表中选中一个道具", parent=self)
        try:
            val = int(self.item_val.get())
        except ValueError:
            return messagebox.showwarning("提示", "数量必须是整数", parent=self)
        if not (0 <= val <= 99):
            return messagebox.showwarning("提示", "数量范围 0~99", parent=self)
        for s in sel:
            self._set_item_qty(int(s), val)
        self._refresh_items()
        self._set_status("已将 %d 个道具数量设为 %d（保存后生效）" % (len(sel), val))

    def cmd_items_30(self):
        if self.raw is None:
            return messagebox.showwarning("提示", "请先载入存档", parent=self)
        if not self.items:
            return messagebox.showwarning(
                "提示",
                "存档已载入：%s\n\n但这个文件里没有可编辑的道具数量字段。\n"
                "原因：WOLF 引擎只把「改动过」的道具数量写进存档，未经修改的存档通常不含这些字段。\n\n"
                "要得到全道具 ×30：运行 mem_tool.py 的 fill 命令修改运行时内存，"
                "再在游戏里「记录」保存一次，然后用本编辑器载入该存档即可。"
                % os.path.basename(self.path), parent=self)
        for it in self.items:
            self._set_item_qty(it["off"], 30)
        self._refresh_items()
        self._set_status("已将识别到的 %d 个道具全部设为 30（保存后生效）" % len(self.items))

    def cmd_items_revert(self):
        self.item_edits.clear()
        self._refresh_items()
        self._set_status("已还原道具数量改动")


class ToolTip:
    def __init__(self, widget, text):
        self.widget, self.text = widget, text
        self.tip = None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, _evt=None):
        if self.tip:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry("+%d+%d" % (x, y))
        tk.Label(self.tip, text=self.text, bg="#fffbe6", fg="#333",
                 font=("Microsoft YaHei UI", 9), relief="solid", bd=1,
                 padx=6, pady=3).pack()

    def hide(self, _evt=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


if __name__ == "__main__":
    app = SavEditor(sys.argv[1] if len(sys.argv) > 1 else None)
    app.mainloop()
