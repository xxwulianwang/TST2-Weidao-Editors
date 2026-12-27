# TST2-Weidao-Editors

《吞食天地2完全版 卫道篇 **V2.65b-20261226**》的**运行时内存编辑器**、**存档编辑器**与 **Cheat Engine 简体中文语言包**，附完整 Python 源码与打包配置。

> 内存编辑器对应游戏版本 **V2.65b**，地址链依据 `Weidao-V2.65b-20261226.CT`；游戏更新后主进程名为 **`Gamepro.exe`**（早期 V2.65b 为 `卫道篇.exe`，名称表也能自动识别）。
> 本仓库不含游戏本体或任何受版权保护的游戏文件；不含可执行程序，exe 仅放在 Releases 附件里。
>
> 本项目参考了 [Terence0816/TunShiTianDi2-Cheat-Tables](https://github.com/Terence0816/TunShiTianDi2-Cheat-Tables/releases) 的 Cheat Engine 表，详见文末「致谢与参考」。

## 下载

到 [Releases](https://github.com/xxwulianwang/TST2-Weidao-Editors/releases) 下载对应版本附件：

| 附件 | 发行版 | 说明 |
|---|---|---|
| `TST2-MemEditor-V2.65b-20261226.exe` | [v2.65b-20261226](https://github.com/xxwulianwang/TST2-Weidao-Editors/releases/tag/v2.65b-20261226) | V2.65b-20261226 内存编辑器，附着运行中的 `Gamepro.exe` |
| `CE-zh_CN-language-pack.zip` | [v2.65b-20261226](https://github.com/xxwulianwang/TST2-Weidao-Editors/releases/tag/v2.65b-20261226) | Cheat Engine 简体中文语言包（与游戏版本无关） |
| `TST2-SaveEditor-V2.41a.exe` | [v1.0.0「吞食天地2 卫道篇 V2.41a 编辑器」](https://github.com/xxwulianwang/TST2-Weidao-Editors/releases/tag/v1.0.0) | V2.41a 存档编辑器，离线编辑 `.sav` |
| `TST2-MemEditor-V2.41a.exe` | [v1.0.0「吞食天地2 卫道篇 V2.41a 编辑器」](https://github.com/xxwulianwang/TST2-Weidao-Editors/releases/tag/v1.0.0) | V2.41a 内存编辑器（旧 `卫道篇.exe`） |

exe 均为 PyInstaller onefile，**无需安装 Python**。旧版整合包 `TST2-Bianjiqi-v1.0.0.zip` 对应 V2.41a，请勿用于 V2.65b 的内存地址。

## 快速开始

### 内存编辑器（V2.65b）

1. 启动游戏并载入存档（进程名为 `Gamepro.exe`），再打开 `TST2-MemEditor-V2.65b-20261226.exe`，点击「连接游戏」。
2. 程序自动定位根指针与游戏内道具名称表，并默认勾选「连接时自动补名称表」，为 21 个空名槽补上简体道具名。
3. 四个标签页：
   - **道具数量**：493 项（CT 显式条目 + Lua 全量清单补全），支持分类筛选、名称搜索、双击改值、选中项设为/还原为 0、「全部设为 30」「只填有名称的道具为 30」「清理无名道具」。
   - **游戏数据**：14 项（金币、经验值、队伍人物、军师、阵型等），武将类字段提供 138 名下拉选择。
   - **武将属性**：138 名武将 × 82 个字段，按当前武将切换编辑。
   - **自定义地址**：按绝对地址读写任意 u32。
4. **改动只写入进程内存**，要在游戏里用「记录」保存才会固化到存档；重启游戏后名称表补丁会还原，重新连接编辑器即自动补全。

### 存档编辑器

1. 先备份游戏存档 `Save/savedata*.sav`。
2. 打开 exe，点「载入存档」选择 `.sav`。
3. 「武将属性」页可改兵力、策略点、智力、速度、武力、技能、经验与各装备槽；「道具/仓库」页可改道具持有数量。
4. 保存时自动生成 `.bak` 备份并做回读校验；也可用「另存为」输出新档。

> V2.65b 的存档结构尚未逐项复核，使用前务必备份存档。

### Cheat Engine 简体中文语言包

仓库 `CE_zh_CN_pack/` 内提供 `zh_CN` 与 `ch_cn` 两套目录（各含 9 个 `.po` 与 `name.txt`），以及一键安装脚本：

1. 双击 `安装简体中文语言包.bat`（会请求管理员权限），自动复制到 `C:\Program Files\Cheat Engine\languages`。
2. 简体中文 Windows 下直接启动 Cheat Engine 即可；也可显式指定 `--LANG zh_CN` 或 `--LANG ch_cn`。
3. 覆盖主程序、教程、LCL 控件串及 VersionCheck / Java / SaveSessions / monoscript / patchscan / pseudocodediagram 插件，共 4727 条（4186 条已译为中文）。

## 界面截图

内存编辑器主要页面（截图取自 V2.41a，界面布局与 V2.65b 一致）：

### 道具数量

![道具数量页](images/memeditor-items.png)

### 游戏数据

![游戏数据页](images/memeditor-game-data.png)

### 武将属性

![武将属性页](images/memeditor-heroes.png)

## 从源码运行 / 重新打包

需要 Python 3.13 + tkinter + PyInstaller 6.x，以及 `numpy`（部分分析脚本用）；Windows 安装的 3.13.2 自带 tkinter，部分精简版 Python 无 tkinter 会导致打包失败。

```bash
pip install pyinstaller numpy

cd SavEditor
python sav_editor.py
pyinstaller --noconfirm TST2_SaveEditor.spec

cd ../MemEditor
python mem_editor.py
pyinstaller --noconfirm TST2_MemEditor.spec
```

`TST2_MemEditor.spec` 的输出名已按游戏版本设为 `TST2-MemEditor-V2.65b-20261226`，重新打包后产物在 `MemEditor/dist/TST2-MemEditor-V2.65b-20261226.exe`。`.spec` 使用相对路径，在工程目录内执行即可。

数据相关脚本：`export_item_names.py`（从运行中的游戏导出名称表）、`gen_hero_data.py`（生成武将数据）、`gen_mem_data_v241.py`（V2.41a CT 生成示例，支持命令行传 CT 路径）。当前 `mem_data.py` 由 `Weidao-V2.65b-20261226.CT` 的显式 4 Bytes 条目（234 条）加上「★ 武器、防具、飾品、道具生成 ★」Lua 脚本中的全量道具清单（472 项）合并去重生成，共 509 条（14 游戏数据 + 495 道具条目；GUI 按槽位去重后 493 行）。

## 目录结构

```text
TST2-Weidao-Editors/
├─ MemEditor/        V2.65b 内存编辑器：GUI、Win32 内存读写、CT 条目/武将数据、名称表导出与补全、打包 spec
├─ SavEditor/        存档编辑器：GUI、武将/道具数据、存档道具扫描、WOLF 存档编解码、打包 spec
├─ CE_zh_CN_pack/    Cheat Engine 简体中文语言包（zh_CN / ch_cn / 生成工具 / 安装脚本）
├─ images/           README 界面截图
└─ tools/            辅助脚本：存档编解码、保存前后差分、道具 ID 映射、root 定位、数组探查
```

## 技术要点

- **运行时地址链（V2.65b）**：静态位置 `"WD265Base"+010F39D4` 存 root；道具数量 `[[[module+010F39D4]+cat]+k]+0`，`cat=0x204` 游戏数据 / `0x258` 普通道具 / `0x2AC` 武器防具饰品 / `0x300` 防具书籍坐骑，步长 `STEP=0x24`，`k=索引×0x24`；武将属性 `[[root+0xC]+heroID*0x24]+off`。
- **游戏内名称表**：0x18 步长的 32 位 `std::string` 数组（简体中文）。`gid = GID_BASE[cat] + k/0x24`，三个分类基数 196 / 296 / 396。已验证两版位置：
  - `Gamepro.exe`（新版）：基址 `0x2B75E3E0`，名称槽 = `gid + 196`；
  - `卫道篇.exe`（早期 V2.65b）：基址 `0x37E5E000`，名称槽 = `gid`。
  - 空槽可写 24 字节（`UTF-8 名 ≤15B` + 补零至 16B + `<II` size/cap=`0x0F`）完成 SSO 补名；补丁只在进程内存生效，且不新增游戏道具条目。
- **存档格式（存档编辑器）**：WOLF RPG Editor Mode 0x03 —— 块交换 + MT19937 128 字节密钥流（自 0x14 起）+ LZ4 block + sum8 + 16 位 checksum + payload 首尾 `0x19`。`wolf_save_codec.py` 提供 `decrypt` / `pack_save`，可字节级精确回写。
- **人物记录**：步长 519 字节；装备槽实测 `+0x5C` 武器、`+0x60` 头盔、`+0x64` 铠甲、`+0x68` 盾牌、`+0x6C/0x70` 饰品、`+0x12C` 坐骑、`+0x138` 书籍。
- **存档内道具数量**：条目 `[道具ID][标志0/1][数量][...x3][MAGIC 0x0E160501]`，数量字段在 ID 偏移 +8。

## 致谢与参考

- 内存地址、道具与武将条目、字段描述名等资料，参考了 [Terence0816/TunShiTianDi2-Cheat-Tables](https://github.com/Terence0816/TunShiTianDi2-Cheat-Tables/releases) 的 **v1.0.0** 发行版，主要基于 `Weidao-V2.65b-20261226.CT` 与 `Weidao-V2.41a-20260912.CT`（早期分析也参考过 `Weidao-V2.35-20260725.CT`），并结合实机内存与存档验证整理而成。感谢原作者 Terence0816 公开分享这些 Cheat Engine 表。
- CE 简体中文语言包以 Cheat Engine 官方英文 `.po` 模板为基础翻译整理，翻译脚本保存在 `CE_zh_CN_pack/tools/`，便于后续校订重跑。

本仓库仅包含独立编写的 Python 工具、语言包与源码，不分发原 CT 表、修改器或游戏本体；相关版权归各自作者所有。

## 已知限制与注意事项

- 有 21 个 ID 在 V2.65b 有效道具清单之外（CT 表有描述名、游戏名称表为空），补名称表**不会**让它们出现在背包；背包里成片的空白「: 30」多为打开菜单时生成的旧绘制文本缓存重影，重新打开道具菜单或重读档即消失。名称表在进程内存，重启游戏后需重新连接编辑器自动补全；存档只存数量、不存名称。
- 磁盘上的 `Data/BasicData/<sha256>` 为 WOLF Pro V3.5 加密数据（AES-128-CTR + SHA-512 派生密钥 + xorshift32 混淆），直接改文件需完整复现加解密并重建哈希，故采用运行时注入这一等价且可逆的方式。
- 存档编辑器针对 V2.41a 存档格式验证，V2.65b 改动前务必先备份并回读校验；任务道具、剧情旗标与超出正常范围的数值可能破坏游戏进度。
- 系统 DPI 非 100% 时，合成点击需要 DPI awareness，工具已内置；WOLF 使用 DirectInput，自动化操作需硬件扫描码。
- 仅供单机游戏研究与个人使用，请勿用于在线或竞技环境。
