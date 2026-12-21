param(
    [Parameter(Position=0)][string]$Command,
    [Parameter(Position=1)][string]$Archive,
    [Parameter(Position=2)][string]$Directory,
    [Parameter(ValueFromRemainingArguments)][string[]]$Names
)

$ErrorActionPreference = 'Stop'

$MpqAddFlags = [uint32]2147484160
$MpqCompression = [uint32]8

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$dllPath = Join-Path $scriptDir 'MpqLib.dll'
if (-not (Test-Path -LiteralPath $dllPath)) {
    Write-Error "MpqLib.dll not found next to mpq.ps1: $dllPath"
    exit 1
}
$dllLiteral = $dllPath.Replace('\', '\\')

$source = @"
using System;
using System.Runtime.InteropServices;

public static class MpqNative
{
    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall, CharSet = CharSet.Ansi)]
    public static extern bool A3(string filename, int priority, uint flags, out IntPtr hOut, int skipListfile);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall)]
    public static extern bool A4(IntPtr hArchive);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall)]
    public static extern bool A5(IntPtr hArchive, IntPtr name, uint scope, out IntPtr hFile);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall)]
    public static extern bool A6(IntPtr hFile);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall)]
    public static extern uint A8(IntPtr hFile, out uint sizeHigh);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall)]
    public static extern bool B1(IntPtr hFile, IntPtr buffer, uint toRead, out uint bytesRead, IntPtr overlapped);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall, CharSet = CharSet.Ansi)]
    public static extern IntPtr B4(string filename, uint mode, uint blockSize, out IntPtr hOut, uint hashExp, uint skipListfile);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall, CharSet = CharSet.Ansi)]
    public static extern bool B6(IntPtr hArchive, string localPath, string archiveName, uint flags, uint compression, IntPtr outHandle);

    [DllImport("$dllLiteral", CallingConvention = CallingConvention.StdCall, CharSet = CharSet.Ansi)]
    public static extern bool C1(IntPtr hArchive, string name);

    public static bool BytesEqual(byte[] a, byte[] b)
    {
        if (a == null || b == null || a.Length != b.Length) return false;
        for (int i = 0; i < a.Length; i++)
            if (a[i] != b[i]) return false;
        return true;
    }
}
"@

Add-Type -TypeDefinition $source -Language CSharp

function Open-Archive([string]$Path) {
    $h = [IntPtr]::Zero
    if (-not [MpqNative]::A3($Path, 0, 0, [ref]$h, 1) -or $h -eq [IntPtr]::Zero) {
        throw "open archive failed: $Path"
    }
    return $h
}

function Open-Update([string]$Path) {
    $h = [IntPtr]::Zero
    $r = [MpqNative]::B4($Path, 4, 4096, [ref]$h, 15, 1)
    if ($r -eq [IntPtr]::Zero -or $h -eq [IntPtr]::Zero) {
        throw "open archive for update failed: $Path"
    }
    return $h
}

function Read-ArchiveFile([IntPtr]$Archive, [string]$Name) {
    $namePtr = [Runtime.InteropServices.Marshal]::StringToHGlobalAnsi($Name)
    $f = [IntPtr]::Zero
    try {
        if (-not [MpqNative]::A5($Archive, $namePtr, 0, [ref]$f) -or $f -eq [IntPtr]::Zero) {
            throw "open file failed: $Name"
        }
    } finally {
        [Runtime.InteropServices.Marshal]::FreeHGlobal($namePtr)
    }
    try {
        $high = [uint32]0
        $low = [MpqNative]::A8($f, [ref]$high)
        if ($low -eq [uint32]::MaxValue -and $high -eq [uint32]::MaxValue) {
            throw "get file size failed: $Name"
        }
        $size = ([int64]$high -shl 32) -bor [int64]$low
        if ($size -gt [int]::MaxValue) {
            throw "file too large: $Name"
        }
        $buffer = [Runtime.InteropServices.Marshal]::AllocHGlobal([int]$size)
        try {
            $offset = 0
            while ($offset -lt $size) {
                $got = [uint32]0
                $ptr = [IntPtr]::Add($buffer, [int]$offset)
                if (-not [MpqNative]::B1($f, $ptr, [uint32]($size - $offset), [ref]$got, [IntPtr]::Zero) -or $got -eq 0) {
                    throw "read file failed: $Name"
                }
                $offset += [int64]$got
            }
            $data = New-Object byte[] ([int]$size)
            [Runtime.InteropServices.Marshal]::Copy($buffer, $data, 0, [int]$size)
            Write-Output -NoEnumerate $data
            return
        } finally {
            [Runtime.InteropServices.Marshal]::FreeHGlobal($buffer)
        }
    } finally {
        [void][MpqNative]::A6($f)
    }
}

