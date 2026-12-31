# -*- coding: utf-8 -*-
"""GitHub 저장소에서 새 버전을 받아 설치한다.

저장소의 version.json에 적힌 버전이 더 높을 때만 받고, 파일마다 SHA-256과 문법을 확인한 뒤 한꺼번에 교체한다.
설정(settings.json)과 모드 백업(backup)은 건드리지 않는다. 이전 파일은 update_backup에 남긴다.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))      # 프로그램 파일(버전 정보, 한글 문구)이 있는 곳
FROZEN = bool(getattr(sys, "frozen", False))           # EXE로 실행 중인지
REPO = "manchonnam/guigubahuang-pytrainer"
BRANCH = "main"
API = "https://api.github.com/repos/%s/" % REPO
EXE_NAME = "GuiguTrainer.exe"
EXE_URL = "https://github.com/%s/releases/download/v%%s/%s" % (REPO, EXE_NAME)
_token = None
_installed = None       # 이번 실행 중에 이미 설치해 둔 EXE 버전 (다시 받지 않도록)


class UpdateError(Exception):
    pass


def _gh_token():
    """비공개 저장소용: 이 PC의 GitHub CLI 로그인을 빌린다. 없으면 빈 문자열 (파일에 저장하지 않음)"""
    exe = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "GitHub CLI", "gh.exe")
    try:
        r = subprocess.run([exe if os.path.exists(exe) else "gh", "auth", "token"], capture_output=True, text=True,
                           timeout=10, stdin=subprocess.DEVNULL, creationflags=0x08000000)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def fetch(path, accept="application/vnd.github.raw+json"):
    """저장소 API 읽기. 공개 저장소면 로그인 없이, 안 보이면 GitHub CLI 로그인으로 다시 시도"""
    global _token
    for attempt in range(2):
        q = urllib.request.Request(API + path, headers={"Accept": accept, "User-Agent": "pytrainer-updater"})
        if _token:
            q.add_unredirected_header("Authorization", "Bearer " + _token)
        try:
            with urllib.request.urlopen(q, timeout=15) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if attempt == 0 and not _token and e.code in (401, 403, 404):
                _token = _gh_token()
                if _token:
                    continue
            if e.code == 404:
                raise UpdateError("아직 GitHub에 올라온 버전이 없습니다.")
            raise UpdateError("GitHub 응답 오류 (%d)" % e.code)
        except OSError:
            raise UpdateError("GitHub에 연결하지 못했습니다.")


def ver(s):
    """'1.2.3' -> (1, 2, 3)"""
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(s)):
        raise UpdateError("버전 형식이 잘못됐습니다.")
    return tuple(int(x) for x in str(s).split("."))


def current(folder=HERE):
    try:
        with open(os.path.join(folder, "version.json"), encoding="utf-8") as f:
            return str(json.load(f)["version"])
    except (OSError, ValueError, KeyError):
        return "0"


def changes(seen, folder=HERE):
    """마지막으로 확인한 버전(seen) 뒤에 바뀐 내용 [(버전, [한 줄씩])]. 최신 버전부터. seen이 비면 지금 버전 것만"""
    try:
        with open(os.path.join(folder, "version.json"), encoding="utf-8") as f:
            d = json.load(f)
        rows = [d] + (d.get("history") if isinstance(d.get("history"), list) else [])
        rows = [(str(x["version"]), str(x.get("notes") or "")) for x in rows]
        rows = [x for x in rows if ver(x[0]) > ver(seen)] if seen else rows[:1]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, UpdateError):
        return []
    lines = lambda t: [x.strip() for x in re.split(r"\n|(?<=[^\d\s])\.\s+", t) if x.strip()]
    return [(v, lines(t)) for v, t in rows if lines(t)]


def check(folder=HERE, get=fetch):
    """새 버전이 있으면 (커밋, 정보), 없으면 None"""
    # 커밋을 먼저 고정해 받는 도중 저장소가 바뀌어도 파일이 섞이지 않게 한다
    sha = get("commits/" + BRANCH, "application/vnd.github.sha").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise UpdateError("저장소 정보를 읽지 못했습니다.")
    try:
        info = json.loads(get("contents/version.json?ref=" + sha))
        new = ver(info["version"])
    except (ValueError, KeyError, TypeError):
        raise UpdateError("버전 정보를 읽지 못했습니다.")
    return (sha, info) if new > max(ver(current(folder)), ver(_installed or "0")) else None


def data_dir():
    """설정·프리셋·기록을 두는 폴더. EXE는 자기 옆에 폴더를 만들고, 쓸 수 없는 곳이면 사용자 폴더를 쓴다"""
    if not FROZEN:
        return HERE
    for d in (os.path.join(os.path.dirname(sys.executable), "귀곡팔황 트레이너 설정"),
              os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "GuiguTrainer")):
        try:
            os.makedirs(d, exist_ok=True)
            t = os.path.join(d, "쓰기 확인.tmp")
            with open(t, "w"):
                pass
            os.remove(t)
            return d
        except OSError:
            pass
    return d


def download(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pytrainer-updater"}), timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise UpdateError("새 버전 파일을 받지 못했습니다. (%d)" % e.code)
    except OSError:
        raise UpdateError("GitHub에 연결하지 못했습니다.")


def install_exe(info, exe=None, get=download):
    """새 EXE를 받아 확인한 뒤 지금 EXE와 바꾼다. 실행 중인 EXE는 지울 수 없지만 이름은 바꿀 수 있다"""
    global _installed
    exe = exe or sys.executable
    digest = (info.get("exe") or {}).get("sha256")
    if not digest:
        raise UpdateError("이 버전에는 EXE 파일이 없습니다.")
    b = get(EXE_URL % info["version"])
    if hashlib.sha256(b).hexdigest() != digest or b[:2] != b"MZ":
        raise UpdateError("받은 파일이 손상됐습니다.")
    new, old = exe + ".new", exe + ".old"
    try:
        with open(new, "wb") as f:
            f.write(b)
        if os.path.exists(old):
            os.remove(old)
        os.replace(exe, old)
        try:
            os.replace(new, exe)
        except OSError:
            os.replace(old, exe)
            raise
    except OSError as e:
        raise UpdateError("파일을 교체하지 못했습니다: %s" % e)
    _installed = info["version"]


def clean_old():
    """지난 업데이트가 남긴 이전 EXE 지우기. 이전 트레이너가 완전히 꺼질 때까지 잠시 기다린다"""
    old = sys.executable + ".old"
    for _ in range(20):
        if not FROZEN or not os.path.exists(old):
            return
        try:
            os.remove(old)
        except OSError:
            time.sleep(0.5)


def relaunch():
    """트레이너를 새로 켠다"""
    if FROZEN:
        subprocess.Popen([sys.executable], cwd=os.path.dirname(sys.executable), env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
    else:
        subprocess.Popen([sys.executable, os.path.join(HERE, "trainer.pyw")], cwd=HERE)


def install(sha, info, folder=HERE, get=fetch):
    """모두 받아 확인한 뒤 교체. 도중에 실패하면 이전 파일로 되돌린다"""
    if FROZEN:
        return install_exe(info)
    files = info.get("files")
    if not isinstance(files, dict) or "trainer.pyw" not in files:
        raise UpdateError("업데이트 파일 목록이 잘못됐습니다.")
    data = {}
    for name, digest in files.items():
        if not re.fullmatch(r"[A-Za-z0-9_]+\.pyw?|korean\.json", name):
            raise UpdateError("허용되지 않은 파일 이름입니다: %s" % name)
        b = get("contents/%s?ref=%s" % (name, sha))
        if hashlib.sha256(b).hexdigest() != digest:
            raise UpdateError("받은 파일이 손상됐습니다: %s" % name)
        try:
            json.loads(b) if name.endswith(".json") else compile(b, name, "exec")
        except (SyntaxError, ValueError):
            raise UpdateError("받은 파일에 오류가 있습니다: %s" % name)
        data[name] = b
    data["version.json"] = json.dumps(info, ensure_ascii=False, indent=1).encode("utf-8")      # 버전은 맨 마지막에 교체
    keep = os.path.join(folder, "update_backup")
    old, done = {}, []
    try:
        os.makedirs(keep, exist_ok=True)
        for name, b in data.items():
            p = os.path.join(folder, name)
            if os.path.exists(p):
                with open(p, "rb") as f:
                    old[name] = f.read()
                with open(os.path.join(keep, name), "wb") as f:
                    f.write(old[name])
            with open(p + ".new", "wb") as f:
                f.write(b)
        for name in data:
            os.replace(os.path.join(folder, name + ".new"), os.path.join(folder, name))
            done.append(name)
    except OSError as e:
        for name in data:
            p = os.path.join(folder, name)
            try:
                if name in done:
                    if name in old:
                        with open(p, "wb") as f:
                            f.write(old[name])
                    else:
                        os.remove(p)
                elif os.path.exists(p + ".new"):
                    os.remove(p + ".new")
            except OSError:
                pass
        raise UpdateError("파일을 교체하지 못했습니다: %s" % e)
