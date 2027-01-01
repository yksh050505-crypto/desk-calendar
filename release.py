"""이 달력의 버전, GitHub에 올라온 최신 버전, 새 파일로 바꾸기."""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from urllib.request import Request, urlopen

VERSION = "1.1.0"       # 릴리스 태그(v1.1.0), build_msix.ps1의 -Version과 같이 올린다
ASSET = "DeskCalendar.exe"      # 릴리스에 올리는 파일 이름. 바꾸면 예전 달력이 새 버전을 받지 못한다
SITE = "https://github.com/yksh050505-crypto/desk-calendar"
API = "https://api.github.com/repos/yksh050505-crypto/desk-calendar"
PAGE = SITE + "/releases/latest"
UPDATED = "--updated"           # 바꾼 뒤 다시 켤 때 붙인다
quitting = threading.Event()    # 달력을 끄면 받던 것을 그만둔다


def _open(url, method="GET"):
    return urlopen(Request(url, method=method, headers={"User-Agent": "DeskCalendar"}), timeout=10)


def latest():
    """최신 버전 번호. PAGE는 최신 릴리스(…/tag/v1.2.0)로 넘어가므로 넘어간 주소만 본다."""
    with _open(PAGE, "HEAD") as r:
        m = re.search(r"/releases/tag/v(\d+(?:\.\d+)*)$", r.url)
    if not m:
        raise ValueError(f"버전을 읽을 수 없습니다: {r.url}")
    return m[1]


def is_newer(version):
    nums = lambda v: [int(n) for n in v.split(".")]
    return bool(version) and nums(version) > nums(VERSION)


def can_install():
    """exe로 켰을 때만 스스로 바꿀 수 있다."""
    return bool(getattr(sys, "frozen", False))


def _move(a, b):
    """백신이 검사하느라 잠깐 잡고 있을 수 있어 몇 번 더 해 본다."""
    for pause in (0.5, 1, 2, 4):
        try:
            return os.replace(a, b)
        except PermissionError:
            time.sleep(pause)
    os.replace(a, b)


def install(version, exe=None):
    """새 exe를 받아 지금 exe와 바꾼다. 안 되면 원래 파일을 그대로 두고 예외를 낸다."""
    exe = exe or sys.executable
    with _open(f"{API}/releases/tags/v{version}") as r:
        asset = next((a for a in json.load(r)["assets"] if a["name"] == ASSET), None)
    if not asset or not (asset.get("digest") or "").startswith("sha256:"):
        raise ValueError("받을 파일을 찾을 수 없습니다")
    new, old, sha = exe + ".new", exe + ".old", hashlib.sha256()
    try:
        with _open(f"{SITE}/releases/download/v{version}/{ASSET}") as r, open(new, "wb") as f:
            while chunk := r.read(1 << 18):
                if quitting.is_set():
                    raise OSError("달력을 껐습니다")
                sha.update(chunk)
                f.write(chunk)
        if "sha256:" + sha.hexdigest() != asset["digest"]:
            raise ValueError("받은 파일이 온전하지 않습니다")
        _move(exe, old)             # 켜져 있는 exe는 지울 수 없지만 이름은 바꿀 수 있다
        try:
            _move(new, exe)
        except OSError:
            _move(old, exe)
            raise
    finally:
        if os.path.exists(new):
            os.remove(new)


def restart():
    """바꾼 exe를 켠다. 이 변수가 없으면 새 exe가 지금 exe의 압축 푼 폴더를 같이 쓰려고 한다."""
    subprocess.Popen([sys.executable, UPDATED], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def clean():
    """바꾸고 남은 예전 exe를 지운다. 아직 꺼지는 중이면 다음에 켤 때 지운다."""
    try:
        if can_install():
            os.remove(sys.executable + ".old")
    except OSError:
        pass
