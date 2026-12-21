# YouTD 中文汉化计划 Next
CN YouTD, still Best YouTD!

### 简介
YouTD 地图的汉化工具链。它会解析地图里的 `war3map.j`（JASS 脚本）、`Units/` 下的 SLK / TXT 对象数据以及 `war3map.w3i` / `war3map.w3q` / `war3mapSkin.txt`，把所有会显示给玩家的文本抽取成 gettext `.po` 文件；翻译完成后把译文回写进地图文件，再打包成 `.w3x`。

### 环境准备

- Windows，Python 3.10+，项目由 [uv](https://docs.astral.sh/uv/) 管理。以下命令都在 `youtdcn2/` 目录下执行：
  ```powershell
  cd youtdcn2
  uv sync
  ```
- 首次使用要编译 JASS 语法（tree-sitter，需要 gcc），生成 `jass.dll`：
  ```powershell
  uv run python tools/build_grammar.py
  ```
  也可以用环境变量 `YTD_JASS_DLL` 指向一个现成的 `jass.dll`。
- 抽取 / 打包 `.w3x` 走 MPQMaster 自带的 32 位 `MpqLib.dll`，需要 64 位 Windows 下的 `C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe`（32 位系统用 `System32` 下的）和 .NET Framework 4。

### 汉化流程

1. **抽取地图**：把每张 `.w3x` 里汉化需要的 42 个文件抽到它旁边的同名目录，得到原版目录（这里是 `v1.2d/`）。`<maps_dir>` 是放原版 `.w3x` 的目录，目录本层的每张地图都会被抽取：
   ```powershell
   uv run python tools/mpqmaster/extract_map.py <maps_dir> [--out-dir <dir>] [--force]
   ```
2. **生成翻译文件**：`build_final_po(原版目录, 语料, 输出的 po)` 把原版目录里全部待译条目导出成一个逐条目的 po（`msgctxt` 是条目 id），并从语料里填译文：条目 id 和英文都一致的才填，其余 `msgstr` 留空。语料就是一份已有的翻译，有两种来法：
   - **完全重新汉化**：没有可复用的翻译，传一个空语料，得到的 `v1.2d_zh.po` 全部未翻译：
     ```python
     from youtdcn2.translate.core.po.io import save_po
     from youtdcn2.translate.pipeline.build_final_po import build_final_po

     save_po("empty_corpus.po", [])
     build_final_po("v1.2d", "empty_corpus.po", "v1.2d_zh.po")
     ```
     `empty_corpus.po` 是只有文件头、没有任何译文的 po，仅用来占位。
   - **迁移（可选）**：新版地图出来时，把上一版翻好的 po 当语料，没变的条目自动带上旧译文，只需要翻新增和改动的：
     ```python
     build_final_po("v1.2d", "v1.2b_zh.po", "v1.2d_zh.po")
     ```
   两种方式得到的 po 后续步骤完全一样。`build_final_po` 还会用语料里已翻译的物品名，自动拼出装备 tip 的稀有度后缀和商店购买条目（`购买 X`）。
3. **翻译 po**：用 Poedit 等工具翻译 `v1.2d_zh.po`。仓库里现有的翻译文件在 `translate_workspace/`：`merged_20261214.po` 就是 v1.2d 的翻译文件，`variant_patch.po` 是改版地图的补丁。
4. **检查 po**：`check_file` 列出问题，`fix_file` 自动修复可修的项（会先留一份 `.bak` 备份）：
   ```python
   from youtdcn2.translate.lint.api import check_file, fix_file

   check_file("v1.2d_zh.po")
   fix_file("v1.2d_zh.po")
   ```
5. **回写**：先把原版目录复制一份作为 `v1.2d_zh/`（`write_map` 改的是目录里的文件），再把译文写进去，最后和原版目录逐条回读校验：
   ```python
   from youtdcn2.translate.pipeline.write_map import check_map, write_map

   write_map("v1.2d_zh", "v1.2d_zh.po")
   check_map("v1.2d", "v1.2d_zh", "v1.2d_zh.po")
   ```
6. **打包**：用原版地图加上回写目录，打出汉化地图：
   ```powershell
   uv run python tools/mpqmaster/make_map.py v1.2d.w3x v1.2d_zh v1.2d_zh.w3x [--name "<map name>"] [--force]
   ```

同一份 po 要套到多张改版地图上时用 `tools/variant_patch`：`build` 对比每张改版地图生成一个只含冲突 / 未译条目的补丁 po，人工修订后由 `write` 合并回写（可选直接打包）。细节见 [tools/variant_patch/README.md](youtdcn2/tools/variant_patch/README.md)，抽取与打包见 [tools/mpqmaster/README.md](youtdcn2/tools/mpqmaster/README.md)。

### po 约定

- `msgctxt` 是条目 id，`msgid` 是英文，`msgstr` 是译文；只改 `msgstr`。
- id 的前缀标明文本来源：`jass/`（脚本）、`ui/w3i/`（地图名 / 作者 / 简介）、`ui/skin/`（皮肤及金钱、力量等界面 tooltip）、`slk/tower/`（塔）、`slk/<类别>/`（装备 / 油 / 消耗品 / 符文 / 建筑者 / 野怪 / buff 等）、`slk/upgrade/`（商店购买条目）。特定的长文本字段会按行拆成 `<id>/line/<n>`。
- 文本里的数字会抽成 `{0}`、`{1}` 占位符，译文保留占位符即可。
- 颜色码在 po 里写成 `<c:XXXXXXXX>` / `</c>`，回写时转回 `|cXXXXXXXX` / `|r`；无法解码的原始字节转义成 `<u:十六进制>`，原样保留。
- `msgstr` 以 `[TODO:...]` 开头表示待处理（译文冲突、数字对不上等）。还有 TODO 或未翻译的条目时回写会直接报错。
- 在条目注释里写 `# ignore` 可以让 lint 跳过该条。

### 汉化人员
- 雨天放晴
- tarmo (a.k.a 魔免教信者)
- 眼珠怪
- and more...

### 名人堂
- 1.01版本汉化： KeVin
- 1.04, 1.06版本汉化： yuguokksk
- 百度Youtd吧（QQ群）

### For non-Chinese translators

The toolchain is not tied to Chinese. It always starts from the English map and writes back whatever you put in `msgstr`, as UTF-8; there is no target-language setting. The `.po` files under `translate_workspace/` are the Chinese translation, so keep one `.po` per language and start your own from the English original (fresh flow in step 2 of 汉化流程 above). Two different translations for the same `msgctxt` in one `.po` count as a conflict, and the write-back refuses to run.

In a `.po` file `msgctxt` is the entry id and `msgid` the English text; change only `msgstr`. Numbers appear as `{0}` / `{1}` placeholders, color codes as `<c:XXXXXXXX>` / `</c>`, and any entry left empty or starting with `[TODO:` stops the write-back.

What is still Chinese-specific:

- Log and error messages, and the comments written into the `.po`, are in Chinese.
- A few strings are hard-coded. In the migration flow `build_final_po` auto-fills equipment tips with Chinese rarity names (普通 / 罕见 / 稀有 / 独特) and shop entries with 购买 ("Buy"), and the `tower.missing` / `tower.mismatch` lint rules expect that same prefix. Translate those entries by hand.
- The lint rules `text.normalize` and `text.initial_mismatch` assume Chinese punctuation and script, and `text.blacklist` only knows Chinese words, so expect false positives. Lint is advisory and never blocks the write-back; `todo.present` and `color.multiset_mismatch` are the rules that apply to every language.
- Whether your script shows up in game depends on the game's fonts, which this toolchain does not touch.

Everything else in this README is in Chinese. The snippets use example names for one map version (the folder `v1.2d/`, its translation file `v1.2d_zh.po`, the translated copy `v1.2d_zh/`), so swap in your own.
