# MPQMaster 抽取 / 打包

## 抽取

输入：一个目录本层的所有原始 `.w3x`（不递归，按版本分子目录时每个版本目录各跑一次）。

输出：每张地图旁边一个同名目录，里面是汉化流程需要的固定 42 个文件，清单见 `extract_map.py` 的 `FILES`。

## 打包

输入：一张原始 `.w3x` + 一个已经写回好的目录。

输出：一张新的 `.w3x`。

PO → 写回目录属于其它流程；这个工具只负责打包。

## 文件

| 文件 | 作用 |
| --- | --- |
| `MpqLib.dll` | MPQMaster 1.3.1 build 42 自带的 32 位库 |
| `mpq.ps1` | 用 32 位 PowerShell 调 DLL，实现 `sync`（写回）与 `extract`（抽取） |
| `extract_map.py` | 抽取入口：遍历目录下所有地图，把固定文件抽到地图旁边的同名目录 |
| `make_map.py` | 打包入口：复制原图、同步写回目录、可选改地图名 |

## 要求

- 64 位 Windows 上的 `C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe`，或 32 位 Windows 上的 `System32` 版本；
- .NET Framework 4（Windows 7 及以上自带）；
- 不需要 32 位 Python，也不需要编译 exe。

## 用法：抽取

```powershell
cd D:\source\youtdcn_next\youtdcn2

uv run python tools/mpqmaster/extract_map.py `
  D:\source\youtdcn_next\origin_maps\v1.2d `
  [--out-dir <dir>] [--force]
```

- 只查找目录本层的 `.w3x`，每张地图抽到它旁边的同名目录（`X.w3x` → `X\`）。
- 指定 `--out-dir` 时全部抽到该目录下的 `X\`。
- 目标目录已存在时报错，加 `--force` 才覆盖同名文件；目录里的其它文件不动。
- 地图里缺少清单中的任何一个文件时报错，写盘之前先检查。

## 用法：打包

```powershell
cd D:\source\youtdcn_next\youtdcn2

uv run python tools/mpqmaster/make_map.py `
  <origin.w3x> <written-back-dir> <output.w3x> `
  [--name "<地图名>"] [--force]
```

- 三个位置参数都必填。
- 输出不能等于原地图，也不能放在写回目录里面。
- 已存在输出时加 `--force`。
- 只写入内容有变化的文件；写完会再同步一次，确认 `archive is up to date`。

## 可选：修改地图名

`--name` 改写 W3X 开头的 512 字节 `HM3W` header。结构已确认：

```text
0x000  "HM3W"
0x004  unknown           4 字节，原样保留
0x008  map name          以 0x00 结尾，UTF-8
之后   map flags         4 字节，原样保留
之后   max players       4 字节，原样保留
之后   0x00 padding      一直填充到 0x200
0x200  MPQ 头            "MPQ\x1A"
```

脚本只重写 name，保留 flags、players 和 512 字节 header 长度；padding 必须原本全为 0，否则报错。name 最多 495 个 UTF-8 字节。

```powershell
uv run python tools/mpqmaster/make_map.py `
  D:\source\youtdcn_next\origin_maps\YouTD_W3_v1.2d_ashenvale.w3x `
  D:\source\youtdcn_next\out\translate\120d-zh17 `
  D:\source\youtdcn_next\out\translate\120d-zh18.w3x `
  --name "YouTD W3 v1.2d |cff0bab00Ashenvale|r 中文版" `
  --force
```
