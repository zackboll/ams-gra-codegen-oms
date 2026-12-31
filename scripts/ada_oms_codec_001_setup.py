#!/usr/bin/env python3
"""Provision scripts/task096/setup.py on x86-64 or AArch64.

The existing setup and its downloader pin only the x86-64 tool archives, and both
files are identity-locked by the Ada Deep pack. On AArch64 this runs an exact copy
of the setup beside a downloader that adds the AArch64 archives. Every archive is
still checked here, and again by Alire against its own index hash.
"""
import os
from pathlib import Path
import runpy
import shutil
import sys

SCRIPTS = Path(__file__).resolve().parent
RELEASES = "https://github.com/alire-project/GNAT-FSF-builds/releases/download/"
ASSETS = "https://api.github.com/repos/alire-project/GNAT-FSF-builds/releases/assets/"
AARCH64_PINS = {
    "gnat-aarch64": (RELEASES + "gnat-16.1.0-1/gnat-aarch64-linux-16.1.0-1.tar.gz", ASSETS + "458826427", "sha256",
                     "8e297497f2d6d6845920a363a277b6ef5bc454e48a66d0d606b89d71e31ee623", "tar.gz"),
    "gprbuild-aarch64": (RELEASES + "gprbuild-26.0.0-1/gprbuild-aarch64-linux-26.0.0-1.tar.gz", ASSETS + "397029319",
                         "sha256", "c125424447144944973d24de43a53b3e7008dbda306e0d540db07e635dea24e4", "tar.gz"),
}
DOWNLOADER = '''import sys
sys.dont_write_bytecode = True
sys.path.insert(0, {scripts!r})
import pinned_download
pinned_download.PINS.update({pins!r})
pinned_download.main()
'''


def main():
    """usage: ada_oms_codec_001_setup.py TOOLS_DIRECTORY [scripts/task096/setup.py arguments]"""
    if len(sys.argv) < 2:
        sys.exit(main.__doc__)
    tools, arguments = Path(sys.argv[1]).resolve(), sys.argv[2:]
    setup = SCRIPTS / "task096/setup.py"
    if os.uname().machine == "aarch64":
        (tools / "task096").mkdir(parents=True, exist_ok=False)
        setup = Path(shutil.copy2(setup, tools / "task096/setup.py"))
        (tools / "pinned_download.py").write_text(DOWNLOADER.format(scripts=str(SCRIPTS), pins=AARCH64_PINS))
    sys.argv = [str(setup), *arguments]
    runpy.run_path(str(setup), run_name="__main__")


if __name__ == "__main__":
    main()
