# -*- coding: utf-8 -*-
"""고친 트레이너로 EXE를 만들어 GitHub에 새 버전으로 올린다. (PyInstaller와 GitHub CLI 로그인 필요, git은 없어도 됨)

사용법:  python publish.py 1.1.0 "바뀐 내용"

바뀐 내용은 업데이트 뒤 트레이너를 처음 켰을 때 팝업에 나온다. 줄바꿈이나 마침표마다 한 줄이 된다.
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

from updater import BRANCH, EXE_NAME, HERE, REPO, current, ver

FILES = ["engine.py", "diag.py", "mods.py", "mod_korean.py", "trainer.pyw", "updater.py", "publish.py", "korean.json"]     # 사용자에게 설치되는 파일
EXTRA = ["README.md", "app.ico"]                                                                            # 저장소에만 두는 파일
GH = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "GitHub CLI", "gh.exe")


def api(path, body=None, method=None):
    a = [GH if os.path.exists(GH) else "gh", "api", "repos/%s/%s" % (REPO, path)]
    if body is not None:
        a += ["--method", method or "POST", "--input", "-"]
    r = subprocess.run(a, input=json.dumps(body).encode() if body is not None else None, capture_output=True)
    if r.returncode:
        raise SystemExit("GitHub 오류: " + r.stderr.decode("utf-8", "replace"))
    return json.loads(r.stdout)


def history():
    """지금 버전과 그 이전 버전의 바뀐 내용. 여러 버전을 건너뛴 사람에게도 모두 보여 주려고 함께 올린다"""
    with open(os.path.join(HERE, "version.json"), encoding="utf-8") as f:
        d = json.load(f)
    return ([{"version": d["version"], "notes": d.get("notes", "")}] + d.get("history", []))[:10]


def build(version, out, notes=""):
    """파이썬 없이 실행되는 EXE 한 개를 만든다. 반환: 파일 경로"""
    work = tempfile.mkdtemp(prefix="trainer_build_")
    try:
        with open(os.path.join(work, "version.json"), "w", encoding="utf-8") as f:
            json.dump({"version": version, "notes": notes, "history": history()}, f, ensure_ascii=False)
        n = (ver(version) + (0, 0, 0, 0))[:4]
        text = {"FileDescription": "귀곡팔황 트레이너", "ProductName": "귀곡팔황 트레이너", "CompanyName": "서원직", "FileVersion": version,
                "ProductVersion": version, "OriginalFilename": EXE_NAME}
        with open(os.path.join(work, "info.txt"), "w", encoding="utf-8") as f:
            f.write("VSVersionInfo(ffi=FixedFileInfo(filevers=%r, prodvers=%r), kids=[StringFileInfo([StringTable('041204B0', [%s])]), "
                    "VarFileInfo([VarStruct('Translation', [1042, 1200])])])" % (n, n, ", ".join("StringStruct(%r, %r)" % x for x in text.items())))
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--onefile", "--windowed", "--noupx",
                        "--name", EXE_NAME[:-4], "--icon", os.path.join(HERE, "app.ico"), "--version-file", os.path.join(work, "info.txt"),
                        "--paths", HERE, "--add-data", os.path.join(HERE, "korean.json") + ";.", "--add-data", os.path.join(work, "version.json") + ";.",
                        "--distpath", out, "--workpath", os.path.join(work, "w"), "--specpath", work, os.path.join(HERE, "trainer.pyw")], check=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return os.path.join(out, EXE_NAME)


def main(version, notes):
    if ver(version) <= ver(current()):
        raise SystemExit("현재 버전(%s)보다 높은 버전을 적어 주세요." % current())
    data = {}
    for n in FILES + EXTRA:
        with open(os.path.join(HERE, n), "rb") as f:
            data[n] = f.read()
        if n in FILES:
            compile(data[n], n, "exec")
    out = tempfile.mkdtemp(prefix="trainer_exe_")
    try:
        upload(version, notes, data, build(version, out, notes))
    finally:
        shutil.rmtree(out, ignore_errors=True)


def upload(version, notes, data, exe):
    gh = GH if os.path.exists(GH) else "gh"
    with open(exe, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    info = {"version": version, "notes": notes, "history": history(), "files": {n: hashlib.sha256(data[n]).hexdigest() for n in FILES}, "exe": {"sha256": digest}}
    data["version.json"] = json.dumps(info, ensure_ascii=False, indent=1).encode("utf-8")
    head = api("git/ref/heads/" + BRANCH)["object"]["sha"]
    tree = [{"path": n, "mode": "100644", "type": "blob",
             "sha": api("git/blobs", {"content": base64.b64encode(b).decode(), "encoding": "base64"})["sha"]} for n, b in data.items()]
    base = api("git/commits/" + head)["tree"]["sha"]
    t = api("git/trees", {"base_tree": base, "tree": tree})["sha"]
    # 개인 이메일이 커밋에 남지 않도록 GitHub의 비공개 주소를 쓴다
    login = REPO.split("/")[0]
    uid = json.loads(subprocess.run([GH if os.path.exists(GH) else "gh", "api", "users/" + login], capture_output=True, check=True).stdout)["id"]
    who = {"name": login, "email": "%d+%s@users.noreply.github.com" % (uid, login)}
    msg = "v%s: %s\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>" % (version, notes)
    c = api("git/commits", {"message": msg, "tree": t, "parents": [head], "author": who, "committer": who})["sha"]
    # EXE를 초안으로 먼저 올려 두고, 새 버전 정보가 올라간 직후에 공개한다
    tag = "v" + version
    subprocess.run([gh, "release", "create", tag, exe, "--repo", REPO, "--draft", "--target", BRANCH, "--title", "귀곡팔황 트레이너 " + tag, "--notes", notes], check=True)
    api("git/refs/heads/" + BRANCH, {"sha": c}, "PATCH")
    subprocess.run([gh, "release", "edit", tag, "--repo", REPO, "--draft=false", "--latest"], check=True)
    with open(os.path.join(HERE, "version.json"), "wb") as f:
        f.write(data["version.json"])
    print("올렸습니다: v%s (%s)" % (version, c[:7]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
