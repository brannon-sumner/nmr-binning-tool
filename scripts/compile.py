"""
Build script for the NMR Binning Tool Windows executable.

Compiles the application into a standalone, windowed executable
using PyInstaller.

The application name and version are read from main.py without
importing the application or initializing Qt.

How to run:
    uv run scripts/compile.py
"""

import re
import tempfile
from pathlib import Path

import PyInstaller.__main__


# ============================================================
# Project paths
# ============================================================

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

SRC_DIR = ROOT / "src"
PACKAGE_DIR = SRC_DIR / "nmr_binning_tool"
ASSETS_DIR = ROOT / "assets"

MAIN_SCRIPT = PACKAGE_DIR / "main.py"
LAUNCHER_SCRIPT = HERE / "launcher.py"
ICON_FILE = ASSETS_DIR / "nmr_icon.ico"
VERSION_FILE = HERE / "version_info.txt"

BUILD_DIR = Path(tempfile.gettempdir()) / "NMR-Binning-Tool" / "build"
DIST_DIR = ROOT / "dist"
SPEC_DIR = BUILD_DIR / "spec"


# ============================================================
# Build configuration
# ============================================================

# False: consistent filename for GitHub Releases
# True: include the application version in the filename
VERSIONED_FILENAME = False


# ============================================================
# Application metadata
# ============================================================

def read_app_name_and_version(path: Path) -> tuple[str, str]:
    """Return APP_NAME and APP_VERSION from main.py."""

    source = path.read_text(encoding="utf-8")

    def find(name: str) -> str:
        match = re.search(
            rf'^{name}\s*=\s*["\']([^"\']+)["\']',
            source,
            re.MULTILINE,
        )

        if match is None:
            raise RuntimeError(f"{name} not found in {path}")

        return match.group(1)

    return find("APP_NAME"), find("APP_VERSION")


# ============================================================
# Build executable
# ============================================================

def build():

    # Verify required files exist
    for path in (
        MAIN_SCRIPT,
        LAUNCHER_SCRIPT,
        ICON_FILE,
        VERSION_FILE,
    ):
        if not path.is_file():
            raise FileNotFoundError(f"Required file not found: {path}")

    app_name, app_version = read_app_name_and_version(MAIN_SCRIPT)

    # Generate executable filename
    exe_name = f"{app_name.replace(' ', '-')}-Windows-x64"

    if VERSIONED_FILENAME:
        exe_name = f"{exe_name}-v{app_version}"

    # Create output directories
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    SPEC_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print(f"Building {app_name}")
    print(f"Version: {app_version}")
    print(f"Executable: {exe_name}.exe")
    print("=" * 60)

    PyInstaller.__main__.run([
        str(LAUNCHER_SCRIPT),

        # Executable configuration
        "--onefile",
        "--windowed",
        "--clean",
        "--noconfirm",

        # Application and package paths
        f"--paths={SRC_DIR}",

        # Application icon and runtime resources
        f"--icon={ICON_FILE}",
        f"--add-data={ICON_FILE}:assets",

        # Executable metadata
        f"--name={exe_name}",
        f"--version-file={VERSION_FILE}",

        # Build output locations
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR}",
        f"--specpath={SPEC_DIR}",
    ])

    print("=" * 60)
    print("Build completed successfully.")
    print(f"Executable: {DIST_DIR / (exe_name + '.exe')}")
    print("=" * 60)


if __name__ == "__main__":
    build()
