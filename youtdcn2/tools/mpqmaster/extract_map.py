import argparse
import os
from pathlib import Path

from loguru import logger

from make_map import run_mpq

MAP_SUFFIX = ".w3x"

FILES = (
    "war3map.w3i",
    "war3map.w3q",
    "war3mapSkin.txt",
    r"scripts\war3map.j",
    r"Units\AbilityBuffData.slk",
    r"Units\AbilityData.slk",
    r"Units\CampaignAbilityFunc.txt",
    r"Units\CampaignAbilityStrings.txt",
    r"Units\CampaignUnitFunc.txt",
    r"Units\CampaignUnitStrings.txt",
    r"Units\CommonAbilityFunc.txt",
    r"Units\CommonAbilityStrings.txt",
    r"Units\HumanAbilityFunc.txt",
    r"Units\HumanAbilityStrings.txt",
    r"Units\HumanUnitFunc.txt",
    r"Units\HumanUnitStrings.txt",
    r"Units\ItemAbilityFunc.txt",
    r"Units\ItemAbilityStrings.txt",
    r"Units\ItemData.slk",
    r"Units\ItemFunc.txt",
    r"Units\ItemStrings.txt",
    r"Units\NeutralAbilityFunc.txt",
    r"Units\NeutralAbilityStrings.txt",
    r"Units\NeutralUnitFunc.txt",
    r"Units\NeutralUnitStrings.txt",
    r"Units\NightElfAbilityFunc.txt",
    r"Units\NightElfAbilityStrings.txt",
    r"Units\NightElfUnitFunc.txt",
    r"Units\NightElfUnitStrings.txt",
    r"Units\OrcAbilityFunc.txt",
    r"Units\OrcAbilityStrings.txt",
    r"Units\OrcUnitFunc.txt",
    r"Units\OrcUnitStrings.txt",
    r"Units\UndeadAbilityFunc.txt",
    r"Units\UndeadAbilityStrings.txt",
    r"Units\UndeadUnitFunc.txt",
    r"Units\UndeadUnitStrings.txt",
    r"Units\UnitAbilities.slk",
    r"Units\UnitBalance.slk",
    r"Units\UnitData.slk",
    r"Units\UnitUI.slk",
    r"Units\UnitWeapons.slk",
)


def find_maps(maps_dir: Path) -> list[Path]:
    maps = sorted(
        p for p in maps_dir.iterdir()
        if p.is_file() and p.suffix.lower() == MAP_SUFFIX
    )
    if not maps:
        raise FileNotFoundError(f"no {MAP_SUFFIX} maps found in: {maps_dir}")
    return maps


def extract_map(map_path: Path, out_dir: Path) -> None:
    result = run_mpq("extract", str(map_path), str(out_dir), *FILES)
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if stdout:
        logger.info(stdout)
    if stderr:
        logger.error(stderr)
    if result.returncode != 0:
        raise RuntimeError(f"mpq.ps1 extract failed with exit code {result.returncode}")
    missing = [name for name in FILES if not (out_dir / name).is_file()]
    if missing:
        raise RuntimeError(f"file(s) not extracted: {', '.join(missing)}")


def extract_all(
    maps_dir: str | os.PathLike[str],
    out_dir: str | os.PathLike[str] | None = None,
    *,
    force: bool = False,
) -> list[Path]:
    maps_path = Path(maps_dir).resolve()
    if not maps_path.is_dir():
        raise NotADirectoryError(f"maps directory not found: {maps_path}")
    out_path = maps_path if out_dir is None else Path(out_dir).resolve()

    jobs: list[tuple[Path, Path]] = []
    for map_path in find_maps(maps_path):
        target = out_path / map_path.stem
        if target.exists():
            if not force:
                raise FileExistsError(f"output directory already exists (use --force): {target}")
            if not target.is_dir():
                raise NotADirectoryError(f"output path exists and is not a directory: {target}")
        jobs.append((map_path, target))

    done: list[Path] = []
    for map_path, target in jobs:
        extract_map(map_path, target)
        logger.info(f"{map_path.name}: extracted {len(FILES)} file(s) -> {target}")
        done.append(target)
    logger.info(f"done: {len(done)} map(s)")
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("maps_dir")
    parser.add_argument("--out-dir")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        extract_all(args.maps_dir, args.out_dir, force=args.force)
    except Exception as exc:
        logger.error(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
