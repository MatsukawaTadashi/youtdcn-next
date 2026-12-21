"""重新编译 JASS tree-sitter 语法为 jass.dll (需要 gcc)"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # tools/ytd_jass
SRC = ROOT / "vendor" / "tree-sitter-jass" / "src"
DLL = ROOT / "jass.dll"
REPO = "https://github.com/WarRaft/tree-sitter-jass.git"


def main():
    if not SRC.exists():
        print("vendor 中没有语法源码, 尝试 git clone...")
        if not shutil.which("git"):
            sys.exit("需要 git 来获取语法仓库")
        subprocess.run(["git", "clone", "--depth", "1", REPO,
                        str(ROOT / "vendor" / "tree-sitter-jass")], check=True)
    gcc = shutil.which("gcc")
    if not gcc:
        sys.exit("找不到 gcc (Windows 可用 TDM-GCC / MSYS2)")
    cmd = [gcc, "-shared", "-O2", "-I", str(SRC),
           str(SRC / "parser.c"), str(SRC / "scanner.c"), "-o", str(DLL)]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"完成: {DLL} ({DLL.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
