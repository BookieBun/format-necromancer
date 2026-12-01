"""Locating and running the Kaitai Struct compiler and Python runtime.

A problem with the tools themselves raises ToolchainError, which the gate reports
as ERROR. A problem with the schema raises SchemaError, which is a rejection.
"""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KSC_VERSION = "0.11"


class ToolchainError(Exception):
    pass


class SchemaError(Exception):
    pass


def compiler_lib() -> Path:
    base = Path(os.environ.get("NECRO_KSC_DIR") or ROOT / ".tools" / f"kaitai-struct-compiler-{KSC_VERSION}")
    lib = base / "lib"
    if not (lib / f"io.kaitai.kaitai-struct-compiler-{KSC_VERSION}.jar").is_file():
        raise ToolchainError(f"Kaitai Struct compiler {KSC_VERSION} not found under {base}")
    return lib


def runtime_path() -> Path:
    default = ROOT / ".tools" / f"kaitaistruct-{KSC_VERSION}-py2.py3-none-any.whl"
    path = Path(os.environ.get("NECRO_KAITAI_RUNTIME") or default)
    if not path.exists():
        raise ToolchainError(f"Kaitai Struct Python runtime not found at {path}")
    return path


def java() -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        candidate = shutil.which("java", path=str(Path(home) / "bin"))
        if candidate:
            return candidate
    found = shutil.which("java")
    if not found:
        raise ToolchainError("java not found; install Java 8 or later or set JAVA_HOME")
    return found


def compile_schema(schema: Path, out_dir: Path, time_limit: float = 60.0) -> Path:
    """Compile to a read-write Python module and return its path."""
    # Java is launched directly: the .bat wrapper would pass file names through cmd.exe.
    command = [
        java(), "-cp", str(compiler_lib() / "*"), "io.kaitai.struct.JavaMain",
        "--read-write", "-t", "python", "--outdir", str(out_dir), str(schema),
    ]
    try:
        run = subprocess.run(command, capture_output=True, timeout=time_limit)
    except subprocess.TimeoutExpired:
        raise SchemaError(f"compiler did not finish within {time_limit:g}s") from None
    except OSError as exc:
        raise ToolchainError(f"could not start the compiler: {exc}") from exc
    output = (run.stdout + run.stderr).decode("utf-8", "replace")
    if run.returncode != 0:
        errors = [line.strip() for line in output.splitlines() if "error" in line.lower()]
        if not errors and ("JNI error" in output or "ClassNotFoundException" in output):
            raise ToolchainError(output[-2000:])
        raise SchemaError("\n".join(errors) or output[-2000:] or f"compiler exit code {run.returncode}")
    modules = sorted(out_dir.glob("*.py"))
    if len(modules) != 1:
        raise ToolchainError(
            f"expected one generated module, found {len(modules)} (schemas with imports are not supported)"
        )
    return modules[0]
