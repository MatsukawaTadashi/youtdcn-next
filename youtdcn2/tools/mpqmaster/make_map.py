import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path

from loguru import logger

HEADER_SIZE = 0x200
NAME_OFFSET = 8
MAX_NAME_BYTES = HEADER_SIZE - NAME_OFFSET - 1 - 8

SCRIPT_DIR = Path(__file__).resolve().parent
MPQ_PS1 = SCRIPT_DIR / "mpq.ps1"
MPQLIB = SCRIPT_DIR / "MpqLib.dll"


def find_powershell32() -> Path:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    candidates = [
        Path(root) / "SysWOW64" / "WindowsPowerShell" / "v1.0" / "powershell.exe",
        Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeError(
        "32-bit PowerShell not found: need "
        "SysWOW64\\WindowsPowerShell\\v1.0\\powershell.exe on 64-bit Windows "
        "or System32\\WindowsPowerShell\\v1.0\\powershell.exe on 32-bit Windows"
    )


def run_mpq(command: str, *args: str) -> subprocess.CompletedProcess[str]:
    if not MPQ_PS1.is_file():
        raise RuntimeError(f"mpq.ps1 not found: {MPQ_PS1}")
    if not MPQLIB.is_file():
        raise RuntimeError(f"MpqLib.dll not found: {MPQLIB}")
    powershell = find_powershell32()
    cmd = [
        str(powershell),
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-File", str(MPQ_PS1),
        command,
        *map(str, args),
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        errors="replace",
        creationflags=creationflags,
    )


def set_map_name(map_path: Path, name: str) -> None:
    with map_path.open("r+b") as stream:
        header = bytearray(stream.read(HEADER_SIZE))
        stream.seek(HEADER_SIZE)
        mpq_magic = stream.read(4)
        if len(header) != HEADER_SIZE:
            raise ValueError(f"map is shorter than {HEADER_SIZE} bytes: {map_path}")
        if header[:4] != b"HM3W":
            raise ValueError(f"not a W3X HM3W map: {map_path}")
        if mpq_magic not in (b"MPQ\x1a", b"MPQ\x1b"):
            raise ValueError(f"MPQ header not found at 0x{HEADER_SIZE:X}: {map_path}")
        name_end = header.find(b"\x00", NAME_OFFSET)
        if name_end < 0:
            raise ValueError(f"unterminated W3X map name: {map_path}")
        if name_end + 9 > HEADER_SIZE:
            raise ValueError(f"invalid W3X header layout: {map_path}")
        if any(header[name_end + 9:]):
            raise ValueError(f"W3X header padding is not zero: {map_path}")

        encoded = name.encode("utf-8")
        if b"\x00" in encoded:
            raise ValueError("map name must not contain NUL")
        if len(encoded) > MAX_NAME_BYTES:
            raise ValueError(
                f"map name is too long: {len(encoded)} > {MAX_NAME_BYTES} UTF-8 bytes"
            )

        new_header = bytearray()
        new_header += b"HM3W"
        new_header += header[4:8]
        new_header += encoded
        new_header += b"\x00"
        new_header += header[name_end + 1:name_end + 9]
        new_header += b"\x00" * (HEADER_SIZE - len(new_header))
        if len(new_header) != HEADER_SIZE:
            raise ValueError(f"rebuilt W3X header has wrong size: {len(new_header)}")
        stream.seek(0)
        stream.write(new_header)


def build_map(
    origin: str | os.PathLike[str],
    written_back_dir: str | os.PathLike[str],
    output: str | os.PathLike[str],
    *,
    force: bool,
    map_name: str | None,
) -> Path:
    origin_path = Path(origin).resolve()
    docs_dir = Path(written_back_dir).resolve()
    output_path = Path(output).resolve()

    if not origin_path.is_file():
        raise FileNotFoundError(f"origin map not found: {origin_path}")
    if not docs_dir.is_dir():
        raise NotADirectoryError(f"written-back directory not found: {docs_dir}")
    if output_path == origin_path:
        raise ValueError("output must be different from the origin map")
    try:
        output_path.relative_to(docs_dir)
    except ValueError:
        pass
    else:
        raise ValueError("output must not be inside the written-back directory")
    if output_path.exists() and not force:
        raise FileExistsError(f"output already exists (use --force): {output_path}")
    if not any(p.is_file() for p in docs_dir.rglob("*")):
        raise RuntimeError(f"written-back directory has no files: {docs_dir}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origin_path, output_path)
    logger.info(f"copied origin: {origin_path}")
    logger.info(f"output: {output_path}")

    result = run_mpq("sync", str(output_path), str(docs_dir))
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if stdout:
        logger.info(stdout)
    if stderr:
        logger.error(stderr)
    if result.returncode != 0:
        raise RuntimeError(f"mpq.ps1 sync failed with exit code {result.returncode}")

    match = re.search(r"updated (\d+) file\(s\)", stdout)
    updated = int(match.group(1)) if match else 0
    if "archive is up to date" in stdout:
        updated = 0
    logger.info(f"injected {updated} changed file(s)")

    again = run_mpq("sync", str(output_path), str(docs_dir))
    again_out = (again.stdout or "").strip()
    if again.returncode != 0 or "archive is up to date" not in again_out:
        detail = (again_out + "\n" + (again.stderr or "")).strip()
        raise RuntimeError(f"verification failed: {detail}")
    logger.info("verified: archive is up to date")

    if map_name is not None:
        set_map_name(output_path, map_name)
        logger.info(f"map name: {map_name}")

    logger.info(f"done: {output_path} ({output_path.stat().st_size} bytes)")
    return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("origin")
    parser.add_argument("written_back_dir")
    parser.add_argument("output")
    parser.add_argument("--name")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        build_map(
            args.origin,
            args.written_back_dir,
            args.output,
            force=args.force,
            map_name=args.name,
        )
    except Exception as exc:
        logger.error(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
