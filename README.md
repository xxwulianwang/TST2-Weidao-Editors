# TST2-Weidao-Editors

《吞食天地2完全版 卫道篇 V2.41a》的**存档编辑器**与**运行时内存编辑器**，附完整 Python 源码。

> 仅适用于 32 位进程 `卫道篇.exe` 的 **V2.41a** 版本；V2.35 Cheat Engine 表的静态基址不适用。
> 本仓库不含游戏本体、`Game.exe` 或任何受版权保护的游戏文件；不含可执行程序，exe 只放在 Releases 附件里。
>
> 本项目参考了 [Terence0816/TunShiTianDi2-Cheat-Tables](https://github.com/Terence0816/TunShiTianDi2-Cheat-Tables/releases) 的 Cheat Engine 表，详见文末「致谢与参考」。

## 下载

到 [Releases](https://github.com/xxwulianwang/TST2-Weidao-Editors/releases) 下载：

| 附件 | 说明 |
|---|---|
| `TST2-SaveEditor.exe` | 存档编辑器，离线编辑 `.sav` |
| `TST2-MemEditor.exe` | 内存编辑器，附着运行中的游戏 |

两个 exe 均为 PyInstaller onefile，**无需安装 Python**。若拿到的是整合压缩包 `TST2-Bianjiqi-v1.0.0.zip`，里面是拼音文件名 `TST2-CundangBianjiqi.exe`（存档）与 `TST2-NeicunBianjiqi.exe`（内存），另附本说明。

## 快速开始

### 存档编辑器
1. 先备份游戏存档 `Save/savedata*.sav`。
2. 打开 exe，点「载入存档」选择 `.sav`。
3. 「武将属性」页可改兵力、策略点、智力、速度、武力、技能、经验与各装备槽；「道具/仓库」页可改道具持有数量。
4. 保存时自动生成 `.bak` 备份并做回读校验；也可用「另存为」输出新档。

### 内存编辑器
1. 启动游戏并载入存档，再打开 exe 点「连接游戏」（自动定位数据指针，默认自动补全道具名称表）。
2. 四个标签页：道具数量（263 项）、游戏数据（12 项）、武将属性（87 名 × 21 字段）、自定义地址。
3. 双击列表项即可改数值；顶栏可「全部设为 30」「只填有名称的道具为 30」「清理无名道具」。
4. **改动只写入进程内存**，要在游戏里用「记录」保存才会固化到存档。

## 界面截图

内存编辑器主要页面：

### 道具数量

![道具数量页](images/memeditor-items.png)

### 游戏数据

![游戏数据页](images/memeditor-game-data.png)

### 武将属性

![武将属性页](images/memeditor-heroes.png)

## 从源码运行 / 重新打包

需要 Python 3.13 + tkinter + PyInstaller 6.x（Windows 安装的 3.13.2 自带 tkinter；部分精简版 Python 无 tkinter，会导致打包失败）。

```bash
pip install pyinstaller

cd SavEditor
python sav_editor.py
pyinstaller --noconfirm TST2_SaveEditor.spec

cd ../MemEditor
python mem_editor.py
pyinstaller --noconfirm TST2_MemEditor.spec
```

`.spec` 已改为相对路径，在工程目录内执行即可。数据再生成脚本：`gen_game_data.py`（V2.35.CT → game_data.py）、`gen_hero_data.py`、`gen_mem_data_v241.py`（V2.41a CT + game_item_names.json → mem_data.py）、`export_item_names.py`（游戏内名称表 → JSON），均支持命令行参数传 CT 表路径。

## 目录结构

```text
TST2-Weidao-Editors/
├─ SavEditor/   存档编辑器：GUI、武将/道具数据、存档道具扫描、WOLF 存档编解码、打包 spec
├─ MemEditor/   内存编辑器：GUI、Win32 内存读写、CT 条目/武将数据、名称表导出与补全、打包 spec
├─ images/      README 界面截图
└─ tools/       辅助脚本：存档编解码、保存前后差分、道具 ID 映射、root 定位、数组探查
```

## 技术要点

- **存档格式**：WOLF RPG Editor Mode 0x03 —— 块交换 + MT19937 128 字节密钥流（自 0x14 起）+ LZ4 block + sum8 + 16 位 checksum + payload 首尾 `0x19`。`wolf_save_codec.py` 提供 `decrypt` / `pack_save`，可字节级精确回写。
- **人物记录**：步长 519 字节；装备槽实测 `+0x5C` 武器、`+0x60` 头盔、`+0x64` 铠甲、`+0x68` 盾牌、`+0x6C/0x70` 饰品、`+0x12C` 坐骑、`+0x138` 书籍。
- **存档内道具数量**：条目 `[道具ID][标志0/1][数量][...x3][MAGIC 0x0E160501]`，数量字段在 ID 偏移 +8。
- **运行时地址链**：V2.41a 官方表静态地址 `Game.exe+010F39D4` 存 root；道具数量 `[[root+cat]+k]+0`，`cat=0x204` 游戏数据 / `0x258` 普通道具 / `0x2AC` 武器防具饰品 / `0x300` 防具书籍坐骑，`k = 索引 × 0x24`；武将属性 `[[root+0xC]+heroID*0x24]+off`。
- **游戏内名称表**：0x18 步长的 32 位 `std::string` 数组（简体中文），`gid = GID_BASE[cat] + k/0x24`，三个分类基数 196 / 296 / 396；空槽可写 24 字节（UTF-8 名 ≤15B + 补零到 16B + `<II` size/cap=0x0F）补名。

## 致谢与参考

本项目的内存地址、道具与武将条目、字段描述名等资料，参考了 [Terence0816/TunShiTianDi2-Cheat-Tables](https://github.com/Terence0816/TunShiTianDi2-Cheat-Tables/releases) 的 **v1.0.0** 发行版，主要基于其中的 `Weidao-V2.41a-20260912.CT`（早期分析也曾参考 `Weidao-V2.35-20260725.CT`），并结合实机内存与存档验证整理而成。感谢原作者 Terence0816 公开分享这些 Cheat Engine 表。

本仓库仅包含独立编写的 Python 工具与源码，不分发原 CT 表、修改器或游戏本体；相关版权归各自作者所有。

## 已知限制与注意事项

- 有 21 个 ID 在 V2.41a 有效道具清单之外（CT 表有描述名、游戏 DB 未定义），补名称表**不会**让它们出现在背包；背包里成片的空白「: 30」多为旧菜单文本缓存重影，重新打开道具菜单或重读档即消失。
- 名称表补丁只在进程内存生效，重启游戏后需重新连接内存编辑器自动补全；存档只存数量、不存名称。
- 系统 DPI 非 100% 时，合成点击需要 DPI awareness，工具已内置；WOLF 使用 DirectInput，自动化操作需硬件扫描码。
- 修改前务必备份存档；任务道具、剧情旗标与超出正常范围的数值可能破坏游戏进度。
- 仅供单机游戏研究与个人使用，请勿用于在线或竞技环境。
