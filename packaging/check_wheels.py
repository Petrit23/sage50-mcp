"""Fail the build if a Windows dependency is missing from the downloaded wheels.

`pip download --platform win_amd64` evaluates environment markers for the machine it runs on, so
requirements marked sys_platform == 'win32' are silently skipped unless listed explicitly.
"""

import email
import pathlib
import re
import sys
import zipfile

try:
    from packaging.markers import Marker
except ImportError:  # pip always vendors it
    from pip._vendor.packaging.markers import Marker

# The target: 64-bit Windows, CPython 3.13 (the bundled embeddable Python).
WINDOWS = {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt", "platform_machine": "AMD64",
           "python_version": "3.13", "python_full_version": "3.13.0", "implementation_name": "cpython",
           "platform_python_implementation": "CPython", "extra": ""}


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def main(folder: str) -> int:
    wheels = list(pathlib.Path(folder).glob("*.whl"))
    have = {norm(w.name.split("-")[0]) for w in wheels}
    missing = set()
    for w in wheels:
        with zipfile.ZipFile(w) as z:
            meta = next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))
            for req in email.message_from_bytes(z.read(meta)).get_all("Requires-Dist") or []:
                name, _, marker = req.partition(";")
                if marker.strip() and not Marker(marker.strip()).evaluate(WINDOWS):
                    continue
                n = norm(re.split(r"[\s<>=!~\[(]", name.strip())[0])
                if n and n not in have:
                    missing.add(n)
    if missing:
        print(f"missing Windows dependencies: {sorted(missing)}")
        return 1
    print(f"{len(wheels)} wheels, all Windows dependencies present")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