function Get-RelativeFiles([string]$Directory) {
    $root = (Resolve-Path -LiteralPath $Directory).Path.TrimEnd('\', '/')
    Get-ChildItem -LiteralPath $root -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length).TrimStart('\', '/').Replace('/', '\')
        [pscustomobject]@{ Local = $_.FullName; Name = $rel }
    }
}

function Add-One([IntPtr]$Archive, [string]$Local, [string]$Name) {
    if (-not [MpqNative]::B6($Archive, $Local, $Name, $MpqAddFlags, $MpqCompression, [IntPtr]::Zero)) {
        throw "add failed: $Name"
    }
}

function Sync([string]$Path, [string]$Directory) {
    $changed = @()
    $read = Open-Archive $Path
    try {
        foreach ($item in Get-RelativeFiles $Directory) {
            $local = [IO.File]::ReadAllBytes($item.Local)
            $need = $true
            if ([MpqNative]::C1($read, $item.Name)) {
                try {
                    $arc = Read-ArchiveFile $read $item.Name
                    if ([MpqNative]::BytesEqual($local, $arc)) {
                        $need = $false
                    }
                } catch {
                    $need = $true
                }
            }
            if ($need) {
                $changed += $item
            }
        }
    } finally {
        [void][MpqNative]::A4($read)
    }

    if ($changed.Count -eq 0) {
        Write-Output 'archive is up to date'
        return
    }

    $h = Open-Update $Path
    $added = 0
    try {
        foreach ($item in $changed) {
            Add-One $h $item.Local $item.Name
            $added++
        }
    } finally {
        [void][MpqNative]::A4($h)
    }
    Write-Output ("updated {0} file(s)" -f $added)
}

function Extract([string]$Path, [string]$Directory, [string[]]$Names) {
    $missing = @()
    $read = Open-Archive $Path
    try {
        foreach ($name in $Names) {
            if (-not [MpqNative]::C1($read, $name)) {
                $missing += $name
            }
        }
        if ($missing.Count -gt 0) {
            throw ("file(s) not in archive: " + ($missing -join ', '))
        }
        [void][IO.Directory]::CreateDirectory($Directory)
        foreach ($name in $Names) {
            $data = Read-ArchiveFile $read $name
            $target = [IO.Path]::Combine($Directory, $name)
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
            [IO.File]::WriteAllBytes($target, $data)
        }
    } finally {
        [void][MpqNative]::A4($read)
    }
    Write-Output ("extracted {0} file(s)" -f $Names.Count)
}

$usage = 'usage: mpq.ps1 sync <archive> <written-back-dir> | mpq.ps1 extract <archive> <out-dir> <name> [<name> ...]'

try {
    if ($Command -eq 'sync') {
        if (-not $Archive -or -not $Directory) {
            throw $usage
        }
        Sync $Archive $Directory
    } elseif ($Command -eq 'extract') {
        if (-not $Archive -or -not $Directory -or $Names.Count -eq 0) {
            throw $usage
        }
        Extract $Archive $Directory $Names
    } else {
        throw $usage
    }
} catch {
    Write-Error $_.Exception.Message
    exit 1
}
