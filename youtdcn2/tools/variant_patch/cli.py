import argparse
from pathlib import Path

from loguru import logger

from variant_patch.pipeline import build_patch, write_variants

PATCH_NAME = "variant_patch.po"


def default_patch(base_po: str) -> Path:
    return Path(base_po).resolve().parent / PATCH_NAME


def run_build(args: argparse.Namespace) -> None:
    out = Path(args.out_patch_po) if args.out_patch_po else default_patch(args.base_po)
    build_patch(Path(args.maps_root), Path(args.base_po), out)


def run_write(args: argparse.Namespace) -> None:
    patch = Path(args.patch_po) if args.patch_po else default_patch(args.base_po)
    write_variants(Path(args.maps_root), Path(args.out_root), Path(args.base_po), patch,
                   args.suffix, args.w3x)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="variant_patch", description="改版地图的 po 补丁生成与回写")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="对比改版地图与原始 po, 生成一个补丁 po")
    build.add_argument("base_po")
    build.add_argument("maps_root", help="其下每个一级子文件夹是一个地图目录")
    build.add_argument("out_patch_po", nargs="?", help=f"补丁 po, 默认原始 po 同目录下的 {PATCH_NAME}")
    build.set_defaults(run=run_build)
    write = sub.add_parser("write", help="原始 po 加补丁 po, 回写到每个改版的输出目录")
    write.add_argument("base_po")
    write.add_argument("maps_root", help="其下每个一级子文件夹是一个地图目录")
    write.add_argument("patch_po", nargs="?", help=f"补丁 po, 默认原始 po 同目录下的 {PATCH_NAME}")
    write.add_argument("--out-root", required=True, help="输出根目录, 每个子文件夹对应一个同名输出目录")
    write.add_argument("--suffix", default="", help="输出目录名后缀")
    write.add_argument("--w3x", action="store_true",
                       help="回写后打包成 w3x: 用地图文件夹里同名的 .w3x, 输出到输出目录旁")
    write.set_defaults(run=run_write)
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except Exception as exc:
        logger.error(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
