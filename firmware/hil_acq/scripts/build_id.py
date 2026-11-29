# Script PlatformIO (pre): injeta TV_BUILD_ID = hash git curto do código do firmware
# (+ "-dirty" se firmware/ tiver alterações não commitadas). Sem git: "nogit".
import os
import shutil
import subprocess

Import("env")  # noqa: F821  (fornecido pelo PlatformIO/SCons)

proj = env.subst("$PROJECT_DIR")  # noqa: F821
git = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
fw_root = os.path.dirname(proj)


def run(*args):
    return subprocess.run([git, *args], cwd=proj, capture_output=True, text=True, timeout=10)


build = "nogit"
try:
    r = run("rev-parse", "--short=8", "HEAD")
    if r.returncode == 0:
        build = r.stdout.strip()
        if run("status", "--porcelain", "--", fw_root).stdout.strip():
            build += "-dirty"
except Exception:
    pass

env.Append(CPPDEFINES=[("TV_BUILD_ID", env.StringifyMacro(build))])  # noqa: F821
print(f"TV_BUILD_ID = {build}")
