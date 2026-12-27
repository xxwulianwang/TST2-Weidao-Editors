# -*- coding: utf-8 -*-
"""吞食天地2完全版 卫道篇 v2.65b —— 运行时内存编辑器

基于 Weidao-V2.65b-20261226.CT 的地址链 + mem_tool.py 的 Win32 读写能力。
直接附着游戏进程，读写道具数量、游戏数据，也可按绝对地址读写任意 u32。
道具行附带游戏内简体名称（来自 V2.65b 名称表），空名项可一键清理或补名。
连接时可自动把空名称槽补上简体名（只改名称表，不会新增游戏道具条目）。
"""
import os
import queue
import struct
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

import mem_tool as M
import item_names_patch as NP
from mem_data import CATS, STEP
from hero_data import HEROES, FIELDS, LISTS

FONT = ("Microsoft YaHei UI", 10)
SMALL = ("Microsoft YaHei UI", 9)
MONO = ("Consolas", 9)


def s32(v):
    """把 u32 按有符号显示（游戏里 -1 表示空/无）"""
    if v is None:
        return "-"
    return v - 0x100000000 if v >= 0x80000000 else v


class MemEditor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("吞食天地2 卫道篇 v2.65b 内存编辑器")
        self.geometry("1180x760")
        self.minsize(940, 620)
        self.g = None
        self.rows = []          # 道具行 [{cat,k,tail,name,addr,val,group}]
        self.game_rows = []     # 游戏数据行
        self.hero_rows = []     # 当前武将的属性行
        self.hero_id = 0
        self.dirty = set()      # 本次会话写入过的地址
        self.q = queue.Queue()
        self._busy = False
        self._build_ui()
        self.after(120, self._poll)
        self.after(350, lambda: self.cmd_connect(False))

    # ---------------- UI ----------------
    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("TButton", font=FONT, padding=(8, 4))
        style.configure("TLabel", font=FONT)
        style.configure("TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"),
                        foreground="#244061")
        style.configure("Treeview", font=SMALL, rowheight=23)
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))

        bar = ttk.Frame(self, padding=(12, 10))
        bar.pack(fill="x")
        self.btn_connect = ttk.Button(bar, text="连接游戏", command=lambda: self.cmd_connect(False))
        self.btn_connect.pack(side="left", padx=(0, 8))
        self.btn_rescan = ttk.Button(bar, text="重新定位根指针", command=lambda: self.cmd_connect(True))
        self.btn_rescan.pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="刷新数值", command=self.cmd_refresh).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="全部设为 30", command=self.cmd_all30).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="补全道具名称", command=self.cmd_inject_names).pack(side="left", padx=(0, 8))
        self.auto_names = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="连接时自动补名称表", variable=self.auto_names).pack(side="left", padx=(0, 8))
        ttk.Label(bar, text="需先启动游戏并载入存档；修改后请在游戏里「记录」保存",
                  foreground="#a05a00", font=SMALL).pack(side="left", padx=12)

        self.info = tk.Label(self, text="未连接游戏进程", anchor="w", bg="#e8edf3",
                             fg="#244061", font=FONT, padx=14, pady=8)
        self.info.pack(fill="x", padx=12)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(10, 4))

        self._build_items_page()
        self._build_game_page()
        self._build_hero_page()
        self._build_raw_page()

        self.status = tk.Label(self, text="就绪", anchor="w", bg="#f4f5f7",
                               fg="#555", font=SMALL, padx=14, pady=4)
        self.status.pack(fill="x", side="bottom")

    def _make_tree(self, parent, cols, heads, widths, display=None):
        tv = ttk.Treeview(parent, columns=cols, show="headings")
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=w, anchor="w" if c in ("name", "note") else "center")
        # 内部保留全部列（iid / values 顺序不变），只把技术性列从界面上隐藏
        if display:
            tv.configure(displaycolumns=display)
        tv.tag_configure("mod", background="#fff0d8")
        tv.tag_configure("noname", foreground="#c00000")
        sy = ttk.Scrollbar(parent, orient="vertical", command=tv.yview)
        tv.configure(yscroll=sy.set)
        tv.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        sy.pack(side="right", fill="y", pady=8)
        return tv

    def _build_items_page(self):
        p = ttk.Frame(self.nb)
        self.nb.add(p, text="道具数量")
        top = ttk.Frame(p, padding=(8, 8))
        top.pack(fill="x")
        ttk.Label(top, text="分类：").pack(side="left")
        self.cat_var = tk.StringVar(value="全部")
        cb = ttk.Combobox(top, textvariable=self.cat_var, width=18, state="readonly",
                          values=["全部"] + [CATS[k] for k in ("258", "2AC", "300")])
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_items_tree())
        ttk.Label(top, text="  搜索：").pack(side="left")
        self.search_var = tk.StringVar(value="")
        e = ttk.Entry(top, textvariable=self.search_var, width=20)
        e.pack(side="left")
        self.search_var.trace_add("write", lambda *_: self._refresh_items_tree())
        ttk.Label(top, text="  设为：").pack(side="left")
        self.val_var = tk.StringVar(value="30")
        ttk.Entry(top, textvariable=self.val_var, width=7).pack(side="left", padx=3)
        ttk.Button(top, text="选中项设为", command=self.cmd_item_set).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="还原为 0", command=lambda: self.cmd_item_set(0)).pack(side="left", padx=6)

        top2 = ttk.Frame(p, padding=(8, 0))
        top2.pack(fill="x")
        ttk.Button(top2, text="只填有名称的道具为 30", command=self.cmd_fill_named).pack(side="left", padx=(0, 8))
        ttk.Button(top2, text="清理无名道具（设为 0）", command=self.cmd_clear_noname).pack(side="left", padx=(0, 8))
        ttk.Label(top2, text="名称表空槽的 ID 未被 V2.65b 道具列表收录；画面上空白「: 30」多为旧菜单重影，重开道具菜单即可消失",
                  foreground="#a05a00", font=SMALL).pack(side="left", padx=6)

        self.itv = self._make_tree(p, ("name", "gname", "cat", "k", "val", "addr"),
                                   ("CT 表名称", "游戏内名称", "分类", "槽位 k", "数量", "内存地址"),
                                   (340, 200, 170, 100, 100, 140),
                                   display=("name", "gname", "cat", "val"))
        self.itv.bind("<Double-1>", self._on_item_double)

    def _build_game_page(self):
        p = ttk.Frame(self.nb)
        self.nb.add(p, text="游戏数据")
        top = ttk.Frame(p, padding=(8, 8))
        top.pack(fill="x")
        ttk.Label(top, text="选中一行 → 双击或输入新值：").pack(side="left")
        self.gval_var = tk.StringVar(value="")
        ttk.Entry(top, textvariable=self.gval_var, width=16).pack(side="left", padx=6)
        ttk.Button(top, text="写入选中项", command=self.cmd_game_set).pack(side="left")
        ttk.Button(top, text="选择人物…", command=self.cmd_game_pick).pack(side="left", padx=6)
        ttk.Label(top, text="   （-1 表示空）", foreground="#777",
                  font=SMALL).pack(side="left")
        self.gtv = self._make_tree(p, ("name", "tail", "val", "addr", "note"),
                                   ("项目", "偏移", "当前值", "内存地址", "说明"),
                                   (280, 90, 130, 140, 460),
                                   display=("name", "val", "note"))
        self.gtv.bind("<Double-1>", self._on_game_double)
        self.gtv.bind("<<TreeviewSelect>>", self._on_game_select)
        tk.Label(p, text="提示：队伍人物与军师请点「选择人物…」或直接双击该行，用下拉列表选人（共 138 名，含「空」）；等级由经验值决定，请改经验值。",
                 anchor="w", bg="#fff8e6", fg="#7a5b00", font=SMALL,
                 padx=10, pady=5).pack(fill="x", padx=(8, 0), pady=(0, 6))

    def _build_raw_page(self):
        p = ttk.Frame(self.nb)
        self.nb.add(p, text="自定义地址")
        f = ttk.LabelFrame(p, text="按地址链解析（root + cat → k → tail）", padding=(12, 10))
        f.pack(fill="x", padx=10, pady=(10, 6))
        ttk.Label(f, text="cat（十六进制，如 258）").grid(row=0, column=0, sticky="w", pady=3)
        self.r_cat = tk.StringVar(value="258")
        ttk.Entry(f, textvariable=self.r_cat, width=12).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(f, text="k（槽位，如 0x8B8）").grid(row=0, column=2, sticky="w", padx=10)
        self.r_k = tk.StringVar(value="8B8")
        ttk.Entry(f, textvariable=self.r_k, width=12).grid(row=0, column=3, sticky="w", padx=6)
        ttk.Label(f, text="tail").grid(row=0, column=4, sticky="w", padx=10)
        self.r_tail = tk.StringVar(value="0")
        ttk.Entry(f, textvariable=self.r_tail, width=10).grid(row=0, column=5, sticky="w", padx=6)
        ttk.Button(f, text="解析并读取", command=self.cmd_raw_resolve).grid(row=0, column=6, padx=14)

        f2 = ttk.LabelFrame(p, text="直接读写绝对地址（u32，小端）", padding=(12, 10))
        f2.pack(fill="x", padx=10, pady=6)
        ttk.Label(f2, text="地址（十六进制）").grid(row=0, column=0, sticky="w", pady=3)
        self.r_addr = tk.StringVar(value="")
        ttk.Entry(f2, textvariable=self.r_addr, width=20).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Button(f2, text="读取", command=self.cmd_raw_read).grid(row=0, column=2, padx=8)
        ttk.Label(f2, text="新值（十进制，可负数）").grid(row=1, column=0, sticky="w", pady=6)
        self.r_val = tk.StringVar(value="")
        ttk.Entry(f2, textvariable=self.r_val, width=20).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Button(f2, text="写入", command=self.cmd_raw_write).grid(row=1, column=2, padx=8)

        f3 = ttk.LabelFrame(p, text="当前地址", padding=(12, 10))
        f3.pack(fill="both", expand=True, padx=10, pady=6)
        self.r_info = tk.Label(f3, text="尚未解析地址", anchor="w", font=MONO,
                               justify="left", fg="#244061")
        self.r_info.pack(fill="x")
        self.r_hex = tk.Text(f3, height=8, font=MONO, bg="#fbfbfd", relief="solid", bd=1)
        self.r_hex.pack(fill="both", expand=True, pady=(8, 0))

    # ---------------- 武将属性 ----------------
    def _build_hero_page(self):
        p = ttk.Frame(self.nb)
        self.nb.add(p, text="武将属性")
        top = ttk.Frame(p, padding=(8, 8))
        top.pack(fill="x")
        ttk.Label(top, text="选择武将：").pack(side="left")
        vals = ["%d  %s" % (i, n) for i, n in sorted(HEROES.items()) if i < 0x80000000]
        self.hero_var = tk.StringVar(value=vals[0])
        cb = ttk.Combobox(top, textvariable=self.hero_var, values=vals, width=26, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda _e: self._load_hero())
        ttk.Button(top, text="刷新", command=self._load_hero).pack(side="left", padx=8)
        ttk.Label(top, text="  双击某行修改；装备 / 技能类会弹出下拉选择",
                  foreground="#777", font=SMALL).pack(side="left")
        self.htv = self._make_tree(p, ("name", "off", "val", "meaning", "addr"),
                                   ("项目", "偏移", "当前值", "含义", "内存地址"),
                                   (280, 90, 130, 420, 140),
                                   display=("name", "val", "meaning"))
        self.htv.bind("<Double-1>", self._on_hero_double)
        bottom = ttk.Frame(p, padding=(8, 4))
        bottom.pack(fill="x")
        ttk.Label(bottom, text="选中项设为（数值或装备 ID）：").pack(side="left")
        self.hval_var = tk.StringVar()
        ttk.Entry(bottom, textvariable=self.hval_var, width=14).pack(side="left", padx=6)
        ttk.Button(bottom, text="写入", command=self.cmd_hero_set).pack(side="left")

    def _load_hero(self):
        if self.g is None:
            return
        try:
            self.hero_id = int(self.hero_var.get().split()[0])
        except (ValueError, IndexError):
            return
        self.hero_rows = []
        for desc, off, lst in FIELDS:
            a = self.g.resolve(0xC, self.hero_id * STEP, off)
            v = self.g.read_u32(a) if a else None
            meaning = LISTS.get(lst, {}).get(v, "") if (lst and v is not None) else ""
            self.hero_rows.append({'name': desc, 'off': off, 'val': v,
                                   'meaning': meaning, 'addr': a, 'lst': lst})
        self._refresh_hero_tree()
        self._set_status("已载入武将 %d %s 的 %d 项属性" %
                         (self.hero_id, HEROES.get(self.hero_id, ''), len(self.hero_rows)))

    def _refresh_hero_tree(self):
        self.htv.delete(*self.htv.get_children())
        if self.g is None:
            self.htv.insert("", "end", iid="__empty__", values=("未连接游戏进程", "—", "—", "—", "—"))
            return
        for r in self.hero_rows:
            self.htv.insert("", "end", iid="%X" % r['off'],
                            values=(r['name'], "0x%X" % r['off'], s32(r['val']),
                                    r['meaning'], hex(r['addr']) if r['addr'] else "-"),
                            tags=("mod",) if r['addr'] in self.dirty else ())

    def _hero_row(self, iid):
        return next((x for x in self.hero_rows if "%X" % x['off'] == iid), None)

    def _write_hero(self, r, val):
        n = self._write_u32(r['addr'], val)
        if n is None:
            messagebox.showerror("失败", "写入失败，地址链可能已失效，请点「重新定位根指针」", parent=self)
            return
        r['val'] = n
        r['meaning'] = LISTS.get(r['lst'], {}).get(n, "") if r['lst'] else ""
        self._refresh_hero_tree()
        self._set_status("已写入 %s（%s）= %d" %
                         (r['name'], HEROES.get(self.hero_id, ''), s32(n)))

    def _ask_choice(self, d, cur, title="选择数值", hint="选择（也可直接输入 ID 后回车）"):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("460x150")
        win.transient(self)
        ttk.Label(win, text=hint, font=FONT).pack(pady=(10, 4))
        opts = ["%d  %s" % (k, v) for k, v in sorted(d.items())]
        var = tk.StringVar()
        cb = ttk.Combobox(win, textvariable=var, values=opts, width=48)
        cb.pack(pady=4)
        if cur is not None and cur >= 0x80000000:
            cur -= 0x100000000
        cur_s = next((s for s in opts if int(s.split()[0]) == cur), "")
        if cur_s:
            var.set(cur_s)
        result = []

        def ok():
            t = var.get().strip()
            try:
                result.append(int(t.split()[0]))
            except (ValueError, IndexError):
                # 也允许直接输入名称（完整或部分匹配）
                result.append(next((k for k, v in d.items()
                                    if t and (t == v or t in v)), None))
            win.destroy()

        ttk.Button(win, text="确定", command=ok).pack(pady=6)
        cb.bind("<Return>", lambda _e: ok())
        cb.focus_set()
        self.wait_window(win)
        return result[0] if result else None

    def _on_hero_double(self, _evt=None):
        if self.g is None:
            return
        sel = self.htv.selection()
        if not sel or sel[0] == "__empty__":
            return
        r = self._hero_row(sel[0])
        if r is None:
            return
        if r['lst']:
            v = self._ask_choice(LISTS[r['lst']], r['val'])
        else:
            v = simpledialog.askinteger("修改数值", "%s：" % r['name'],
                                        initialvalue=s32(r['val']),
                                        minvalue=-1, maxvalue=4294967295, parent=self)
        if v is None:
            return
        self._write_hero(r, v)

    def cmd_hero_set(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        sel = self.htv.selection()
        if not sel or sel[0] == "__empty__":
            return messagebox.showwarning("提示", "请先选中一行", parent=self)
        v = self._parse_val(self.hval_var.get())
        if v is None:
            return messagebox.showwarning("提示", "请输入整数（可负数，如 -1）", parent=self)
        r = self._hero_row(sel[0])
        if r:
            self._write_hero(r, v)

    # ---------------- 连接 ----------------
    def _set_status(self, text):
        self.status.config(text=text)
        self.update_idletasks()

    def cmd_connect(self, rescan):
        if self._busy:
            return
        self._busy = True
        self.btn_connect.config(state="disabled")
        self.btn_rescan.config(state="disabled")
        self._set_status("正在连接游戏进程并定位根指针（首次或重新定位需扫描内存，请稍候）…")

        def work():
            try:
                if rescan:
                    try:
                        os.remove(M.CACHE_PATH)
                    except OSError:
                        pass
                    M.ROOT_OVERRIDE = None
                g = M.GameMem()
                self.q.put(("ok", g, None))
            except Exception as ex:
                self.q.put(("err", None, str(ex)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                typ, g, err = self.q.get_nowait()
                if typ == "ok":
                    self._on_connected(g)
                else:
                    messagebox.showerror("连接失败", err, parent=self)
                    self._set_status("连接失败：" + err)
                    self.info.config(text="未连接游戏进程 —— 请先启动游戏并载入存档，再点「连接游戏」")
                self._busy = False
                self.btn_connect.config(state="normal")
                self.btn_rescan.config(state="normal")
        except queue.Empty:
            pass
        self.after(120, self._poll)

    def _on_connected(self, g):
        self.g = g
        self.dirty.clear()
        self._build_rows()
        self._apply_names(self.auto_names.get())
        self._refresh_game_tree()
        self._load_hero()
        named = sum(1 for r in self.rows if r.get('gname'))
        self._set_status("连接成功，已读取 %d 个道具数量（名称表有名称 %d）、%d 项游戏数据、%d 名武将%s" %
                         (len(self.rows), named, len(self.game_rows), HERO_COUNT,
                          "；名称表已自动补全（不改变游戏道具列表）" if self.auto_names.get() else ""))

    def _update_info(self):
        if self.g is None:
            return
        named = sum(1 for r in self.rows if r.get('gname'))
        self.info.config(text=(
            "已连接：%s (pid=%d)  |  V2.65b 官方地址链  |  "
            "道具 %d 项（名称表有名称 %d / 空槽 %d）/ 游戏数据 %d 项 / 武将 %d 名" % (
                self.g.pname, self.g.pid, len(self.rows), named, len(self.rows) - named,
                len(self.game_rows), HERO_COUNT)))

    def _apply_names(self, do_inject):
        """读取游戏名称表同步到列表；do_inject=True 时先把 21 个空名槽补上。
        名称表在游戏进程内存里，重启游戏会还原，所以每次连接都要重新注入。"""
        if self.g is None:
            return None
        try:
            if do_inject:
                res = NP.inject(self.g)
                base, names = res['base'], res['names']
                stat = (res['ok'], res['skip'], res['fail'])
            else:
                base, names = NP.locate(self.g)
                stat = (0, 0, 0)
            for r in self.rows:
                gid = r.get('gid')
                if gid is not None:
                    r['gname'] = names.get(gid, '')
            self._refresh_items_tree()
            self._update_info()
            return base, names, stat
        except Exception as exc:
            self._set_status("读取/补全游戏名称表失败：%s" % exc)
            return None

    def cmd_inject_names(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        r = self._apply_names(True)
        if r is None:
            return messagebox.showerror("失败", "未能定位游戏道具名称表", parent=self)
        base, names, (ok, skip, fail) = r
        named = sum(1 for x in self.rows if x.get('gname'))
        msg = ("补入 %d 个名称，已有 %d 个，失败 %d 个。\n\n"
               "注意：V2.65b 的道具列表在启动时构建，补名称表不会让未收录的 ID 出现在背包；"
               "画面上空白「: 30」多为旧菜单文本重影，重新打开道具菜单或重读档即可消失。\n"
               "名称表在进程内存，重启游戏会还原（默认连接时自动补全）。" %
               (ok, skip, fail))
        self._set_status("补全道具名称：新写入 %d，已有 %d，失败 %d；当前有名称 %d / %d" %
                         (ok, skip, fail, named, len(self.rows)))
        messagebox.showinfo("完成", msg, parent=self)

    def _build_rows(self):
        g = self.g
        self.rows, self.game_rows = [], []
        seen = set()
        for e in M.parse_ct():
            a = g.resolve(e['cat'], e['k'], e['tail'])
            v = g.read_u32(a) if a else None
            row = dict(e, addr=a, val=v)
            if e['cat'] == 0x204:
                row['note'] = GAME_NOTES.get(e['tail'], '')
                self.game_rows.append(row)
                continue
            if e['k'] % STEP:
                continue
            key = (e['cat'], e['k'], e['tail'])
            if key in seen:
                continue
            seen.add(key)
            row['group'] = M.cat_label(e['cat'])
            self.rows.append(row)

    # ---------------- 列表刷新 ----------------
    def _refresh_items_tree(self):
        if not hasattr(self, "itv"):
            return
        self.itv.delete(*self.itv.get_children())
        if self.g is None:
            self.itv.insert("", "end", iid="__empty__", values=("未连接游戏进程", "—", "—", "—", "—", "—"))
            return
        cat = self.cat_var.get()
        q = self.search_var.get().strip()
        for r in self.rows:
            if cat != "全部" and r['group'] != cat:
                continue
            gn = r.get('gname', '')
            if q and q not in r['name'] and q not in gn and q not in ("%X" % r['k']):
                continue
            tags = []
            if r['addr'] in self.dirty:
                tags.append("mod")
            if not gn:
                tags.append("noname")
            self.itv.insert("", "end", iid="%X_%X" % (r['cat'], r['k']),
                            values=(r['name'], gn or "（无名称）", r['group'], "0x%X" % r['k'],
                                    s32(r['val']), hex(r['addr']) if r['addr'] else "-"),
                            tags=tuple(tags))

    def _refresh_game_tree(self):
        if not hasattr(self, "gtv"):
            return
        keep = [s for s in self.gtv.selection() if s != "__empty__"]
        self.gtv.delete(*self.gtv.get_children())
        if self.g is None:
            self.gtv.insert("", "end", iid="__empty__", values=("未连接游戏进程", "—", "—", "—", "—"))
            return
        for r in self.game_rows:
            cur = s32(r['val'])
            shown = ("%d  %s" % (cur, HERO_CHOICES.get(cur, "未知人物"))
                     if r['tail'] in PARTY_TAILS else cur)
            self.gtv.insert("", "end", iid="%X" % r['tail'],
                            values=(r['name'], "0x%X" % r['tail'], shown,
                                    hex(r['addr']) if r['addr'] else "-", r['note']))
        # 重建列表后恢复选中行，避免写入一次就丢失选中状态
        alive = set(self.gtv.get_children())
        for s in keep:
            if s in alive:
                self.gtv.selection_set(s)
                break

    # ---------------- 写入 ----------------
    def _write_u32(self, addr, val):
        if self.g is None or addr is None:
            return None
        if not self.g.write_u32(addr, val):
            return None
        n = self.g.read_u32(addr)
        if n is not None:
            self.dirty.add(addr)
        return n

    def _parse_val(self, s, lo=-2147483648, hi=4294967295):
        try:
            return int(str(s).strip(), 0) if str(s).strip().lower().startswith("0x") else int(str(s).strip())
        except ValueError:
            return None

    def cmd_item_set(self, forced=None):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        v = forced if forced is not None else self._parse_val(self.val_var.get())
        if v is None or not (0 <= v <= 999999):
            return messagebox.showwarning("提示", "数量必须是 0~999999 的整数", parent=self)
        sel = [s for s in self.itv.selection() if "_" in s and s != "__empty__"]
        if not sel:
            return messagebox.showwarning("提示", "请先在列表中选中道具（可按住 Ctrl / Shift 多选）", parent=self)
        ok = fail = 0
        for s in sel:
            r = next((x for x in self.rows if "%X_%X" % (x['cat'], x['k']) == s), None)
            if r is None:
                continue
            n = self._write_u32(r['addr'], v)
            if n is None:
                fail += 1
            else:
                r['val'] = n
                ok += 1
        self._refresh_items_tree()
        self._set_status("写入完成：成功 %d，失败 %d，目标数量 %d" % (ok, fail, v))

    def _bulk_set(self, rows, val):
        ok = fail = 0
        for r in rows:
            n = self._write_u32(r['addr'], val)
            if n is None:
                fail += 1
            else:
                r['val'] = n
                ok += 1
        self._refresh_items_tree()
        return ok, fail

    def cmd_all30(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        noname = sum(1 for r in self.rows if not r.get('gname'))
        if not messagebox.askyesno(
                "确认", "将全部 %d 种道具的持有数量写入 30？\n"
                        "其中 %d 种在游戏里没有名称，写入后会显示为空白条目。\n"
                        "（立即写入游戏内存，游戏内保存后才会写进存档）" %
                        (len(self.rows), noname), parent=self):
            return
        ok, fail = self._bulk_set(self.rows, 30)
        self._set_status("全部设为 30：成功 %d，失败 %d" % (ok, fail))
        messagebox.showinfo("完成", "已写入 %d 种道具，失败 %d 个。\n"
                                    "请在游戏里用「记录」保存以固化到存档。" % (ok, fail), parent=self)

    def cmd_fill_named(self):
        """只给游戏名称表里有名字的道具写 30，跳过会造成空白名字的槽"""
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        named = [r for r in self.rows if r.get('gname')]
        skip = len(self.rows) - len(named)
        if not messagebox.askyesno(
                "确认", "将 %d 种「游戏内有名称」的道具设为 30？\n"
                        "%d 种无名道具保持原值，不会写入。\n"
                        "（立即写入游戏内存，游戏内保存后才会写进存档）" %
                        (len(named), skip), parent=self):
            return
        ok, fail = self._bulk_set(named, 30)
        self._set_status("只填有名称道具：成功 %d，失败 %d，跳过无名 %d" % (ok, fail, skip))
        messagebox.showinfo("完成", "已写入 %d 种有名称的道具，失败 %d 个，跳过无名 %d 个。" %
                            (ok, fail, skip), parent=self)

    def cmd_clear_noname(self):
        """把游戏名称表为空的道具数量清零，消除背包里的空白条目"""
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        bad = [r for r in self.rows if not r.get('gname')]
        if not bad:
            return messagebox.showinfo("提示", "当前列表里没有无名道具。", parent=self)
        if not messagebox.askyesno(
                "确认", "把 %d 种无名道具的持有数量清零？\n"
                        "这样游戏背包里就不会再出现空白名字的条目。\n"
                        "（立即写入游戏内存，游戏内保存后才会写进存档）" % len(bad), parent=self):
            return
        ok, fail = self._bulk_set(bad, 0)
        self._set_status("清理无名道具：成功 %d，失败 %d" % (ok, fail))
        messagebox.showinfo("完成", "已清零 %d 种无名道具，失败 %d 个。" % (ok, fail), parent=self)

    def _game_sel_row(self):
        sel = self.gtv.selection()
        if not sel or sel[0] == "__empty__":
            return None
        return next((x for x in self.game_rows if "%X" % x['tail'] == sel[0]), None)

    def _on_game_select(self, _evt=None):
        """选中一行时，把输入框预填为当前值/当前人物名"""
        r = self._game_sel_row()
        if r is None:
            return
        cur = s32(r['val'])
        self.gval_var.set(HERO_CHOICES.get(cur, "") if r['tail'] in PARTY_TAILS else str(cur))

    def _apply_game(self, r, v):
        n = self._write_u32(r['addr'], v)
        if n is None:
            messagebox.showerror("失败", "写入失败，地址链可能已失效，请点「重新定位根指针」", parent=self)
            return False
        r['val'] = n
        self._refresh_game_tree()
        extra = ("  %s" % HERO_CHOICES.get(s32(n), "未知人物")
                 if r['tail'] in PARTY_TAILS else "")
        self._set_status("已写入「%s」= %d%s" % (r['name'], s32(n), extra))
        return True

    def cmd_game_pick(self):
        """队伍人物 / 军师：下拉选人"""
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        r = self._game_sel_row()
        if r is None:
            return messagebox.showwarning("提示", "请先选中一行", parent=self)
        if r['tail'] not in PARTY_TAILS:
            return messagebox.showwarning("提示", "请先选中「队伍人物」或「目前軍師」那一行", parent=self)
        v = self._ask_choice(HERO_CHOICES, r['val'], "选择人物 · %s" % r['name'],
                             "选择人物（也可输入编号或姓名后回车）")
        if v is None:            # 取消选择，静默返回
            return
        self._apply_game(r, v)

    def cmd_game_set(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        r = self._game_sel_row()
        if r is None:
            return messagebox.showwarning("提示", "请先选中一行", parent=self)
        text = self.gval_var.get().strip()
        is_hero = r['tail'] in PARTY_TAILS
        if is_hero and not text:
            return self.cmd_game_pick()
        v = self._parse_val(text)
        if v is None and is_hero:
            v = next((k for k, name in HERO_CHOICES.items()
                      if text and (text == name or text in name)), None)
        if v is None:
            return messagebox.showwarning("提示", "请输入整数，或输入人物名称", parent=self)
        self._apply_game(r, v)

    def cmd_refresh(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        self._build_rows()
        self._refresh_items_tree()
        self._refresh_game_tree()
        self._load_hero()
        self._set_status("已刷新：%d 道具 / %d 游戏数据 / 武将 %s；若数值异常请点「重新定位根指针」" %
                         (len(self.rows), len(self.game_rows), HEROES.get(self.hero_id, '')))

    def _on_item_double(self, _evt=None):
        if self.g is None:
            return
        sel = [s for s in self.itv.selection() if "_" in s and s != "__empty__"]
        if not sel:
            return
        r = next((x for x in self.rows if "%X_%X" % (x['cat'], x['k']) == sel[0]), None)
        if r is None:
            return
        v = simpledialog.askinteger("修改数量", "%s 的持有数量：" % r['name'],
                                    initialvalue=s32(r['val']), minvalue=0,
                                    maxvalue=999999, parent=self)
        if v is None:
            return
        n = self._write_u32(r['addr'], v)
        if n is None:
            messagebox.showerror("失败", "写入失败", parent=self)
            return
        r['val'] = n
        self._refresh_items_tree()
        self._set_status("已写入「%s」= %d" % (r['name'], v))

    def _on_game_double(self, _evt=None):
        if self.g is None:
            return
        sel = self.gtv.selection()
        if not sel or sel[0] == "__empty__":
            return
        r = next((x for x in self.game_rows if "%X" % x['tail'] == sel[0]), None)
        if r is None:
            return
        if r['tail'] in PARTY_TAILS:
            v = self._ask_choice(HERO_CHOICES, r['val'], "选择人物 · %s" % r['name'],
                                 "选择人物（也可输入编号或姓名后回车）")
            if v is None:        # 取消选择，静默返回
                return
        else:
            v = simpledialog.askinteger("修改数值", "%s：" % r['name'],
                                        initialvalue=s32(r['val']), parent=self)
            if v is None:
                return
        self._apply_game(r, v)

    # ---------------- 自定义地址 ----------------
    def _show_addr(self, addr, label):
        if addr is None:
            self.r_info.config(text="地址链无效：" + label)
            self.r_hex.delete("1.0", "end")
            return
        v = self.g.read_u32(addr) if self.g else None
        self.r_addr.set("%X" % addr)
        self.r_info.config(text="%s\n地址 0x%X  |  当前 u32 = %s (0x%08X)  |  有符号 %s" % (
            label, addr, v if v is not None else "-", v or 0, s32(v)))
        self.r_hex.delete("1.0", "end")
        if self.g:
            d = self.g.read(addr - 32, 96)
            if d:
                for i in range(0, 96, 16):
                    u = struct.unpack_from('<4I', d, i)
                    self.r_hex.insert("end", "%s  %s\n" % (
                        ("0x%X" % (addr - 32 + i)).ljust(12),
                        "  ".join("%10d / 0x%08X" % (x, x) for x in u)))

    def cmd_raw_resolve(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        try:
            cat = int(self.r_cat.get().strip(), 16)
            k = int(self.r_k.get().strip(), 16)
            tail = int(self.r_tail.get().strip(), 16)
        except ValueError:
            return messagebox.showwarning("提示", "cat / k / tail 需为十六进制数", parent=self)
        a = self.g.resolve(cat, k, tail)
        self._show_addr(a, "链 [[root+0x%X]+0x%X]+0x%X" % (cat, k, tail))
        self._set_status("解析完成：%s" % (hex(a) if a else "地址链无效"))

    def cmd_raw_read(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        try:
            a = int(self.r_addr.get().strip(), 16)
        except ValueError:
            return messagebox.showwarning("提示", "地址需为十六进制数", parent=self)
        self._show_addr(a, "绝对地址")
        self._set_status("读取 0x%X 完成" % a)

    def cmd_raw_write(self):
        if self.g is None:
            return messagebox.showwarning("提示", "请先连接游戏", parent=self)
        try:
            a = int(self.r_addr.get().strip(), 16)
        except ValueError:
            return messagebox.showwarning("提示", "地址需为十六进制数", parent=self)
        v = self._parse_val(self.r_val.get())
        if v is None:
            return messagebox.showwarning("提示", "请输入整数新值", parent=self)
        n = self._write_u32(a, v)
        if n is None:
            messagebox.showerror("失败", "写入失败：地址不可写或无效", parent=self)
            return
        self._show_addr(a, "绝对地址（刚写入 %d）" % v)
        self._set_status("写入 0x%X = %d，回读 %d / 0x%08X" % (a, v, n, n))


# 游戏数据里存放「人物编号」的项：队伍第 1~7 人 + 目前军师
PARTY_TAILS = {0x04, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C, 0x2C}

# 下拉候选：-1 表示空位，其余为 CT 脚本里的 138 名武将
HERO_CHOICES = {-1: "（空 / 无）"}
HERO_CHOICES.update({k: v for k, v in HEROES.items() if k < 0x80000000})
HERO_COUNT = len(HERO_CHOICES) - 1

GAME_NOTES = {
    0x00: "持有金币",
    0x04: "队伍第 1 人（人物编号，-1 为空）",
    0x08: "队伍第 2 人",
    0x0C: "队伍第 3 人",
    0x10: "队伍第 4 人",
    0x14: "队伍第 5 人",
    0x18: "队伍第 6 人",
    0x1C: "队伍第 7 人",
    0x20: "等级（由经验推算，建议改经验）",
    0x24: "经验值",
    0x2C: "目前军师（人物编号）",
    0x3C: "阵型（1~15，0 为默认）",
    0xC4: "杀毒计数器",
    0xC8: "烟遁计数器",
}


if __name__ == "__main__":
    MemEditor().mainloop()
