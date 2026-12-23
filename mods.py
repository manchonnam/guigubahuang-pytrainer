# -*- coding: utf-8 -*-
"""설치된 모드 파일을 읽기 전용으로 훑어 '어느 모드가 추가·수정한 항목인지' 알아낸다.

게임 목록에는 모드 항목이 원본과 섞여 있으므로, 모드 파일의 ID와 이름 키로 출처를 구분한다.
"""
import ctypes
import json
import os
import re
import sys
import winreg

_KEY = [44, 46, 63, 60, 97, 72, 46, 53, 58, 46, 76, 59, 95, 61, 45, 65, 37, 75, 47, 68, 70, 52, 115]
_HEAD = b"1b8bg-/%ePe]P[-/921CG"
_WS_ID = "1468810"
# 출처를 구분할 표 (게임의 설정 표 이름)
TABLES = ("ItemProps", "RoleCreateFeature", "BattleSkillAttack", "BattleStepBase", "BattleAbilityBase",
          "PotmonBase", "GodEyeSkills", "ArtifactSprite", "FateFeature", "DramaNpc", "ModNpcAddWorld")
_ALIAS = {"NpcAddWorld": "ModNpcAddWorld"}   # 모드 편집기에서 쓰는 다른 이름


def _decode(b):
    if b.startswith(_HEAD):
        b = b[len(_HEAD):]
        n = len(_KEY)
        return bytes((x - _KEY[i % n]) & 255 for i, x in enumerate(b))
    return b


def _parse(t):
    try:
        return json.loads(t, strict=False)
    except ValueError:
        # 주석과 끝 쉼표를 쓴 파일 허용
        t = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or "", t, flags=re.S)
        return json.loads(re.sub(r",(\s*[\]}])", r"\1", t), strict=False)


def norm(s):
    """이름 비교용: 공백 제거 (게임이 성과 이름 사이에 공백을 넣기도 한다)"""
    return re.sub(r"\s+", "", s or "")


def clean(s):
    """글자 꾸밈 태그 제거. <행기잔엽>처럼 이름에 쓰인 꺾쇠는 남긴다"""
    return re.sub(r"</?[A-Za-z#][^<>]{0,60}>", "", s or "").strip()


def _steam_libraries():
    """Steam이 게임을 설치하는 폴더들"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            root = os.path.normpath(winreg.QueryValueEx(k, "SteamPath")[0])
        with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            found = re.findall(r'"path"\s+"([^"]+)"', f.read())
    except OSError:
        return []
    return [root] + [os.path.normpath(x.replace("\\\\", "\\")) for x in found]


def find_game(pid=None):
    """게임 폴더. 켜져 있는 게임 → 트레이너가 놓인 곳 → Steam 설치 폴더 순으로 찾고, 없으면 빈 문자열"""
    if pid:
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, pid)
        if h:
            buf, n = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
            ok = k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(n))
            k.CloseHandle(ctypes.c_void_p(h))
            if ok:
                return os.path.dirname(buf.value)
    here = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
    for d in [here, os.path.dirname(here)] + [os.path.join(x, "steamapps", "common", "鬼谷八荒") for x in _steam_libraries()]:
        if os.path.exists(os.path.join(d, "guigubahuang.exe")):
            return d
    return ""


class ModIndex:
    def __init__(self, game_dir):
        self.ids = {t: {} for t in TABLES}   # 표 -> {ID: 모드 이름}
        self.keys = {}                       # 이름 키 -> 모드 이름
        self.npc_names = {}                  # 모드 NPC 이름 -> 모드 이름
        self.count = 0
        steam = os.path.dirname(os.path.dirname(game_dir))
        for root in (os.path.join(game_dir, "ModExportData"), os.path.join(steam, "workshop", "content", _WS_ID)):
            try:
                names = sorted(os.listdir(root))
            except OSError:
                continue
            for m in names:
                p = os.path.join(root, m)
                if os.path.isdir(p):
                    self._scan(p, m)
                    self.count += 1

    def _scan(self, path, folder):
        rows, title = [], ""
        for r, _, fs in os.walk(path):
            for f in fs:
                name, ext = os.path.splitext(f)
                if ext.lower() not in (".json", ".cache"):
                    continue
                try:
                    with open(os.path.join(r, f), "rb") as h:
                        d = _parse(_decode(h.read()).decode("utf-8-sig"))
                except (OSError, ValueError):
                    continue
                if ext.lower() == ".cache" and isinstance(d, dict):
                    title = title or clean((d.get("projectData") or {}).get("name"))
                    rows += [(_ALIAS.get(t, t), x) for t, a in (d.get("items") or {}).items() if isinstance(a, list)
                             for x in a if isinstance(x, dict)]
                elif isinstance(d, list) and (_ALIAS.get(name, name) in self.ids or name == "LocalText"):
                    rows += [(_ALIAS.get(name, name), x) for x in d if isinstance(x, dict)]
        title = title or folder
        text = {}
        for t, x in rows:
            if t == "LocalText" and x.get("key"):
                self.keys[str(x["key"])] = title
                text[str(x["key"])] = next((str(x[k]) for k in ("kr", "ch", "tc", "en") if x.get(k)), "")
            elif t in self.ids:
                try:
                    self.ids[t][int(x.get("id"))] = title
                except (TypeError, ValueError):
                    pass
        for t, x in rows:
            if t == "DramaNpc" and x.get("name"):
                n = norm(clean(text.get(str(x["name"]), str(x["name"]))))
                if n:
                    self.npc_names[n] = title

    def tag(self, table, item_id, key):
        """추가·수정한 모드 이름. 게임 원본이면 빈 문자열"""
        return self.ids.get(table, {}).get(item_id) or self.keys.get(key, "")
