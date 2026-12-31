# -*- coding: utf-8 -*-
"""귀곡팔황 파이썬 트레이너 - 화면"""
import ctypes
import json
import os
import queue
import re
import struct
import sys
import threading
import time
import tkinter as tk
import zlib
from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if not getattr(sys, "frozen", False):
    sys.path.insert(0, HERE)
from engine import brew_text, craft_ready, craft_text, guide_block, guide_news, guide_ready, guide_route, guide_spots, guide_text, ATTRS, BREAK_COUNT, HINTS, STEPS, HOOKS, METHODS, TYPED, LOOK_Y, LOOKS, RELATIONS, SCHOOL, SKILL_KIND, TABLES, Engine, TrainerError, find_pid  # noqa: E402
from mods import ModIndex, clean, find_game, norm  # noqa: E402
import updater  # noqa: E402
from diag import Diary  # noqa: E402

DATA = updater.data_dir()      # 설정과 기록을 두는 곳 (EXE일 때는 프로그램 파일과 다르다)
STATE = os.path.join(DATA, "settings.json")
KOREAN = os.path.join(HERE, "korean.json")      # 한글 교정 문구
LOOK_FILE = os.path.join(DATA, "looks.json")    # 외형 프리셋
BUILD_FILE = os.path.join(DATA, "builds.json")  # 무예·심법 빌드
GAME_URL = "steam://rungameid/1468810"
UPDATE_EVERY = 60 * 60 * 1000      # 켜 둔 동안 새 버전을 다시 확인하는 간격 (1시간)
# 테마: 배경, 카드, 글자, 보조 글자, 강조, 버튼, 버튼 위에 마우스, 테두리, 스크롤, 스크롤 위에 마우스, 상태 점(연결, 대기, 오류, 꺼짐), 선택한 항목, 체크 표시
_C = ("bg", "card", "fg", "sub", "acc", "btn", "btn2", "line", "bar", "bar2", "on", "wait", "bad", "off", "sel", "check")
FONT = "맑은 고딕"
MIN_W, MIN_H = 1240, 880
THEMES = {
    "블랙": dict(zip(_C, ("#14161b", "#232833", "#ffffff", "#c9d1de", "#7db4ff", "#3d4658", "#516079", "#647089", "#5d6a82", "#7785a0",
                        "#4fe08a", "#ffc94d", "#ff7663", "#9aa3b2", "#2f6fe4", "#ff3b3b"))),
    "화이트": dict(zip(_C, ("#f6f7f9", "#ffffff", "#1f2430", "#5f6878", "#2f6fe4", "#e4e8ef", "#d5dbe6", "#c9d0db", "#c3cad6", "#a9b2c1",
                         "#1f9d55", "#c98a00", "#d23f2b", "#8a919e", "#2f6fe4", "#e01b1b"))),
}

# 등급(회색·녹색·청색·자색·주황·적색, 그리고 선천운명에만 있는 금색)의 (바탕, 글자) 색. 글자는 바탕과 대비가 4.5 이상인 것으로 고른다
GRADE_COL = {
    "블랙": (("#626977", "#ffffff"), ("#2e7d32", "#ffffff"), ("#1f5fbf", "#ffffff"), ("#7b3fb5", "#ffffff"), ("#f59331", "#1a1205"), ("#c62828", "#ffffff"), ("#ffe14d", "#2b2100")),
    "화이트": (("#d3d7de", "#1f2430"), ("#9fdcab", "#0d2b14"), ("#a3c8ff", "#0b2347"), ("#d9bbf7", "#2e0f4a"), ("#ffab4d", "#2b1700"), ("#d32f2f", "#ffffff"), ("#ffe95c", "#2b2100")),
}

# 무예 계열: 게임의 자질 이름(basType) -> 화면에 보일 이름. 이 게임의 영근에 금 속성은 없다
SCHOOLS = {"basSword": "검법", "basBlade": "도법", "basSpear": "창법", "basFist": "권법", "basPalm": "장법", "basFinger": "지법",
           "basFire": "화", "basFroze": "수", "basThunder": "뇌", "basWind": "풍", "basEarth": "토", "basWood": "목", "basAllAny": "공용"}
# 아이템 큰 분류: 게임의 종류 번호(className). 여기에 없는 번호는 ITEM_TYPES에서 큰 종류(type)로 정한다
ITEM_GROUPS = {"화폐": (), "단약": (101, 102, 103, 104, 106, 110, 120, 10603), "부적": (111, 112, 608, 611, 625, 627, 633),
               "영과·음식": (105, 107, 604, 629, 634, 648), "탈것": (302,), "법보": (401,), "반지": (301, 624), "의복": (304,),
               "약재": (503,), "광석": (501, 526, 527), "재료": (109, 505, 612, 613), "단로": (606,), "단방·도보": (605, 618, 658),
               "서적": (602, 609, 614, 615, 616, 617, 635, 652, 10601, 10602), "특수·골동품": (), "도구·기타": (108,)}
ITEM_CLASS = {c: g for g, cs in ITEM_GROUPS.items() for c in cs}
ITEM_TYPES = {0: "화폐", 1: "단약", 2: "서적", 5: "재료", 7: "특수·골동품"}


def item_group(r):
    """아이템 행의 큰 분류"""
    t, c = r[4][1:3] if len(r[4]) > 2 else (-1, 0)
    return ITEM_CLASS.get(c) or ITEM_TYPES.get(t, "도구·기타")


LUCK_GROUPS = ["선천운명", "후천운명", "역천개명", "기타"]


def item_rank(name):
    """아이템 이름을 (품계, 나머지 이름)으로 나눈다: 상품 석침계 -> (상품, 석침계)"""
    a, _, b = name.partition(" ")
    return (a, b) if b and a in RANKS else ("", name)


def grade_name(g):
    """등급 번호 -> 이름. 해로운 운명은 등급이 음수다"""
    return GRADE_NAME[g] if 1 <= g <= 7 else "해로움" if g < 0 else "없음"


PHASES = ("초기", "중기", "후기", "원만")


def sort_key(title, text, realms=()):
    """목록 한 칸의 정렬 기준: 등급과 경지는 높낮이, 숫자와 좌표는 크기, 나머지는 글자 순서"""
    text = text.strip()
    if title == "등급":
        return 0, (LUCK_GRADES[::-1].index(text) if text in LUCK_GRADES else -1,), ""
    if title == "경지":
        for i, n in enumerate(realms):
            if n and text.startswith(n):
                return 0, (i, next((k for k, p in enumerate(PHASES) if p in text), -1)), text
    if re.fullmatch(r"-?\d+(\.\d+)?(, -?\d+)*", text):
        return 0, tuple(float(x) for x in text.split(", ")), ""
    return 1, (), text.lower()


def school(r):
    """무예 행의 계열. 정해지지 않은 것은 '기타'"""
    k = r[4][3] if len(r[4]) > 3 else ""
    return SCHOOLS.get(k or "", "기타")


# 기능 탭의 네 열: (묶음 이름, [(키, 이름, 마우스를 올렸을 때 보이는 설명)])
COLUMNS = [
    [("전투", [
        ("god", "무적", "전투 중 주인공이 피해를 받지 않습니다."),
        ("onehit", "일격 필살", "주인공의 공격에 맞은 적이 바로 쓰러집니다."),
        ("mp", "영력 무한", "전투 중 영력이 줄지 않습니다."),
        ("sp", "집중력 무한", "전투 중 집중력이 줄지 않습니다."),
        ("dp", "도력 무한", "전투 중 도력이 줄지 않습니다."),
        ("cd", "재사용 대기시간 없음", "무예·신법·전투 아이템을 바로 다시 쓸 수 있습니다."),
        ("durable", "법보 내구도 유지", "주인공의 법보 내구도가 줄지 않습니다."),
        ("escape", "도주 항상 성공", "NPC와의 싸움에서 도주 성공률이 100%가 됩니다."),
        ("drop", "드랍 확률", "전투 보상이 나올 확률을 직접 정합니다. 원래 확률이 더 높은 보상은 그대로 둡니다."),
    ]), ("캐릭터 생성 (선천운명)", [
        ("redluck", "빨간색 운명만 나오기", "주사위를 다시 굴리면 적용됩니다. 금색(식혼검·음양안·연화검의)도 함께 나옵니다. 주황색도 켜면 섞여 나옵니다."),
        ("orangeluck", "주황색 운명만 나오기", "주사위를 다시 굴리면 적용됩니다. 빨간색도 함께 켜면 두 색이 섞여 나옵니다."),
        ("luck9", "9개까지 선택", "운명을 3개에서 9개까지 골라서 생성할 수 있습니다."),
        ("lockany", "운명 고정 개수 무제한", "자물쇠를 여러 개 잠그고 주사위를 굴릴 수 있습니다."),
        ("relicpick", "신기 선택 조건 무시", "새 게임을 시작할 때 호천안과 연요호를 조건 없이 고를 수 있습니다."),
    ])],
    [("월드", [
        ("vital", "체력·영력·집중력 회복", "월드에서 항상 최대로 유지합니다."),
        ("energy", "정력·건강·기분 유지", "항상 최대로 유지합니다."),
        ("time", "행동 일수 줄지 않음", "이동·행동을 해도 이번 달 남은 날이 줄지 않습니다."),
        ("item", "아이템을 써도 줄지 않음", "가방에서 사용하는 소모품에 적용됩니다."),
        ("bag", "가방 크기", "가방의 최대 칸 수를 정합니다. 원래 크기보다 작은 숫자를 넣으면 원래 크기 그대로입니다. 끄기 전에 소지품을 원래 칸 수 아래로 줄여 두세요. (1~1000)"),
        ("steal", "훔치기 항상 성공", "성공률 100%, 들킬 확률 0%가 됩니다."),
        ("relation", "관계 요청 항상 수락", "관계 맺기·초대·대련·논도·부탁·교육에 적용됩니다."),
        ("enter", "외부인 종문 입장", "소속이 아닌 종문에도 들어갈 수 있습니다."),
        ("contract", "호요 계약 무제한", "이미 맺은 계약 수를 0으로 보고 계속 계약할 수 있습니다."),
        ("absorb", "호요 포획 100%", "연요호로 요수를 빨아들일 때 항상 성공합니다. 약점 표시가 뜬 요수에게 써야 하는 것은 그대로입니다."),
        ("godup", "호천안 돌파 조건 무시", "가진 기술 수나 경지가 모자라도 호천안을 돌파할 수 있습니다. (10단계까지)"),
        ("doorup", "청린지 승급 조건 무시", "종주가 아니거나 조건이 모자라도 청린지를 올릴 수 있습니다. 종문의 영석·약재·광재는 그대로 필요합니다."),
    ]), ("지도", [
        ("nomeet", "밟아서 만나는 적 없음", "뇌구역 같은 곳을 걸어도 적이 갑자기 나타나지 않습니다. 지도에 보이는 적은 그대로입니다."),
        ("mapspeed", "이동 가속", "지도에서 걷는 속도입니다. 게임 기본값은 3이고 숫자가 클수록 빠릅니다."),
        ("view", "탐색 범위 증가", "이동할 때 밝혀지는 범위(칸)입니다. 게임 기본값은 세이브를 불러오면 여기에 나옵니다. (1~50)"),
        ("farview", "시야 상한 증가", "지도를 얼마나 멀리 축소해서 볼 수 있는지 정합니다. 게임 기본값은 1.5배이고 숫자가 클수록 멀리 보입니다. (1~10)"),
        ("clicktp", "클릭 순간이동", "고른 키를 누른 채 지도를 클릭하면 그 칸으로 바로 이동합니다. 키를 누르지 않은 클릭은 평소처럼 걸어갑니다."),
        ("auction", "경매장 항상 열기", "주인공이 마을에 들어가거나 가까이 가면 닫혀 있는 경매장이 열립니다. 물건은 그때 새로 뽑힙니다. 끄면 게임의 원래 주기로 돌아갑니다."),
    ])],
    [("수련·성장", [
        ("study", "비급 자질 조건 무시", "자질이 부족해도 비급을 배울 수 있습니다."),
        ("studyone", "비급 즉시 학습", "미니게임 생략"),
        ("train10", "빠른 수련", "무예를 수련할 때 얻는 숙련도에 곱할 배수입니다. (1~1000)"),
        ("trainmax", "수련 만렙", "무예를 한 번 수련하면 숙련도가 최대가 됩니다."),
        ("perfect", "완벽 참오", "참오할 때 부가 효과가 그 무예에서 나올 수 있는 최고값으로 나옵니다."),
        ("fastreal", "빠른 참오", "참오할 때 기다리는 연출 시간을 없앱니다."),
        ("pill", "경지 조건 무시", "경지보다 높은 단약과 장비를 쓸 수 있습니다."),
        ("upgrade", "돌파 성공률 100%", "약재를 쓰는 돌파가 항상 성공합니다."),
        ("heart", "도심 견고", "도심이 단단해지는 양에 곱할 배수입니다. (1~1000)"),
        ("seed", "도종 응결치 100%", "도종을 심은 뒤 응결치가 다음에 오를 때 한 번에 가득 찹니다."),
        ("luckinf", "운명 시간 무한", "좋은 운명의 남은 기간이 줄지 않습니다. 해로운 운명은 그대로 끝납니다."),
    ]), ("한글 패치", [
        ("korean", "한글 패치 적용", "게임을 켜면 오역·미번역 문구를 고칩니다. 한글 모드가 없어도 됩니다."),
    ])],
]
OPTIONS = [g for c in COLUMNS for g in c]
TUNE = ("mapspeed", "farview", "auction")      # 후킹이 아니라 주기적으로 맞추는 기능
CLICK_KEYS = {"Ctrl": 0x11, "Shift": 0x10}      # 클릭 순간이동에서 함께 누를 키
RATES = {"train10": "train_rate", "heart": "heart_rate", "view": "view_range", "bag": "bag_size"}      # 배수를 직접 넣는 기능 -> 저장 이름
START_LUCKS = [[2804, "식혼검"], [2805, "음양안"], [2806, "연화검의"], [2803, "용조영식"], [1523, "천삼재"], [1524, "지삼재"], [1720, "귀곡외문"],
               [2426, "귀곡내문"], [2002, "무성환생"]]      # 처음 골라 둔 선천 운명
LEVELS = ["1 보통", "2 어려움", "3 지옥", "4 수라", "5 잔혹 수라"]
RELICS = ["1 쌍어패", "2 호천안", "3 연요호"]
PRELOAD = ("korean", "redluck", "orangeluck", "luck9", "lockany", "relicpick")      # 세이브를 불러오기 전에도 적용하는 기능
LABEL = {k: n for _, g in OPTIONS for k, n, _ in g}
LOOPS = {"vital": (("hp", "hpMax"), ("mp", "mpMax"), ("sp", "spMax")),
         "energy": (("energy", "energyMax"), ("health", "healthMax"), ("mood", "moodMax"))}
# 외형 프리셋 목록에 보일 순서 (한 줄에 다 보이게 줄인 이름)
LOOK_SHOW = [("얼굴형", ("head",)), ("머리(앞/뒤)", ("hairFront", "hair")), ("눈썹", ("eyebrows",)), ("눈", ("eyes",)), ("코", ("nose",)),
             ("입", ("mouth",)), ("옷", ("body",)), ("모자", ("hat",)), ("등", ("back",)), ("무늬", ("mark",))]
QUALITY = ["1 회색", "2 녹색", "3 청색", "4 자색", "5 주황", "6 적색"]
GRADE_NAME = [""] + [x[2:] for x in QUALITY] + ["금색"]      # 등급 번호 -> 이름
LUCK_GRADES = ["전체"] + GRADE_NAME[:0:-1] + ["해로움", "없음"]      # 운명 탭의 등급 고르기: 높은 등급부터
ITEM_GRADES = ["전체"] + GRADE_NAME[6:0:-1] + ["없음"]      # 아이템 탭의 등급 고르기
RANKS = ["", "범품", "하품", "중품", "양품", "상품", "극품", "선품"] + ["%d품" % i for i in range(6, 0, -1)]      # 이름 앞에 붙는 품계, 낮은 것부터 ("" = 없음)
GOLD = (2804, 2805, 2806)      # 금색 선천운명: 식혼검, 음양안, 연화검의
KINDS = ["전체", "무예", "영기", "절기", "신통", "신법", "심법"]
SLOTS = {1: "경", 2: "공", 3: "식", 4: "결", 5: "록", 6: "비권", 7: "신공", 8: "대법"}      # 심법 장착 칸(심법 표의 type). 같은 칸의 심법은 하나만 장착된다
GROWTH = {"heart": "도심", "seed": "도종", "wing": "명우", "field": "규칙 영역", "elder": "신혼", "soul": "도혼"}      # 돌파로 얻는 것
ELEMENTS = {1: "도", 2: "창", 3: "검", 4: "권", 5: "장", 6: "지", 11: "화", 12: "수", 13: "뇌", 14: "풍", 15: "토", 16: "목"}      # 규칙 영역과 도혼의 속성 번호
EXTRA = {"호요": "potmon", "호천안 기술": "godeye", "기령": "sprite"}


def png(w, h, rows):
    """RGBA 픽셀(위에서부터)을 PNG로"""
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    raw = b"".join(b"\0" + rows[i:i + w * 4] for i in range(0, w * h * 4, w * 4))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw, 1)) + part(b"IEND", b"")


def check_png(size, line, mark):
    """체크 칸 그림(PNG): 속이 투명한 네모 테두리, mark 색이 있으면 V 표시. 테두리를 넘지 않게 부드럽게 그린다"""
    rgb = lambda s: tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))
    pts = [(.20 * size, .48 * size), (.43 * size, .75 * size), (.84 * size, .20 * size)]

    def away(x, y, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        k = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)))
        return ((x - a[0] - k * dx) ** 2 + (y - a[1] - k * dy) ** 2) ** .5
    out = b""
    for j in range(size):
        for i in range(size):
            x, y = i + .5, j + .5
            v = mark and max(0, min(1, size * .075 + .5 - min(away(x, y, pts[0], pts[1]), away(x, y, pts[1], pts[2]))))
            if v:
                out += bytes(rgb(mark)) + bytes([round(v * 255)])
            else:
                out += bytes(rgb(line)) + (b"\xff" if min(i, j) == 0 or max(i, j) == size - 1 else b"\0")
    return png(size, size, out)


class Ruler:
    """글자 폭을 한 번만 재고 기억해 긴 목록도 빨리 줄바꿈한다"""

    def __init__(self, font):
        self.font, self.w, self.line = font, {}, font.metrics("linespace")

    def measure(self, text):
        w, n = self.w, 0
        for c in text:
            if c not in w:
                w[c] = self.font.measure(c)
            n += w[c]
        return n


def wrap(text, width, font):
    """글자 폭을 재서 width 안에 들어가게 줄을 나눈다. 한 낱말이 너무 길면 글자 단위로 자른다"""
    if font.measure(text) <= width:
        return text
    out, cur = [], ""
    for word in text.split():
        if cur and font.measure(cur + " " + word) <= width:
            cur += " " + word
            continue
        if cur:
            out.append(cur)
        while len(word) > 1 and font.measure(word) > width:
            n = next((n for n in range(len(word) - 1, 1, -1) if font.measure(word[:n]) <= width), 1)
            out.append(word[:n])
            word = word[n:]
        cur = word
    return "\n".join(out + [cur])


class Tip:
    """마우스를 올리면 잠시 뒤 설명을 보여준다"""
    now = None      # 지금 떠 있는 설명 창

    def __init__(self, app, w, text):
        self.app, self.w, self.text, self.job = app, w, text, None
        w.bind("<Enter>", self._wait, add="+")
        for ev in ("<Leave>", "<ButtonPress>", "<Unmap>", "<Destroy>"):
            w.bind(ev, self.hide, add="+")

    def _wait(self, e=None):
        self.hide()
        self.job = self.w.after(300, self.show)

    def show(self):
        self.hide()
        c = self.app.col
        t = Tip.now = self.win = tk.Toplevel(self.w)
        t.withdraw()
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        tk.Label(t, text=self.text, bg=c["card"], fg=c["fg"], font=(FONT, 11), justify="left", wraplength=420, padx=10, pady=6,
                 highlightthickness=1, highlightbackground=c["line"]).pack()
        t.update_idletasks()
        r = self.app.root
        x, low, high = self._place()      # 왼쪽, 아래에 띄울 때의 위쪽 끝, 위에 띄울 때의 아래쪽 끝
        x = min(x, r.winfo_rootx() + r.winfo_width() - t.winfo_reqwidth() - 8)
        y = low if low + t.winfo_reqheight() <= r.winfo_rooty() + r.winfo_height() else max(high - t.winfo_reqheight(), 0)
        t.geometry("+%d+%d" % (max(x, r.winfo_rootx()), y))
        t.deiconify()

    def _place(self):
        y = self.w.winfo_rooty()
        return self.w.winfo_rootx() + 12, y + self.w.winfo_height() + 4, y - 4

    def hide(self, e=None):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if Tip.now:
            Tip.now.destroy()
            Tip.now = None


class Settings:
    """바뀔 때마다 즉시 저장한다 (강제 종료 대비, 임시 파일로 안전하게 교체)"""

    def __init__(self):
        self.d = {"options": {}, "geometry": "", "speed_on": False, "speed": 2.0, "tab": 0, "count": 1, "drop_rate": 100.0, "mod_only": {},
                  "kind": "전체", "grade": "내 경지", "quality": QUALITY[5], "extra": "호요", "npc_view": NPC_VIEWS[0],
                  "theme": "블랙", "auto_update": True, "map_speed": 6.0, "train_rate": 10, "heart_rate": 10, "view_range": 20, "bag_size": 300, "view_base": None, "far_view": 3.0, "money": "100000", "level": LEVELS[0], "relic": RELICS[1],
                  "intimacy": "1000", "pisces": "10", "start_lucks": START_LUCKS, "picker": "", "npc_learn": True, "school": "전체", "item_group": "전체", "item_sub": "전체", "item_realm": "전체", "item_grade": "전체", "break_set": "", "click_key": "Ctrl",
                  "luck_group": "전체", "luck_grade": "전체", "sort": {}, "split": {}, "chooser": "", "guide_goal": "", "guide_watch": True, "seen_version": ""}
        self.fresh = not os.path.exists(STATE)      # 처음 쓰는 사람
        try:
            with open(STATE, encoding="utf-8") as f:
                self.d.update(json.load(f))
        except (OSError, ValueError):
            pass
        self.d["start_lucks"] = self._lucks(self.d["start_lucks"])
        v = self.d["sort"] if isinstance(self.d["sort"], dict) else {}
        self.d["sort"] = {k: x for k, x in v.items() if isinstance(x, list) and len(x) == 2 and type(x[0]) is int and type(x[1]) is bool}

    @staticmethod
    def _lucks(v):
        """선천 운명을 [[번호, 이름, 등급, 설명]]으로 맞춘다. 이전 버전은 번호만 쉼표로, 또는 앞의 일부만 저장했다"""
        known = dict(START_LUCKS)      # 기본 운명은 적색 아니면 금색. 모르는 등급과 설명은 게임에서 읽을 때 채운다
        if isinstance(v, str):
            v = [[i, known.get(i, "운명 %d" % i)] for i in dict.fromkeys(int(x) for x in re.findall(r"-?\d+", v))]
        kinds = (int, str, int, str)
        if not isinstance(v, list) or not all(isinstance(x, list) and 2 <= len(x) <= 4 and all(type(a) is k for a, k in zip(x, kinds)) for x in v):
            v = [list(x) for x in START_LUCKS]
        v = [x + [6 if x[0] in known else 0, ""][len(x) - 2:] for x in v[:9]]
        return [[i, n, 7 if i in GOLD else g, d] for i, n, g, d in v]      # 이전 버전은 금색을 적색으로 저장했다

    def set(self, k, v):
        if self.d.get(k) == v:
            return
        self.d[k] = v
        self.save()

    def save(self):
        try:
            with open(STATE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.d, f, ensure_ascii=False, indent=1)
            os.replace(STATE + ".tmp", STATE)
        except OSError:
            pass


class Looks:
    """외형 프리셋 목록. 바뀔 때마다 즉시 저장한다. 항목: {name, sex, parts, no, y, saved}"""
    KEY = "looks"

    @staticmethod
    def path():
        return LOOK_FILE

    @staticmethod
    def fits(x):
        return (isinstance(x["name"], str) and x["sex"] in SEX and set(x["parts"]) == {k for k, _ in LOOKS} and set(x["y"]) <= set(LOOK_Y)
                and all(type(v) is int for g in ("parts", "no", "y") for v in x[g].values()))

    def __init__(self):
        self.d, path = [], self.path()
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)[self.KEY]
            if not all([self.fits(x) for x in d]):
                raise ValueError
            self.d = d
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            try:                              # 읽지 못한 파일은 덮어쓰지 않고 따로 남긴다
                os.replace(path, path + ".bad")
            except OSError:
                pass

    def save(self):
        """저장에 성공했는지"""
        try:
            path = self.path()
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({self.KEY: self.d}, f, ensure_ascii=False, indent=1)
            os.replace(path + ".tmp", path)
            return True
        except OSError:
            return False

    def find(self, name):
        return next((x for x in self.d if x["name"] == name), None)


class Builds(Looks):
    """장착한 무예·심법 구성. 항목: {name, unit, saved, worn}. unit: 인물의 고유 ID (주인공도 세이브마다 다르다), worn: [[칸 이름, 종류, 칸 번호, 고유 ID, 무예 번호, 보여 줄 글]]"""
    KEY = "builds"

    @staticmethod
    def path():
        return BUILD_FILE

    @staticmethod
    def fits(x):
        return all(isinstance(x[k], str) for k in ("name", "unit", "saved")) and all([type(v) for v in r] == [str, int, int, str, int, str] for r in x["worn"])

    def of(self, unit):
        return [x for x in self.d if x["unit"] == unit]


class Toast:
    """화면 오른쪽 아래에 잠깐 떴다 사라지는 알림. 게임의 입력을 빼앗지 않는다"""
    now = None

    def __init__(self, app, title, text, click):
        if Toast.now:
            Toast.now.close()
        c, w = app.col, tk.Toplevel(app.root)
        Toast.now, self.w = self, w
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=c["acc"])
        f = tk.Frame(w, bg=c["card"], padx=16, pady=12)
        f.pack(padx=2, pady=2)
        tk.Label(f, text=title, bg=c["card"], fg=c["acc"], font=(FONT, 13, "bold"), justify="left").pack(anchor="w")
        tk.Label(f, text=text, bg=c["card"], fg=c["fg"], font=(FONT, 11), justify="left", wraplength=420).pack(anchor="w", pady=(6, 0))
        w.update_idletasks()
        u = ctypes.windll.user32
        h = u.GetParent(w.winfo_id()) or w.winfo_id()
        u.SetWindowLongW(h, -20, u.GetWindowLongW(h, -20) | 0x08000000)      # WS_EX_NOACTIVATE
        r = (ctypes.c_long * 4)()
        u.SystemParametersInfoW(48, 0, r, 0)      # 작업 표시줄을 뺀 화면
        w.geometry("+%d+%d" % (r[2] - w.winfo_reqwidth() - 16, r[3] - w.winfo_reqheight() - 16))
        w.deiconify()
        for x in (f, *f.winfo_children()):
            x.bind("<Button-1>", lambda e: (self.close(), click()))
        self.job = w.after(12000, self.close)

    def close(self):
        if Toast.now is self:
            Toast.now = None
        if self.w.winfo_exists():
            self.w.after_cancel(self.job)
            self.w.destroy()


NPC_VIEWS = ["월드", "대화·이벤트"]
SEX = {1: "남", 2: "여"}
NAME_MAX = 12      # 성과 이름 각각의 글자 수
NONAME = "(이름 없음)"


def full_name(r):
    """월드 추가 NPC의 성+이름"""
    return ((r[1] if r[1] != NONAME else "") + r[2]).strip() or NONAME


class RowTip(Tip):
    """목록에서 마우스가 가리키는 줄의 설명을 보여준다. text_of: 원본 행 -> 설명"""

    def __init__(self, app, tree, text_of):
        super().__init__(app, tree, "")
        self.text_of, self.row, self.at = text_of, None, (0, 0)
        tree.bind("<Motion>", self._move, add="+")
        tree.bind("<MouseWheel>", self.hide, add="+")

    def _wait(self, e=None):
        pass      # 목록에 들어왔을 때가 아니라 줄이 바뀔 때 띄운다

    def _move(self, e):
        self.at = e.x_root, e.y_root
        it = self.w.identify_row(e.y) if self.w.identify_region(e.x, e.y) == "cell" else ""
        if it == self.row:
            return
        self.hide()
        self.row = it
        r = self.app.rows.get(str(self.w), {}).get(it)
        if r:
            self.text = self.text_of(r)
            self.job = self.w.after(300, self.show)

    def show(self):
        row = self.row
        super().show()
        self.row = row

    def _place(self):
        return self.at[0] + 14, self.at[1] + 20, self.at[1] - 12

    def hide(self, e=None):
        self.row = None
        super().hide(e)


GOAL_NEXT = "다음 돌파"
GUIDE_ATTRS = (("공법 자질", ("basisBlade", "basisSpear", "basisSword", "basisFist", "basisPalm", "basisFinger")),
               ("영근 자질", ("basisFire", "basisFroze", "basisThunder", "basisWind", "basisEarth", "basisWood")),
               ("기예", ("refineElixir", "refineWeapon", "geomancy", "symbol", "herbal", "mine")))


class Flow(ttk.Frame):
    """작은 칸들을 왼쪽부터 늘어놓고, 너비가 모자라면 다음 줄로 넘긴다"""

    def __init__(self, parent):
        super().__init__(parent)
        self.items, self.wide = [], 0
        self.bind("<Configure>", lambda e: e.width != self.wide and self.lay(e.width))

    def add(self, w):
        self.items.append(w)

    def lay(self, wide=0):
        self.wide = wide or self.wide or self.winfo_width()
        if self.wide < 50:      # 아직 화면에 놓이지 않았다. 놓이면 다시 불린다
            self.wide = 0
            return
        x = y = high = 0
        for w in self.items:
            a, b = w.winfo_reqwidth(), w.winfo_reqheight()
            if x and x + a > self.wide:
                x, y, high = 0, y + high + 6, 0
            w.place(x=x, y=y)
            x, high = x + a + 6, max(high, b)
        self.configure(height=max(y + high, 1))


class Worker(threading.Thread):
    """게임과의 통신은 모두 이 스레드에서 처리해 화면이 멈추지 않게 한다"""

    def __init__(self, post, note=lambda s, e=None: None):
        super().__init__(daemon=True)
        self.post, self.note = post, note      # note: 진단 기록
        self.q = queue.Queue()
        self.eng = Engine(log=lambda s: post("log", s))
        self.want = {}
        self.drop_rate = 100.0
        self.drop_applied = None
        self.rates, self.rates_applied = (10, 10, 20, 300), None
        self.speed = None          # None=끔
        self.speed_dirty = False
        self.applied = {}
        self.failed = set()
        self.ready_since = None
        self.names_done = False
        self.korean = None         # 한글 교정 문구 (처음 쓸 때 읽음)
        self.stop = False
        self.last_err = ""
        self.last_speed = 0.0
        self.guarded = False       # 보스용 이펙트 오류 막기를 켰는지
        self.healed = False        # 연결한 뒤 멈춘 타이머를 확인했는지
        self.marks, self.still, self.watch_at, self.told_at = {}, 0, 0.0, 0.0      # 타이머 지켜보기: 지난 값, 안 변한 횟수, 다음에 볼 때, 알림 창을 띄운 때
        self.my_grade, self.grade_at = 1, 0.0        # 주인공 경지 (설명의 수치를 계산할 때 씀)
        self.quit_at = 0.0      # 게임이 꺼진 시각
        self.left = False      # 세이브에서 나갔다가 아직 다시 들어오지 않음
        self.on_fates, self.fates_at = None, 0.0     # 고른 운명의 설명을 모를 때 목록을 받아 갈 함수
        self.map_speed, self.far_view, self.tuned = 6.0, 3.0, False      # tuned: 지도 값을 바꿔 둔 상태
        self.month, self.month_at = None, 0.0      # 마지막으로 본 달 (None이면 아직 모름)
        self.click_key, self.auction_at = 0x11, 0.0      # auction_at: 경매장을 다음에 볼 시각

    def do(self, fn, done=None):
        self.q.put((fn, done, sys._getframe(1).f_code.co_name))      # 부른 함수 이름은 진단 기록용

    def run(self):
        nxt = 0.0
        while not self.stop:
            try:
                fn, done, name = self.q.get(timeout=max(0.02, nxt - time.time()))
                try:
                    self.note("동작: %s" % name)
                    r = fn()
                    if done:
                        self.post("call", (done, r))
                except TrainerError as e:
                    self.note("동작 실패: " + name, e)
                    self.post("error", str(e))
                except Exception as e:
                    self.note("동작 실패: " + name, e)
                    self.post("error", "예상하지 못한 오류: %r" % e)
            except queue.Empty:
                pass
            if time.time() >= nxt:
                try:
                    self.tick()
                    self.last_err = ""
                except TrainerError as e:
                    if str(e) != self.last_err:
                        self.last_err = str(e)
                        self.note("주기 작업", e)
                        self.post("log", str(e))
                except Exception as e:
                    if repr(e) != self.last_err:
                        self.last_err = repr(e)
                        self.note("주기 작업", e)
                        self.post("log", "오류: %r" % e)
                nxt = time.time() + 0.3
        if self.speed_dirty and self.eng.check_alive():
            try:
                self.eng.set_time_scale(1.0)
            except TrainerError:
                pass
        self.eng.detach()

    def fates(self):
        """선천운명 목록: [(번호, 이름, 설명, 모드, 등급)]. 세이브를 불러오기 전에도 읽을 수 있다"""
        idx = ModIndex(find_game(find_pid()))
        rows = self.eng.load_names()["lucks"]
        return [(i, clean(a), clean(self.eng.values.text(b)), idx.tag(TABLES["lucks"][5], i, k), x[1]) for i, a, b, k, x in rows if x[0] == 1 and a != NONAME]

    def _korean(self, on):
        """한글 패치를 켜고 끈다. 게임의 문구 표가 아직 준비되지 않았으면 False (다음 차례에 다시 시도)"""
        if self.korean is None:
            try:
                with open(KOREAN, encoding="utf-8") as f:
                    d = json.load(f)
                self.korean = d["base"] + d["mods"]
            except (OSError, ValueError, KeyError) as x:
                raise TrainerError("한글 문구 파일(korean.json)을 읽지 못했습니다.") from x
        n = self.eng.set_korean(self.korean, on)
        if n is None:
            return False
        if n or not self.applied.get("korean"):
            self.post("log", "한글 패치: 문구 %d개를 %s" % (n, "고쳤습니다" if on else "원래대로 되돌렸습니다") if n else "한글 패치: 이미 적용되어 있습니다" if on else "한글 패치: 되돌릴 문구가 없습니다")
        return True

    def _apply(self, keys):
        """체크 상태가 바뀐 기능을 켜고 끈다"""
        e = self.eng
        for k in keys:
            on = bool(self.want.get(k))
            if k in TUNE:
                continue
            if k in LOOPS:
                if on:
                    e.fill(LOOPS[k])
            elif on != self.applied.get(k, False) and not (on and k in self.failed):
                try:
                    if k == "korean":
                        if self._korean(on):
                            self.applied[k] = on
                            self.names_done = False      # 이름이 바뀌었을 수 있으니 목록을 다시 읽어 게임과 맞춘다
                        continue
                    e.set_flag(k, on)
                    self.applied[k] = on
                    self.post("log", "%s %s" % (LABEL[k], "켜짐" if on else "꺼짐"))
                except TrainerError as x:
                    self.failed.add(k)
                    self.post("log", "%s 적용 실패: %s" % (LABEL[k], x))
            if not on:
                self.failed.discard(k)

    def _watch_timers(self, now):
        """게임 타이머가 멈추면 (느려짐·조작 막힘) 되살리고 알린다. 평소에는 2초마다 읽기만 한다"""
        e = self.eng
        if self.healed:
            if now < self.watch_at:
                return
            self.watch_at = now + 2
            try:
                new = e.timer_marks()
            except TrainerError:
                new = {}      # 게임이 목록을 바꾸는 중이면 다음에 다시
            both = [t for t in new if t in self.marks]
            self.still = self.still + 1 if both and all(new[t] == self.marks[t] for t in both) else 0
            self.marks = new
            if self.still < 2:
                return
        self.healed, self.still = True, 0
        try:
            r = e.heal_timers()      # 프레임이 나아가는데도 멈춰 있는지 다시 확인한 뒤에만 고친다
        except TrainerError as x:    # 최소화했거나 불러오는 중이라 게임이 쉬는 것
            self.note("타이머 확인을 미룸", x)
            self.watch_at = now + 15
            return
        if r is None:
            self.watch_at = float("inf")      # 다시 연결할 때까지 시도하지 않는다
            self.post("error", "게임 내부 오류로 타이머가 멈췄습니다. 안전하게 되살릴 수 없는 상태입니다.\n저장하지 말고 게임을 다시 켜 주세요.")
        elif r:
            self.post("log", "멈춘 게임 타이머를 되살렸습니다.")
            if now - self.told_at > 60:
                self.told_at = now
                self.post("error", "게임 내부 오류로 타이머가 멈춰 있어서 되살렸습니다.\n\n화면이나 전투가 여전히 이상하면 저장하지 말고 게임을 다시 켜 주세요.")

    def tick(self):
        e = self.eng
        on = getattr(e, "attached", False)
        if not e.check_alive():
            if on:
                self.quit_at = time.time()
            self.applied, self.failed, self.drop_applied, self.rates_applied = {}, set(), None, None
            self.ready_since, self.names_done, self.speed_dirty, self.tuned = None, False, False, False
            self.healed, self.marks, self.still, self.watch_at = False, {}, 0, 0.0
            self.guarded, self.month = False, None
            if time.time() - self.quit_at < 5:      # 꺼지는 중인 게임에 다시 붙으려다 연결 오류를 내지 않게
                self.post("status", ("off", "게임을 기다리는 중 (게임 실행 후 약 20초 뒤 연결)"))
                return
            try:
                ok = e.attach()
            except TrainerError:
                self.post("status", ("bad", "연결 실패"))
                raise
            if not ok:
                self.post("status", ("off", "게임을 기다리는 중 (게임 실행 후 약 20초 뒤 연결)"))
                return
            self.post("log", "게임에 연결했습니다.")
        self._apply(PRELOAD)
        if self.on_fates and time.time() >= self.fates_at:
            self.fates_at = time.time() + 5       # 게임이 아직 준비 중이면 5초 뒤 다시
            try:
                rows = self.fates()
            except TrainerError:
                rows = []
            if rows:
                self.post("call", (self.on_fates, rows))
                self.on_fates = None
        if not e.refresh_player():
            if self.ready_since is not None:
                self.post("leave", None)      # 세이브에서 나감
                self.left = True
            self.ready_since = self.month = None
            self.post("status", ("wait", "연결됨 · 세이브를 불러오면 기능이 적용됩니다"))
            return
        now = time.time()
        if self.ready_since is None:
            self.ready_since = now
        if now - self.ready_since < 2.0:      # 불러온 직후 안정될 때까지 대기
            return
        self.post("status", ("on", "연결됨 · 적용 중"))
        if not self.guarded:
            self.guarded = True
            try:
                e.set_flag("floorfix", True)
                self.post("log", "보스용 이펙트 오류 막기 켜짐")
            except TrainerError as x:
                self.note("보스용 이펙트 오류 막기 실패", x)
        self._watch_timers(now)
        if self.drop_applied != self.drop_rate:
            v = self.drop_rate
            e.set_drop_rate(v)
            self.drop_applied = v
        if self.rates_applied != self.rates:
            v = self.rates
            e.set_rates(*v)
            self.rates_applied = v
        self._apply(k for k in LABEL if k not in PRELOAD)
        if self.applied.get("clicktp"):
            e.set_click_key(self.click_key)
            p = e.take_click()
            if p:
                e.teleport(*p)
                self.post("log", "(%d, %d) 위치로 이동했습니다." % p)
        fast, far, sale = (bool(self.want.get(k)) for k in TUNE)
        if sale and now >= self.auction_at:
            self.auction_at = now + 1
            try:
                if e.keep_auction():
                    self.post("log", "경매장을 열었습니다.")
            except TrainerError as x:      # 지도를 옮기는 중 등. 다른 기능은 계속하고 잠시 뒤 다시 본다
                self.auction_at = now + 15
                self.note("경매장 열기를 미룸", x)
        if fast or far or self.tuned:           # 지도를 새로 열면 기본값으로 돌아가므로 계속 맞춘다
            if e.tune_map(self.map_speed if fast else None, self.far_view if far else None):
                self.tuned = fast or far
        if now - self.last_speed > 0.9:
            self.last_speed = now
            if self.speed:
                self.speed_dirty = True
                e.set_time_scale(self.speed)
            elif self.speed_dirty:
                e.set_time_scale(1.0)
                self.speed_dirty = False
        if self.left and self.names_done:
            self.post("enter", None)
        self.left = False
        if not self.names_done:
            self.names_done = True
            if self.applied.get("korean"):      # 나중에 읽힌 모드 문구까지 한 번 더 확인
                self._korean(True)
            d = e.load_names(lambda s: self.post("log", s))
            idx = ModIndex(find_game(find_pid()))
            # (id, 이름, 설명, 모드 이름, 숫자 필드들)
            rows = {t: [(i, clean(a), clean(b), idx.tag(TABLES[t][5], i, k), x) for i, a, b, k, x in rs] for t, rs in d.items()}
            self.post("names", (rows, dict(e.grade_names), idx))
            try:
                v = e.player_view()
                if 0 < v[0] <= 100:
                    self.post("view", v)
            except TrainerError:
                pass      # 설명에 쓰는 값일 뿐이라 못 읽어도 그대로 둔다
        if now - self.grade_at > 2:      # 돌파하면 설명의 수치도 새 경지에 맞춘다
            self.grade_at = now
            g = e.player_grade()
            if g != self.my_grade:
                self.my_grade = g
                self.post("mygrade", g)
        if now >= self.month_at:
            self.month_at = now + 1
            try:
                v = e.month()
            except TrainerError as x:      # 화면을 옮기는 중 등
                self.month_at = now + 15
                self.note("달 확인을 미룸", x)
                return
            if v is not None and v != self.month:
                self.month, first = v, self.month is None
                self.post("month", first)      # first: 세이브를 불러온 뒤 처음 본 달


class App:
    def __init__(self, root):
        self.root = root
        self.st = Settings()
        self.msgs = queue.Queue()
        self.diary, self.noted = Diary(DATA), ""
        self.diary.catch(root)
        self.diary.write("===== 트레이너 v%s%s 시작" % (updater.current(HERE), " (EXE)" if updater.FROZEN else ""))
        threading.Thread(target=updater.clean_old, daemon=True).start()
        self.worker = Worker(self._post, lambda s, e=None: self.diary.error(s, e) if e else self.diary.write(s))
        self.items, self.lucks, self.names = [], [], {}
        self.list_font = Ruler(tkfont.Font(root=root, font=(FONT, 12)))
        self.gtrees, self.splits = [], []      # 등급 색을 쓰는 목록들, 경계를 끌 수 있는 칸들
        self.prof, self.prof_uid, self.minfo, self.prof_job = None, None, {}, None      # 인물의 장착·운명, 그 인물, 읽은 무예 설명 {(인물, 무예 고유 ID): 내용}
        self.chooser = None
        self.picker = self.picker_job = None      # 선천 운명을 고르는 창
        self.data, self.grade_names, self.mods = {}, {}, None
        self.my_grade = 1
        self.martial, self.npcs, self.places, self.rows = [], [], [], {}
        self.martial_by, self.item_by = {}, {}      # (종류, 무예 번호) -> 행, 아이템 번호 -> 행
        self.to, self.to_text = ("", ""), tk.StringVar(value="주인공")      # 아이템·운명·비급을 받을 사람 = 인물 탭에서 고른 인물 (고유 ID, 이름). 비면 주인공
        self.people, self.person, self.face_job = [], None, None      # person: 인물 탭에서 고른 인물의 ID (주인공은 빈 글자)
        self.added = {}
        self.geo_job = None
        self.state = "off"            # 연결 상태
        self.launched = 0.0           # 게임 실행 버튼을 누른 시각
        self.updating = self.restart = False
        root.title("귀곡팔황 트레이너 v%s made by 서원직" % updater.current(HERE))
        root.minsize(MIN_W, MIN_H)
        self._style()
        self._build()
        self._restore_geometry()
        root.bind("<Configure>", self._on_configure)
        root.bind_class("TCombobox", "<MouseWheel>", self._wheel)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._sync()
        b = self.st.d["view_base"]
        if isinstance(b, list) and len(b) == 2 and all(type(x) is int for x in b):
            self._show_view(b)
        self.worker.start()
        root.after(60, self._pump)
        root.after(300, lambda: self._auto_update(True))
        root.after(600, self._show_changes)

    # ---------------- 화면
    def _style(self):
        c = self.col = THEMES.get(self.st.d["theme"], THEMES["블랙"])
        bg, card, fg, sub, acc, btn, sel = (c[k] for k in ("bg", "card", "fg", "sub", "acc", "btn", "sel"))
        s = ttk.Style()
        s.theme_use("clam")
        self.root.configure(bg=bg)
        f, small = (FONT, 12), (FONT, 11)
        self.root.option_add("*TCombobox*Listbox.font", "{%s} 12" % FONT)
        self.root.option_add("*TEntry.font", "{%s} 12" % FONT)
        self.root.option_add("*TCombobox.font", "{%s} 12" % FONT)
        s.configure(".", background=bg, foreground=fg, font=f, fieldbackground=card, bordercolor=c["line"],
                    lightcolor=bg, darkcolor=bg, troughcolor=bg, arrowcolor=fg, insertcolor=fg)
        s.configure("Sub.TLabel", foreground=sub, font=small)
        s.configure("Head.TLabel", foreground=acc, font=(FONT, 14, "bold"))
        s.configure("TButton", background=btn, padding=(12, 5))
        s.map("TButton", background=[("disabled", bg), ("active", c["btn2"])], foreground=[("disabled", sub)])
        s.configure("Go.TButton", background=sel, foreground="#ffffff", font=(FONT, 12, "bold"))
        s.map("Go.TButton", background=[("disabled", btn), ("active", c["btn2"])], foreground=[("disabled", sub), ("active", fg)])
        s.configure("Small.TButton", padding=(8, 2), font=small)
        s.configure("TNotebook", background=bg, borderwidth=0)
        s.configure("TNotebook.Tab", background=btn, padding=(24, 10), lightcolor=c["line"], font=(FONT, 13, "bold"))
        s.map("TNotebook.Tab", background=[("selected", sel), ("active", c["btn2"])], foreground=[("selected", "#ffffff")], lightcolor=[("selected", sel)],
              padding=[("selected", (24, 10))])      # 선택한 탭이 작아지는 기본 모양 방지
        s.configure("Treeview", background=card, fieldbackground=card, foreground=fg, rowheight=32)
        s.configure("Treeview.Heading", background=btn, foreground=fg, font=(FONT, 12, "bold"), padding=(4, 4))
        s.map("Treeview.Heading", background=[("active", c["btn2"])])
        s.map("Treeview", background=[("selected", sel)], foreground=[("selected", "#ffffff")])
        s.map("TCombobox", fieldbackground=[("readonly", card)], foreground=[("readonly", fg)], background=[("readonly", btn)],
              selectbackground=[("readonly", card)], selectforeground=[("readonly", fg)])
        n = max(16, round(self.root.tk.call("tk", "scaling") * 14))
        png = [check_png(n, c["sub"], m) for m in ("", c["check"])]      # 빈 칸, 빨간 V
        if hasattr(self, "marks"):
            for im, d in zip(self.marks, png):
                im.configure(data=d)
        else:
            self.marks = [tk.PhotoImage(master=self.root, data=d) for d in png]
            s.element_create("Mark.indicator", "image", self.marks[0], ("selected", self.marks[1]), width=n + 8, sticky="w")
        s.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Mark.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})])
        s.map("TCheckbutton", background=[("active", bg)])
        s.configure("Small.TCheckbutton", font=small)
        s.configure("Vertical.TScrollbar", background=c["bar"], troughcolor=card)
        s.map("Vertical.TScrollbar", background=[("disabled", card), ("active", c["bar2"])])
        self.root.option_add("*TCombobox*Listbox.background", card)
        self.root.option_add("*TCombobox*Listbox.foreground", fg)

    def _set_theme(self):
        """저장하고 켜 둔 상태에서 바로 바꾼다"""
        self.st.set("theme", self.theme.get())
        self._style()
        self._repaint(self.root)
        self.dot.configure(fg=self.col[self.state])
        self.face_box.configure(bg=self.col["card"], fg=self.col["sub"])
        self._show_start()
        self.gtrees = [x for x in self.gtrees if x.winfo_exists()]
        for x in self.gtrees:
            self._grade_tags(x)
        self._draw_profile()
        self._fill_guide()

    def _repaint(self, w):
        """ttk 스타일이 닿지 않는 위젯의 색"""
        for x in w.winfo_children():
            if isinstance(x, (tk.Canvas, tk.Label, tk.Toplevel)) and not isinstance(x, ttk.Label):
                x.configure(bg=self.col["bg"])
            elif isinstance(x, tk.PanedWindow):
                x.configure(bg=self.col["line"])
            elif isinstance(x, ttk.Combobox):
                pop = self.root.tk.call("ttk::combobox::PopdownWindow", x)
                self.root.tk.call("%s.f.l" % pop, "configure", "-background", self.col["card"], "-foreground", self.col["fg"])
            self._repaint(x)

    def _build(self):
        top = ttk.Frame(self.root, padding=(14, 10, 14, 4))
        top.pack(fill="x")
        self.dot = tk.Label(top, text="●", bg=self.col["bg"], fg=self.col["off"], font=(FONT, 15))
        self.dot.pack(side="left")
        self.status = ttk.Label(top, text="시작하는 중")
        self.status.pack(side="left", padx=6)
        right = ttk.Frame(top)
        right.pack(side="right")
        self.run_btn = ttk.Button(right, text="▶ 게임 실행", style="Go.TButton", command=self._run_game)
        self.run_btn.pack(side="left", padx=(0, 12))
        ttk.Label(right, text="테마").pack(side="left")
        self.theme = tk.StringVar(value=self.st.d["theme"] if self.st.d["theme"] in THEMES else "블랙")
        self._combo(right, self.theme, list(THEMES), 6, self._set_theme)
        foot = ttk.Frame(self.root, padding=(14, 4, 14, 8))
        foot.pack(side="bottom", fill="x")
        ttk.Button(foot, text="업데이트 확인", style="Small.TButton", command=lambda: self._check_update(True)).pack(side="right")
        b = ttk.Button(foot, text="진단 로그 저장", style="Small.TButton", command=self._save_diary)
        b.pack(side="right", padx=(0, 8))
        Tip(self, b, "오류가 났을 때 원인을 찾을 수 있도록 트레이너와 게임의 기록을 파일 하나로 저장합니다. 이메일·계정 이름은 지우고, 어디로도 보내지 않습니다.")
        self.auto = tk.BooleanVar(value=bool(self.st.d["auto_update"]))
        ttk.Checkbutton(foot, text="자동 업데이트", variable=self.auto, style="Small.TCheckbutton",
                        command=lambda: self.st.set("auto_update", self.auto.get())).pack(side="right", padx=8)
        self.logv = ttk.Label(foot, style="Sub.TLabel", anchor="w")
        self.logv.pack(side="left", fill="x", expand=True)
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=12, pady=4)
        self._tab_options()
        self._tab_attrs()
        self._tab_items()
        self._tab_lucks()
        self._tab_martial()
        self._tab_npc()
        self._tab_etc()
        self._tab_looks()
        self._tab_growth()
        self._tab_guide()
        try:
            self.nb.select(int(self.st.d["tab"]))
        except (tk.TclError, ValueError, TypeError):
            pass
        self.nb.bind("<<NotebookTabChanged>>", self._tab_changed)

    def _tab_options(self):
        p = ttk.Frame(self.nb, padding=(14, 12, 6, 12))
        self.nb.add(p, text="기능")
        self.vars, self.rates, self.tips = {}, {}, {}
        head = lambda col, t: ttk.Label(col, text=t, style="Head.TLabel").pack(anchor="w", pady=(0 if not col.winfo_children()[1:] else 16, 4))
        pw, panes = self._split(p, "options", len(COLUMNS) + 1, low=140)
        pw.pack(fill="both", expand=True)
        cols = [ttk.Frame(x) for x in panes]
        for c, col in enumerate(cols):
            col.pack(anchor="nw", padx=(10 if c else 0, 6))
        for col, groups in zip(cols, COLUMNS):
            for title, group in groups:
                head(col, title)
                for k, name, desc in group:
                    v = self.vars[k] = tk.BooleanVar(value=bool(self.st.d["options"].get(k)))
                    row = ttk.Frame(col)
                    row.pack(anchor="w", pady=(5, 0))
                    cb = ttk.Checkbutton(row, text=name, variable=v, command=self._option_changed)
                    cb.pack(side="left")
                    self.tips[k] = Tip(self, cb, desc)
                    if k == "drop":
                        self.drop = tk.StringVar(value="%g" % self.st.d["drop_rate"])
                        ttk.Entry(row, textvariable=self.drop, width=5).pack(side="left", padx=(8, 4))
                        ttk.Label(row, text="%").pack(side="left")
                        self.drop.trace_add("write", lambda *a: self._drop_changed())
                    elif k in RATES:
                        r = self.rates[k] = tk.StringVar(value=str(self.st.d[RATES[k]]))
                        if k in ("view", "bag"):
                            ttk.Combobox(row, textvariable=r, width=4, values=["10", "20", "30"] if k == "view" else ["200", "300", "500"]).pack(side="left", padx=(8, 4))
                        else:
                            ttk.Entry(row, textvariable=r, width=5).pack(side="left", padx=(8, 4))
                        ttk.Label(row, text="칸" if k in ("view", "bag") else "배").pack(side="left")
                        r.trace_add("write", lambda *a, k=k: self._rate_changed(k))
                    elif k == "mapspeed":
                        self.map_speed = tk.StringVar(value="%g" % self.st.d["map_speed"])
                        b = ttk.Combobox(row, textvariable=self.map_speed, width=4, values=["6", "12", "20"])
                        b.pack(side="left", padx=8)
                        self.map_speed.trace_add("write", lambda *a: self._map_speed_changed())
                    elif k == "clicktp":
                        self.click_key = tk.StringVar(value=self.st.d["click_key"] if self.st.d["click_key"] in CLICK_KEYS else "Ctrl")
                        self._combo(row, self.click_key, list(CLICK_KEYS), 5, lambda: (self.st.set("click_key", self.click_key.get()), self._sync()))
                        ttk.Label(row, text="+ 클릭").pack(side="left")
                    elif k == "farview":
                        self.far_view = tk.StringVar(value="%g" % self.st.d["far_view"])
                        ttk.Combobox(row, textvariable=self.far_view, width=4, values=["2", "3", "5"]).pack(side="left", padx=(8, 4))
                        ttk.Label(row, text="배").pack(side="left")
                        self.far_view.trace_add("write", lambda *a: self._far_view_changed())
                if title.startswith("캐릭터 생성"):
                    self.start_names = ttk.Frame(col)
                    self.start_names.pack(anchor="w", padx=4, pady=(10, 0))
                    self._show_start()
                    row = ttk.Frame(col)
                    row.pack(anchor="w", pady=(5, 0))
                    self._act(row, "선천 운명 고르기", self._pick_start, "시작할 때 나오게 할 선천운명을 이름으로 고릅니다. (최대 9개)", "left")
                    self._act(row, "선천 운명 선택", self._set_start_lucks,
                              "위에 적힌 선천운명을 캐릭터 생성 화면에 모두 고정합니다. 누른 뒤 주사위를 굴리면 나옵니다.", "left")
                    self._act(col, "선천 운명 선택 취소", self._cancel_start_lucks,
                              "고정을 모두 풀어 주사위를 다시 자유롭게 굴립니다. 위에 골라 둔 운명은 그대로 남습니다.")
        col = cols[-1]
        head(col, "속도·영석")
        sp = ttk.Frame(col)
        sp.pack(anchor="w", pady=(5, 0))
        self.speed_on = tk.BooleanVar(value=bool(self.st.d["speed_on"]))
        self.speed = tk.StringVar(value=str(self.st.d["speed"]))
        cb = ttk.Checkbutton(sp, text="게임 속도", variable=self.speed_on, command=self._speed_changed)
        cb.pack(side="left")
        Tip(self, cb, "게임 전체의 속도입니다. 0.1배에서 10배까지 넣을 수 있고, 1보다 작으면 느려집니다.")
        cb = ttk.Combobox(sp, textvariable=self.speed, width=4, values=["0.3", "0.5", "1.5", "2.0", "3.0", "5.0"])
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._speed_changed())
        cb.bind("<KeyRelease>", lambda e: self._speed_changed())
        ttk.Label(sp, text="배").pack(side="left")
        row = ttk.Frame(col)
        row.pack(anchor="w", pady=(6, 0))
        self.money = self._kept(row, "money", 10, "left")
        self._act(row, "영석 추가", self._add_money, "왼쪽에 적은 만큼 영석을 가방에 넣습니다.", "left")
        head(col, "바로 실행")
        e = self.worker.eng
        run = lambda fn, msg: lambda: self.worker.do(fn, lambda r: self.say(msg(r) if callable(msg) else msg))
        for name, fn, desc in (
                ("지도 전체 공개", self._open_map, "가려진 지도를 모두 밝힙니다."),
                ("가까운 전송진 열기", run(e.open_transfer, "전송진을 열었습니다."), "가장 가까운 마을의 전송진을 지금 자리에서 엽니다."),
                ("창고 열기", run(e.open_storage, "창고를 열었습니다."), "주인공의 창고를 지금 자리에서 엽니다."),
                ("경매장 즉시 갱신", run(e.refresh_auctions, lambda n: "경매장 %d곳의 물건을 새로 뽑았습니다." % n), "모든 마을 경매장의 물건을 새로 뽑습니다."),
                ("해로운 운명 제거", run(e.clear_bad_lucks, lambda n: "해로운 운명 %d개를 없앴습니다." % n if n else "없앨 해로운 운명이 없습니다."),
                 "내상·중독·저주 같은 해로운 상태를 없앱니다. 게임 진행에 쓰이는 상태는 건드리지 않습니다."),
                ("연요호·호천안 수리", run(e.repair_relics, lambda n: "%s 수리를 마쳤습니다. 화면이 열려 있으면 닫았다가 다시 열어 주세요." % ", ".join(n) if n else "손상된 연요호나 호천안이 없습니다."),
                 "손상되어 쓸 수 없는 연요호와 호천안을 바로 고칩니다. 시간이 지나도 수리되지 않는 최고 난이도의 손상도 고칩니다.")):
            self._act(col, name, fn, desc)
        head(col, "바꾸기")
        self.relic, self.level = (tk.StringVar(value=next((x for x in v if x[0] == str(self.st.d[k])[:1]), v[0])) for k, v in (("relic", RELICS), ("level", LEVELS)))
        for key, var, vals, name, fn, desc in (
                ("relic", self.relic, RELICS, "신기 변경", self._set_relic, "가지고 있는 신기를 고른 것으로 바꿉니다. 저장한 뒤 세이브를 다시 불러와야 적용됩니다."),
                ("level", self.level, LEVELS, "난이도 변경", self._set_level, "지금 세이브의 난이도를 바꿉니다.")):
            row = ttk.Frame(col)
            row.pack(anchor="w", pady=(5, 0))
            self._combo(row, var, vals, 9, lambda k=key, v=var: self.st.set(k, v.get()))
            self._act(row, name, fn, desc, "left")
        row = ttk.Frame(col)
        row.pack(anchor="w", pady=(5, 0))
        self.intimacy = self._kept(row, "intimacy", 6, "left")
        self._act(row, "기령 친밀도", self._set_intimacy, "가지고 있는 모든 기령의 친밀도를 왼쪽 숫자로 바꿉니다.", "left")
        row = ttk.Frame(col)
        row.pack(anchor="w", pady=(5, 0))
        self.pisces = self._kept(row, "pisces", 6, "left")
        self._act(row, "쌍어패 점수", self._set_pisces, "되살아날 때 쓰는 쌍어패의 점수를 왼쪽 숫자로 바꿉니다.", "left")
        self._act(col, "식혼검 모두 해금", self._unlock_sword, "식혼검의 특수 효과를 모두 열고 원혼을 채워 최고 단계까지 올립니다. 주인공이 식혼검을 가지고 있어야 합니다.")
        self._act(col, "모든 난이도 열기", self._unlock_levels, "새 게임을 시작할 때 모든 난이도를 고를 수 있게 합니다.")
        head(col, "비우기")
        row = ttk.Frame(col)
        row.pack(anchor="w", pady=(5, 0))
        keep = " 비급·서적·단방·도보, 퀘스트 아이템, 영석, 장착 중인 것은 지우지 않습니다. 없어질 목록을 먼저 보여 주고 한 번 더 묻습니다."
        self._act(row, "가방 비우기", lambda: self._empty("bag"), "가방의 단약·장비·일반 재료를 없앱니다." + keep, "left")
        self._act(row, "창고 비우기", lambda: self._empty("storage"), "창고(건목)의 단약·장비·일반 재료를 없앱니다." + keep, "left")

    def _kept(self, p, key, width, side="top"):
        """바뀔 때마다 저장되는 입력 칸"""
        v = tk.StringVar(value=str(self.st.d[key]))
        ttk.Entry(p, textvariable=v, width=width).pack(side=side, anchor="w", padx=(4, 4), pady=(6 if side == "top" else 0, 0))
        v.trace_add("write", lambda *a: self.st.set(key, v.get()))
        return v

    def _act(self, p, name, fn, desc, side="top"):
        b = ttk.Button(p, text=name, style="Small.TButton", command=fn)
        b.pack(side=side, anchor="w", padx=4, pady=(5 if side == "top" else 0, 0))
        Tip(self, b, desc)

    def _split(self, parent, key, n=2, first=0, low=200):
        """경계를 마우스로 끌어 너비를 나누는 칸들. 나눈 비율은 저장되고 창 크기가 바뀌어도 유지된다. 경계를 두 번 누르면 처음 너비로.
        first: 첫 칸의 처음 너비(1보다 작으면 비율, 0이면 내용에 맞춤), low: 칸의 최소 너비"""
        pw = tk.PanedWindow(parent, orient="horizontal", sashwidth=6, sashpad=0, sashrelief="flat", bd=0, bg=self.col["line"], opaqueresize=True, sashcursor="sb_h_double_arrow")
        out = [ttk.Frame(pw) for _ in range(n)]
        for f in out:
            pw.add(f, minsize=low, stretch="always" if f is out[-1] else "never")      # 남는 너비를 나눠 가지면 경계가 놓은 자리에서 밀린다
        pw.wide = 0

        def lay(e=None):
            w = pw.winfo_width()
            if w < 50 or e and w == pw.wide:
                return
            pw.wide = w
            v = self.st.d["split"].get(key) if isinstance(self.st.d["split"], dict) else None
            if not (isinstance(v, list) and len(v) == n - 1 and all(type(x) is float and 0 < x < 1 for x in v) and v == sorted(v)):
                need = [f.winfo_reqwidth() for f in out]
                more = max(w - sum(need), 0) / n
                at, v = 0, []
                for x in need[:-1]:
                    at += x + more
                    v.append(first if 0 < first < 1 else first / w if first else at / w)
            for i in range(n - 1):      # 왼쪽 경계가 오른쪽 경계에 막히지 않게 두 번 맞춘다
                pw.sash_place(n - 2 - i, round(v[n - 2 - i] * w), 0)
            for i in range(n - 1):
                pw.sash_place(i, round(v[i] * w), 0)

        def save(e):
            if pw.wide:
                self.st.set("split", dict(self.st.d["split"] if isinstance(self.st.d["split"], dict) else {}, **{key: [round(pw.sash_coord(i)[0] / pw.wide, 4) for i in range(n - 1)]}))

        def reset(e):
            if len(pw.identify(e.x, e.y) or ()) == 2:
                self.st.set("split", {k: x for k, x in self.st.d["split"].items() if k != key})
                lay()
                return "break"
        pw.bind("<Configure>", lay)
        pw.bind("<ButtonRelease-1>", save)
        pw.bind("<Double-Button-1>", reset)
        pw.lay = lay
        pw.key = key
        self.splits.append(pw)
        return pw, out

    def _scroll(self, parent):
        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True)
        cv = tk.Canvas(box, bg=self.col["bg"], highlightthickness=0)
        sb = ttk.Scrollbar(box, command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(cv)
        w = cv.create_window(0, 0, window=inner, anchor="nw")

        def fit():
            cv.configure(scrollregion=cv.bbox("all"))
            if inner.winfo_reqheight() <= cv.winfo_height():      # 내려 둔 채로 내용이 줄거나 창이 커지면 맨 위로
                cv.yview_moveto(0)
        inner.bind("<Configure>", lambda e: fit())
        cv.bind("<Configure>", lambda e: (cv.itemconfigure(w, width=e.width), fit()))
        wheel = lambda e: inner.winfo_reqheight() > cv.winfo_height() and cv.yview_scroll(-e.delta // 120, "units")      # 다 보이면 움직이지 않는다
        box.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>", wheel))
        box.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))
        return inner

    def _tab_attrs(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="인물")
        pw, (left, side) = self._split(p, "people", first=510, low=330)
        pw.pack(fill="both", expand=True)
        left, side = [ttk.Frame(x) for x in (left, side)]
        left.pack(fill="both", expand=True, padx=(0, 6))
        side.pack(fill="both", expand=True, padx=(10, 0))
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=(0, 8))
        self.hq, self.htree = self._table(left, bar, None, self._fill_people, (
            ("이름", 108), ("관계", 58), ("성별", 40), ("나이", 40), ("경지", 86), ("친밀도", 50)), "people")
        ttk.Button(bar, text="새로고침", command=self._load_npcs).pack(side="left", padx=4)
        self.people_count = ttk.Label(bar, style="Sub.TLabel")
        self.people_count.pack(side="left", padx=8)
        self.htree.bind("<<TreeviewSelect>>", lambda e: self._pick_person())
        top = ttk.Frame(side)
        top.pack(fill="x", pady=(0, 8))
        self.no_face = tk.PhotoImage(master=self.root, width=240, height=282)
        self.face_pic = self.no_face
        self.face_box = tk.Label(top, image=self.no_face, bg=self.col["card"], fg=self.col["sub"], font=(FONT, 11), compound="center", bd=0)
        self.face_box.pack(side="left")
        info = ttk.Frame(top)
        info.pack(side="left", fill="both", expand=True, padx=(12, 0))
        f = ttk.Frame(info)
        f.pack(fill="x")
        self.person_name = ttk.Label(f, text="인물을 골라 주세요", style="Head.TLabel", wraplength=260)
        self.person_name.pack(side="left")
        b = ttk.Button(f, text="이름 바꾸기…", style="Small.TButton", command=self._rename_person)
        b.pack(side="left", padx=10)
        Tip(self, b, "주인공이나 NPC의 성과 이름을 바꿉니다. 게임을 저장하면 세이브에 남습니다. 이미 적힌 지난 기록과 편지의 이름은 그대로입니다.")
        self.person_info = ttk.Label(info, style="Sub.TLabel", justify="left")
        self.person_info.pack(anchor="w", pady=(6, 12))
        ttk.Button(info, text="바꾼 값 적용", style="Go.TButton", command=self._apply_attrs).pack(anchor="w")
        ttk.Button(info, text="다시 불러오기", command=lambda: self._show_person(self.person or "")).pack(anchor="w", pady=8)
        ttk.Label(info, text="기본값입니다. 장비·운명 보너스는 별도로 더해집니다.", style="Sub.TLabel", wraplength=260).pack(anchor="w")
        box = self._scroll(side)
        f = ttk.Frame(box)
        f.pack(fill="x", pady=(0, 8))
        ttk.Label(f, text="빌드", style="Head.TLabel").pack(side="left")
        self.builds, self.build = Builds(), tk.StringVar()
        self.build_box = self._combo(f, self.build, [], 18)
        Tip(self, self.build_box, "저장해 둔 무예·심법 구성입니다. 고른 인물에게 저장한 것만 나옵니다.")
        for n, fn, tip in (("장착", self._use_build, "고른 빌드대로 무예·심법을 한 번에 바꿔 장착합니다. 빼낸 것은 배운 것으로 남습니다."),
                           ("지금 구성 저장…", self._save_build, "지금 장착한 무예·심법 구성에 이름을 붙여 저장합니다. 같은 이름이 있으면 덮어씁니다."),
                           ("삭제", self._del_build, "고른 빌드를 목록에서 지웁니다. 장착한 것은 바뀌지 않습니다.")):
            b = ttk.Button(f, text=n, style="Small.TButton", command=fn)
            b.pack(side="left", padx=(4, 0))
            Tip(self, b, tip)
        self.prof_box = ttk.Frame(box)
        self.prof_box.pack(fill="x", padx=(0, 8))
        ttk.Label(box, text="능력치", style="Head.TLabel").pack(anchor="w", pady=(12, 4))
        g = ttk.Frame(box)
        g.pack(fill="x")
        self.attr, self.attr_old, cells = {}, {}, []
        for k, n in ATTRS:
            v = self.attr[k] = tk.StringVar()
            cells.append((ttk.Label(g, text=n), ttk.Entry(g, textvariable=v, width=11)))
        g.pairs = 0

        def lay(e):      # 넓히면 한 줄에 더 많이 놓는다
            n = max(1, min(e.width // 235, 6))
            if n == g.pairs:
                return
            for c in range(g.pairs):
                g.columnconfigure(c * 2 + 1, weight=0)
            g.pairs = n
            for i, (a, b) in enumerate(cells):
                r, c = divmod(i, n)
                a.grid(row=r, column=c * 2, sticky="e", padx=(4, 6), pady=3)
                b.grid(row=r, column=c * 2 + 1, sticky="w")
                g.columnconfigure(c * 2 + 1, weight=1)
        g.bind("<Configure>", lay)
        self._draw_profile()

    def _table(self, p, bar, key, fill, cols=None, name=None):
        """검색칸(+모드만 보기)과 목록. key: 모드만 보기 저장 이름(None이면 없음), name: 정렬 저장 이름(없으면 key)"""
        ttk.Label(bar, text="검색").pack(side="left")
        q = tk.StringVar()
        ttk.Entry(bar, textvariable=q, width=16).pack(side="left", padx=6)
        q.trace_add("write", lambda *a: fill())
        q.mod = None
        if key:
            q.mod = tk.BooleanVar(value=bool(self.st.d["mod_only"].get(key)))

            def changed():
                self.st.set("mod_only", dict(self.st.d["mod_only"], **{key: q.mod.get()}))
                fill()
            ttk.Checkbutton(bar, text="모드만", variable=q.mod, command=changed).pack(side="left", padx=(0, 8))
        box = ttk.Frame(p)
        box.pack(fill="both", expand=True)
        cols = cols or (("ID", 90), ("이름", 170), ("모드(추가·수정)", 140), ("설명", 300))
        t = ttk.Treeview(box, columns=[str(i) for i in range(len(cols))], show="headings", height=6)
        self._grade_tags(t)
        self.gtrees.append(t)
        t.sort_name, t.titles = name or key, [n for n, _ in cols]
        for i, (n, w) in enumerate(cols):
            t.heading(str(i), text=n, command=lambda i=i: self._sort_by(t, i, fill))
            t.column(str(i), width=w * 5 // 4, stretch=i == len(cols) - 1, anchor="w")
        sb = ttk.Scrollbar(box, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.full, t.tall, t.shown, t.wide, t.wrap_job = {}, {}, {}, None, None
        for ev in ("<Configure>", "<ButtonRelease-1>"):      # 창 크기가 바뀌거나 칸 경계를 끌었을 때
            t.bind(ev, lambda e: self._rewrap_later(t), add="+")
        return q, t

    def _rewrap_later(self, tree):
        if tree.wrap_job:
            tree.after_cancel(tree.wrap_job)
        tree.wrap_job = tree.after(80, self._rewrap, tree)

    def _rewrap(self, tree, force=False):
        """칸 너비에 맞춰 글을 줄바꿈하고, 줄 수만큼 행을 높인다. 너비가 그대로면 건너뛴다"""
        tree.wrap_job = None
        wide = [tree.column(str(i), "width") - 12 for i in range(len(tree.titles))]
        if wide == tree.wide and not force:
            return
        tree.wide, high = wide, self.list_font.line
        for it, v in tree.full.items():
            text = [wrap(s, w, self.list_font) for s, w in zip(v, wide)]
            lines = 1 + max(s.count("\n") for s in text)
            tall = -(-(lines * high + 8) // 32)
            try:
                if tall != tree.tall.get(it, 1):
                    tree.tk.call(tree, "item", it, "-height", tall)
                    tree.tall[it] = tall
            except tk.TclError:
                return      # Tk 8.6은 행 높이를 따로 정할 수 없어 한 줄로 둔다
            if text != tree.shown.get(it, v):
                tree.item(it, values=text)
            tree.shown[it] = text

    def _sort_by(self, tree, i, fill):
        """제목 칸을 누를 때마다 오름차순 → 내림차순 → 원래 순서"""
        now = self.st.d["sort"].get(tree.sort_name)
        new = [i, False] if not now or now[0] != i else [i, True] if not now[1] else None
        v = {k: x for k, x in self.st.d["sort"].items() if k != tree.sort_name}
        self.st.set("sort", dict(v, **{tree.sort_name: new}) if new else v)
        fill()
        tree.yview_moveto(0)

    @staticmethod
    def _wheel(e):
        """고르는 칸에 마우스를 올리고 휠을 굴리면 목록을 열지 않고 이전·다음 값으로 바꾼다. 모든 고르는 칸에 적용된다"""
        b, down = e.widget, e.delta < 0
        v, at = b.cget("values"), b.current()
        if at >= 0:
            n = at + (1 if down else -1)
        else:      # 목록에 없는 숫자를 직접 적어 둔 칸은 그보다 크거나 작은 가장 가까운 값으로
            try:
                x, nums = float(b.get()), [float(y) for y in v]
            except ValueError:
                x, nums = 0, []
            n = next((i for i, y in enumerate(nums) if y > x), -1) if down else max((i for i, y in enumerate(nums) if y < x), default=-1)
            if not nums:
                n = 0
        if not b.instate(["disabled"]) and 0 <= n < len(v):
            b.current(n)
            b.event_generate("<<ComboboxSelected>>")
        return "break"      # 화면이 함께 굴러가지 않게

    def _combo(self, p, var, values, width, fn=None):
        c = ttk.Combobox(p, textvariable=var, values=values, width=width, state="readonly")
        c.pack(side="left", padx=4)
        if fn:
            c.bind("<<ComboboxSelected>>", lambda e: fn())
        return c

    def _tab_items(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="아이템")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        self.item_realm = tk.StringVar(value=self.st.d["item_realm"])
        self.item_grade = tk.StringVar(value=self.st.d["item_grade"] if self.st.d["item_grade"] in ITEM_GRADES else "전체")
        self.item_group, self.item_sub, self.itypes = tk.StringVar(value=self.st.d["item_group"]), tk.StringVar(value=self.st.d["item_sub"]), {}
        self.iq, self.itree = self._table(p, bar, "items", self._fill_items,
                                          (("ID", 80), ("종류", 85), ("등급", 55), ("이름", 150), ("경지", 55), ("효과", 170), ("모드(추가·수정)", 115), ("설명", 200)))

        def group():
            self.item_sub.set("전체")      # 큰 분류가 바뀌면 세부 종류는 처음부터
            save()

        def save():
            self.st.set("item_group", self.item_group.get())
            self.st.set("item_sub", self.item_sub.get())
            self.st.set("item_realm", self.item_realm.get())
            self.st.set("item_grade", self.item_grade.get())
            self._item_subs()
            self._fill_items()
        ttk.Label(bar, text="종류").pack(side="left")
        self._combo(bar, self.item_group, ["전체"] + list(ITEM_GROUPS), 11, group)
        ttk.Label(bar, text="세부").pack(side="left")
        self.sub_box = self._combo(bar, self.item_sub, ["전체"], 13, save)
        ttk.Label(bar, text="등급").pack(side="left")
        self._combo(bar, self.item_grade, ITEM_GRADES, 5, save)
        ttk.Label(bar, text="경지").pack(side="left")
        self.realm_box = self._combo(bar, self.item_realm, ["전체"], 7, save)
        act = ttk.Frame(p)
        act.pack(fill="x", pady=(8, 0))
        self._to_box(act)
        self.rank, self.ranks = tk.StringVar(), {}      # ranks: 고른 아이템의 품계 -> 그 품계의 행
        ttk.Label(act, text="추가할 품계").pack(side="left")
        self.rank_box = self._combo(act, self.rank, [], 13, self._rank_info)
        ttk.Label(act, text="개수").pack(side="left", padx=(12, 4))
        self.count = tk.StringVar(value=str(self.st.d["count"]))
        ttk.Entry(act, textvariable=self.count, width=7).pack(side="left")
        ttk.Button(act, text="아이템 추가", command=self._add_item).pack(side="left", padx=8)
        self.rank_info = ttk.Label(act, style="Sub.TLabel")
        self.rank_info.pack(side="left", padx=4)
        self.itree.bind("<<TreeviewSelect>>", lambda e: self._item_ranks())
        act = ttk.Frame(p)
        act.pack(fill="x", pady=(8, 0))
        self.brk, self.breaks, self.break_parts = tk.StringVar(value=self.st.d["break_set"]), {}, {}      # 세트 이름 -> [(아이템 행, 개수)], 세트 이름 -> [(시기, 재료)]
        ttk.Label(act, text="돌파 재료 세트").pack(side="left")
        self.break_box = self._combo(act, self.brk, [], 24, lambda: (self.st.set("break_set", self.brk.get()), self._break_info()))
        ttk.Button(act, text="세트 지급", command=self._add_break).pack(side="left", padx=8)
        self.break_info = ttk.Label(act, style="Sub.TLabel", justify="left")
        self.break_info.pack(side="left", padx=4, fill="x", expand=True)
        self.break_info.bind("<Configure>", lambda e: self.break_info.configure(wraplength=max(e.width - 8, 200)))
        RowTip(self, self.itree, lambda r: self._about(r, r[4][0] if r[4] else 0, " · ".join(x for x in (self._item_kind(r), self._realm(r)) if x), self._effect(r)))
        # 두 번 누르면 그 줄의 품계로. 여러 줄을 고르는 중이면 실수로 지급하지 않는다
        self.itree.bind("<Double-1>", lambda e: len(self.itree.selection()) == 1 and (self._item_ranks(), self._add_item()))

    def _tab_lucks(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="운명")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        self.mine, self.fate_ids, self.fate_line, self.held = None, set(), {}, set()      # held: 받는 사람이 지금 가진 운명
        self.luck_group = tk.StringVar(value=self.st.d["luck_group"] if self.st.d["luck_group"] in LUCK_GROUPS else "전체")
        self.luck_grade = tk.StringVar(value=self.st.d["luck_grade"] if self.st.d["luck_grade"] in LUCK_GRADES else "전체")
        self.lq, self.ltree = self._table(p, bar, "lucks", self._fill_lucks,
                                          (("ID", 90), ("구분", 75), ("등급", 60), ("이름", 170), ("보유", 75), ("모드(추가·수정)", 140), ("설명", 230)))

        def save():
            self.st.set("luck_group", self.luck_group.get())
            self.st.set("luck_grade", self.luck_grade.get())
            self._fill_lucks()
        ttk.Label(bar, text="구분").pack(side="left")
        self._combo(bar, self.luck_group, ["전체"] + LUCK_GROUPS, 9, save)
        ttk.Label(bar, text="등급").pack(side="left")
        self._combo(bar, self.luck_grade, LUCK_GRADES, 6, save).pack_configure(padx=(4, 12))
        RowTip(self, self.ltree, lambda r: self._about(self._told(r), self._luck_level(r[0]), self._luck_kind(r), self._terms(r)))
        ttk.Button(bar, text="모든 운명", command=self._all_lucks).pack(side="left")
        ttk.Button(bar, text="보유 중", command=self._my_lucks).pack(side="left", padx=6)
        ttk.Button(bar, text="추가", command=lambda: self._luck(True)).pack(side="left")
        ttk.Button(bar, text="삭제", command=lambda: self._luck(False)).pack(side="left", padx=6)
        sub = ttk.Frame(p)
        sub.pack(fill="x", pady=(8, 0))
        self._to_box(sub)
        ttk.Button(sub, text="보유한 역천개명과 교체", command=self._swap_fate).pack(side="left", padx=(0, 6))
        ttk.Label(sub, text="교체할 새 역천개명을 하나 골라 누르세요. 추가·삭제는 Ctrl이나 Shift로 여러 개를 고를 수 있습니다.", style="Sub.TLabel").pack(side="left")

    def _kinds(self):
        """무예 탭의 종류 목록. 심법은 장착 칸별로도 고를 수 있다"""
        return KINDS + ["심법(%s)" % n for n in self.slots.values()]

    def _tab_martial(self):
        self.slots = dict(SLOTS)
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="무예·심법")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        self.kind = tk.StringVar(value=self.st.d["kind"])
        self.school = tk.StringVar(value=self.st.d["school"])
        self.grade = tk.StringVar(value=self.st.d["grade"])
        self.quality = tk.StringVar(value=self.st.d["quality"])

        def save():
            for k in ("kind", "school", "grade", "quality"):
                self.st.set(k, getattr(self, k).get())
            self._fill_martial()
        self.mq, self.mtree = self._table(p, bar, "martial", self._fill_martial,
                                          (("ID", 90), ("종류", 85), ("계열", 55), ("이름", 170), ("경지", 120), ("모드(추가·수정)", 140), ("설명", 280)))
        ttk.Label(bar, text="종류").pack(side="left")
        self.kind_box = self._combo(bar, self.kind, self._kinds(), 9, save)
        ttk.Label(bar, text="계열").pack(side="left")
        self._combo(bar, self.school, ["전체"] + list(SCHOOLS.values()) + ["기타"], 5, save)
        ttk.Label(bar, text="넣을 경지").pack(side="left")
        self.grade_box = self._combo(bar, self.grade, ["내 경지"], 9, save)
        ttk.Label(bar, text="품질").pack(side="left")
        self._combo(bar, self.quality, QUALITY, 7, save)
        act = ttk.Frame(p)
        act.pack(fill="x", pady=(8, 0))
        self._to_box(act)
        ttk.Button(act, text="비급 추가", command=self._add_martial).pack(side="left", padx=(0, 12))
        self.learn = tk.BooleanVar(value=bool(self.st.d["npc_learn"]))
        cb = ttk.Checkbutton(act, text="NPC는 바로 배우고 장착", variable=self.learn, command=lambda: self.st.set("npc_learn", self.learn.get()))
        cb.pack(side="left")
        Tip(self, cb, "받는 사람이 NPC일 때만 쓰입니다. 비급을 바로 익혀 같은 칸에 있던 것과 바꿔 장착합니다. 같은 칸의 것을 여러 개 주면 마지막 것만 장착됩니다. 숙련도는 최대가 되고, 모자란 자질과 수도 점수는 게임이 채워 줍니다. 끄면 비급을 NPC의 가방에만 넣습니다. '내 경지'로 두면 그 NPC의 경지에 맞춥니다.")
        ttk.Label(act, text="Ctrl이나 Shift를 누른 채 누르면 여러 개를 고릅니다.", style="Sub.TLabel").pack(side="left", padx=12)
        RowTip(self, self.mtree, lambda r: self._about(self._told(r), 0, " · ".join(x for x in (r[5], school(r), self._realms(r), self._basis(r) if "&" in r[2] else "") if x), self._terms(r)))
        self.mtree.bind("<Double-1>", lambda e: len(self.mtree.selection()) == 1 and self._add_martial())

    def _tab_npc(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="NPC")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        self.npc_view = tk.StringVar(value=self.st.d["npc_view"] if self.st.d["npc_view"] in NPC_VIEWS else NPC_VIEWS[0])
        self.nq, self.ntree = self._table(p, bar, "npc", self._fill_npcs, (
            ("이름", 130), ("성별", 50), ("나이", 60), ("경지", 120), ("위치", 90), ("친밀도", 70), ("모드", 150)))
        self._combo(bar, self.npc_view, NPC_VIEWS, 15, lambda: (self.st.set("npc_view", self.npc_view.get()), self._fill_npcs()))
        ttk.Button(bar, text="새로고침", command=self._load_npcs).pack(side="left")
        self.npc_count = ttk.Label(bar, style="Sub.TLabel")
        self.npc_count.pack(side="left", padx=8)
        act = ttk.Frame(p)
        act.pack(fill="x", pady=(8, 0))
        self.intim, self.rel = tk.StringVar(value="300"), tk.StringVar(value="부부")
        ttk.Label(act, text="친밀도").pack(side="left")
        ttk.Entry(act, textvariable=self.intim, width=7).pack(side="left", padx=4)
        ttk.Button(act, text="지정", command=self._set_intim).pack(side="left", padx=(0, 12))
        ttk.Label(act, text="관계").pack(side="left")
        self._combo(act, self.rel, list(RELATIONS), 8)
        ttk.Button(act, text="맺기", command=self._set_relation).pack(side="left", padx=(0, 12))
        self.npc_go = ttk.Button(act, text="선택한 NPC에게 순간이동", style="Go.TButton", command=self._goto_npc)
        self.npc_go.pack(side="right")

    def _tab_etc(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="이동·기타")
        pw, (left, right) = self._split(p, "etc", low=360)
        pw.pack(fill="both", expand=True)
        # 이동
        left, right = [ttk.Frame(x) for x in (left, right)]
        left.pack(fill="both", expand=True, padx=(0, 6))
        ttk.Label(left, text="순간이동", style="Head.TLabel").pack(anchor="w", pady=(0, 4))
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=(0, 6))
        self.pq, self.ptree = self._table(left, bar, None, self._fill_places, (("이름", 150), ("종류", 50), ("위치", 90)), "places")
        ttk.Button(bar, text="새로고침", command=self._load_places).pack(side="left")
        ttk.Button(bar, text="이동", command=self._goto_place).pack(side="left", padx=4)
        self.ptree.bind("<Double-1>", lambda e: self._goto_place())
        xy = ttk.Frame(left)
        xy.pack(fill="x", pady=(6, 0))
        self.px, self.py = tk.StringVar(), tk.StringVar()
        for n, v in (("X", self.px), ("Y", self.py)):
            ttk.Label(xy, text=n).pack(side="left")
            ttk.Entry(xy, textvariable=v, width=6).pack(side="left", padx=4)
        ttk.Button(xy, text="현재 위치", command=self._my_pos).pack(side="left", padx=4)
        ttk.Button(xy, text="좌표로 이동", command=self._goto_xy).pack(side="left")
        # 종문·호요
        right.pack(fill="both", expand=True, padx=(10, 0))
        ttk.Label(right, text="종문 자원 (소속 종문)", style="Head.TLabel").pack(anchor="w", pady=(0, 4))
        g = ttk.Frame(right)
        g.pack(fill="x")
        self.sch, self.sch_old = {}, {}
        for i, (k, n) in enumerate(SCHOOL):
            r, c = divmod(i, 2)
            ttk.Label(g, text=n).grid(row=r, column=c * 2, sticky="e", padx=(0, 6), pady=2)
            v = self.sch[k] = tk.StringVar()
            ttk.Entry(g, textvariable=v, width=13).grid(row=r, column=c * 2 + 1, sticky="w", padx=(0, 10))
        b = ttk.Frame(g)
        b.grid(row=2, column=2, columnspan=2, sticky="w")
        ttk.Button(b, text="읽기", command=self._load_school).pack(side="left")
        ttk.Button(b, text="적용", command=self._apply_school).pack(side="left", padx=4)
        ttk.Label(right, text="호요 · 호천안 · 기령", style="Head.TLabel").pack(anchor="w", pady=(12, 4))
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(0, 6))
        self.extra = tk.StringVar(value=self.st.d["extra"])
        self.eq, self.etree = self._table(right, bar, None, self._fill_extra, (("ID", 70), ("이름", 120), ("모드", 80), ("설명", 120)), "extra")
        RowTip(self, self.etree, lambda r: self._about(self._told(r), more=self._terms(r)))
        self._combo(bar, self.extra, list(EXTRA), 9, lambda: (self.st.set("extra", self.extra.get()), self._fill_extra()))
        ttk.Button(bar, text="추가", command=self._add_extra).pack(side="left")

    def _tab_looks(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="외형 프리셋")
        self.looks = Looks()
        ttk.Label(p, text="캐릭터 생성 화면을 연 상태에서 사용하세요. 성별, 얼굴, 머리, 옷, 장식과 눈썹·눈·코·입 높이를 저장합니다.",
                  style="Sub.TLabel").pack(anchor="w", pady=(0, 8))
        new = ttk.Frame(p)
        new.pack(fill="x", pady=(0, 8))
        self.look_name = tk.StringVar()
        ttk.Label(new, text="이름").pack(side="left")
        e = ttk.Entry(new, textvariable=self.look_name, width=24)
        e.pack(side="left", padx=6)
        e.bind("<Return>", lambda e: self._save_look())
        ttk.Button(new, text="현재 외형 저장", command=self._save_look).pack(side="left")
        ttk.Button(new, text="선택한 프리셋 이름 변경", command=self._rename_look).pack(side="left", padx=8)
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        self.kq, self.ktree = self._table(p, bar, None, self._fill_looks, (("이름", 130), ("성별", 44), ("저장한 때", 116), ("외형 번호", 420)), "looks")
        self.ktree.bind("<Double-1>", lambda e: self.ktree.identify_row(e.y) and self._load_look())
        act = ttk.Frame(p)
        act.pack(fill="x", pady=(8, 0))
        ttk.Button(act, text="삭제", command=self._del_look).pack(side="left")
        ttk.Button(act, text="선택한 외형 불러오기", style="Go.TButton", command=self._load_look).pack(side="right")
        self._fill_looks()

    # ---------------- 게임 실행·업데이트
    def _run_game(self):
        if find_pid():
            self.say("게임이 이미 실행 중입니다.")
            return
        try:
            os.startfile(GAME_URL)
        except OSError:
            self.say("Steam으로 게임을 실행하지 못했습니다. Steam이 설치되어 있는지 확인해 주세요.")
            return
        self.launched = time.time()
        self._run_state()
        self.say("Steam으로 게임을 실행했습니다. 게임이 켜지면 자동으로 연결됩니다.")

    def _run_state(self):
        """게임이 켜져 있거나 막 실행했을 때는 버튼을 잠근다"""
        busy = self.state != "off" or time.time() - self.launched < 30
        self.run_btn.state(["disabled" if busy else "!disabled"])

    def _auto_update(self, first=False):
        if self.auto.get():
            self._check_update(False, first)
        self.root.after(UPDATE_EVERY, self._auto_update)

    def _show_changes(self):
        """업데이트한 뒤 처음 켰으면 바뀐 내용을 보여 준다. [확인]을 누르거나 창을 닫아야 본 것으로 친다"""
        now, seen = updater.current(HERE), self.st.d["seen_version"]
        rows = [] if self.st.fresh or seen == now or self.restart else updater.changes(seen if isinstance(seen, str) else "", HERE)
        if not rows:
            self.st.set("seen_version", now)
            return
        c = self.col
        w = self.changes = tk.Toplevel(self.root, bg=c["bg"])
        w.withdraw()
        w.title("업데이트 내용")
        w.transient(self.root)
        f = ttk.Frame(w, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="v%s 버전으로 업데이트되었습니다" % now, style="Head.TLabel").pack(anchor="w", pady=(0, 10))

        def ok():
            self.st.set("seen_version", now)
            w.destroy()
        ttk.Button(f, text="확인", style="Go.TButton", command=ok).pack(side="bottom", anchor="e", pady=(12, 0))
        bar = ttk.Scrollbar(f)
        bar.pack(side="right", fill="y")
        x = w.text = tk.Text(f, wrap="word", bg=c["card"], fg=c["fg"], font=(FONT, 12), relief="flat", padx=14, pady=10, spacing3=6, yscrollcommand=bar.set)
        x.pack(fill="both", expand=True)
        bar.configure(command=x.yview)
        x.tag_configure("v", foreground=c["acc"], font=(FONT, 13, "bold"))
        x.tag_configure("line", lmargin2=16)
        for i, (v, lines) in enumerate(rows):
            if len(rows) > 1:
                x.insert("end", ("\n" if i else "") + "v%s\n" % v, "v")
            for s in lines:
                x.insert("end", "· %s\n" % s, "line")
        x.configure(state="disabled")
        w.protocol("WM_DELETE_WINDOW", ok)
        w.bind("<Escape>", lambda e: ok())
        w.bind("<Return>", lambda e: ok())
        w.geometry("680x460+%d+%d" % (self.root.winfo_rootx() + max((self.root.winfo_width() - 680) // 2, 0), self.root.winfo_rooty() + 120))
        w.deiconify()
        w.lift()

    def _check_update(self, manual, first=False):
        """manual: 버튼으로 확인. first: 켠 직후라 설치 뒤 바로 다시 시작해도 되는 때"""
        if self.updating:
            return
        self.updating = True
        if manual:
            self.say("새 버전을 확인하는 중...")

        def run():
            try:
                r = updater.check(HERE)
                if r:
                    updater.install(*r, folder=HERE)
                self.msgs.put(("update", (r and r[1], None, manual, first)))
            except Exception as e:      # 업데이트 실패가 트레이너 사용을 막지 않게 한다
                self.msgs.put(("update", (None, str(e) or repr(e), manual, first)))
        threading.Thread(target=run, daemon=True).start()

    def _update_done(self, info, err, manual, first):
        self.updating = False
        if err:
            if manual:      # 자동 확인 실패는 다른 안내를 가리지 않게 조용히 넘긴다
                self.say("업데이트 확인: " + err)
        elif not info:
            if manual:
                self.say("최신 버전입니다. (v%s)" % updater.current(HERE))
        elif first or (manual and messagebox.askyesno("업데이트", "v%s 버전을 설치했습니다.\n\n%s\n\n지금 트레이너를 다시 시작할까요?"
                                                      % (info["version"], info.get("notes", "")), parent=self.root)):
            self.restart = True
            self.close()
        else:
            self.say("v%s 버전을 설치했습니다. 다음에 트레이너를 켤 때 적용됩니다." % info["version"])

    # ---------------- 상태 저장
    def _restore_geometry(self):
        g = self.st.d.get("geometry") or ""
        try:
            wh, x, y = g.replace("+-", "+~").split("+")
            w, h = map(int, wh.split("x"))
            x, y = (int(v.replace("~", "-")) for v in (x, y))
            w, h = max(w, MIN_W), max(h, MIN_H)
            u = ctypes.windll.user32
            vx, vy, vw, vh = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
            # 모니터 구성이 바뀌어 화면 밖이면 기본 위치 사용
            if x + 80 < vx + vw and x + w > vx + 80 and vy <= y < vy + vh - 60:
                self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))
                return
        except (ValueError, AttributeError):
            pass
        self.root.geometry("1200x920")

    def _on_configure(self, e):
        if e.widget is self.root:
            if self.geo_job:
                self.root.after_cancel(self.geo_job)
            self.geo_job = self.root.after(250, self._save_geometry)

    def _save_geometry(self):
        self.geo_job = None
        if self.root.state() == "normal":
            self.st.set("geometry", self.root.geometry())

    # ---------------- 옵션
    def _option_changed(self):
        self.st.set("options", {k: v.get() for k, v in self.vars.items()})
        self._sync()

    def _drop_changed(self):
        """입력하는 즉시 저장·적용. 숫자가 아니거나 범위를 벗어나면 이전 값을 유지"""
        try:
            v = float(self.drop.get())
        except ValueError:
            return
        if 0 <= v <= 100:
            self.st.set("drop_rate", v)
            self._sync()

    def _rate_changed(self, k):
        """입력하는 즉시 저장·적용. 범위를 벗어나면 이전 값을 유지"""
        v = self.rates[k].get().strip()
        if v.isascii() and v.isdigit() and 1 <= int(v) <= (50 if k == "view" else 1000):
            self.st.set(RATES[k], int(v))
            self._sync()

    def _map_speed_changed(self):
        try:
            v = float(self.map_speed.get())
        except ValueError:
            return
        if 1 <= v <= 50:
            self.st.set("map_speed", v)
            self._sync()

    def _show_view(self, v):
        """탐색 범위 설명에 게임이 계산한 기본값을 적는다. v: (기본값, 효과를 더한 값)"""
        self.st.set("view_base", list(v))
        more = " (지금 캐릭터는 효과를 더해 %d칸)" % v[1] if v[1] != v[0] else ""
        self.tips["view"].text = "이동할 때 밝혀지는 범위(칸)입니다. 게임 기본값은 %d칸입니다%s. (1~50)" % (v[0], more)

    def _far_view_changed(self):
        try:
            v = float(self.far_view.get())
        except ValueError:
            return
        if 1 <= v <= 10:
            self.st.set("far_view", v)
            self._sync()

    def _speed_changed(self):
        self.st.set("speed_on", self.speed_on.get())
        v = self._speed_value()
        if v:
            self.st.set("speed", v)
        self._sync()

    def _speed_value(self):
        try:
            v = float(self.speed.get())
            return v if 0.1 <= v <= 10 else None
        except ValueError:
            return None

    def _sync(self):
        self.worker.drop_rate = float(self.st.d["drop_rate"])
        self.worker.rates = tuple(int(self.st.d[k]) for k in RATES.values())
        if any(not x[3] for x in self.st.d["start_lucks"]) and not self.worker.on_fates:
            self.worker.on_fates = self._refresh_start
        self.worker.map_speed = float(self.st.d["map_speed"])
        self.worker.far_view = float(self.st.d["far_view"])
        self.worker.click_key = CLICK_KEYS[self.click_key.get()]
        self.worker.want = {k: v.get() for k, v in self.vars.items()}
        self.worker.speed = (self._speed_value() or self.st.d["speed"]) if self.speed_on.get() else None

    # ---------------- 동작
    def _int(self, s, name, lo, hi):
        try:
            v = int(s.replace(",", "").strip())
        except ValueError:
            v = None
        if v is None or not lo <= v <= hi:
            messagebox.showwarning("입력 확인", "%s: %d ~ %d 사이의 숫자를 입력하세요." % (name, lo, hi), parent=self.root)
            return None
        return v

    def _post(self, k, v):
        """작업 스레드가 화면에 보내는 말. 말로 된 것은 진단 기록에도 남긴다"""
        if k in ("log", "error"):
            self.diary.write(str(v))
        elif k == "status" and v[1] != self.noted:       # 상태는 0.3초마다 오므로 바뀔 때만
            self.noted = v[1]
            self.diary.write("상태: %s" % v[1])
        self.msgs.put((k, v))

    def _diary_info(self):
        """진단 파일에 함께 넣을 지금 상태"""
        e = self.worker.eng
        game = find_game(find_pid())
        lines = ["트레이너: v%s (%s)" % (updater.current(HERE), "EXE" if updater.FROZEN else "파이썬"), "화면의 연결 상태: %s" % self.status.cget("text")]
        try:
            st = os.stat(os.path.join(game, "GameAssembly.dll"))
            lines.append("게임 파일: %d 바이트, %s" % (st.st_size, time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))))
        except OSError as x:
            lines.append("게임 파일을 읽지 못함: %s" % x.strerror)
        lines.append("켠 기능: " + (", ".join("%s(%s)" % (LABEL[k], k) for k, v in self.vars.items() if v.get()) or "없음"))
        lines.append("적용 실패: " + (", ".join(sorted(self.worker.failed)) or "없음"))
        if e.attached:
            lines.append("설치된 후킹: " + (", ".join(sorted(e.installed)) or "없음"))
            lines.append("찾지 못한 게임 함수: " + (", ".join(sorted((set(HOOKS) | set(METHODS) | set(TYPED)) - set(e.minfo))) or "없음"))
        skip = ("geometry",)
        opts = "\n".join("%s = %s" % (k, json.dumps(v, ensure_ascii=False)) for k, v in sorted(self.st.d.items()) if k not in skip)
        mods = []
        for d in (os.path.join(game, "ModExportData"), os.path.normpath(os.path.join(game, "..", "..", "workshop", "content", "1468810"))):
            try:
                mods += ["%s\\%s" % (os.path.basename(d), x) for x in sorted(os.listdir(d))]
            except OSError:
                pass
        return [("상태", "\n".join(lines)), ("설정", opts), ("설치된 모드", "\n".join(mods) or "없음")]

    def _save_diary(self):
        path = filedialog.asksaveasfilename(parent=self.root, title="진단 로그 저장", defaultextension=".txt", filetypes=[("텍스트 파일", "*.txt")],
                                            initialfile="귀곡팔황_트레이너_진단_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
        if not path:
            return
        try:
            self.diary.save(path, self._diary_info())
        except OSError as x:
            messagebox.showwarning("진단 로그 저장", "파일을 저장하지 못했습니다.\n%s" % x.strerror, parent=self.root)
            return
        self.say("진단 로그를 저장했습니다: %s" % os.path.basename(path))

    def say(self, s):
        self.logv.configure(text=s)

    def _add_money(self):
        n = self._int(self.money.get(), "영석", 1, 1000000000)
        if n:
            self.worker.do(lambda: self.worker.eng.add_money(n), lambda r: self.say("영석 %s개를 추가했습니다." % format(n, ",")))

    def _open_map(self):
        self.worker.do(self.worker.eng.open_map, lambda r: self.say("지도를 공개했습니다. 화면에 안 보이면 지도를 다시 열어 주세요."))

    def _show_start(self):
        """고른 운명을 등급 색 이름표로 보여 준다. 넘치면 다음 줄로"""
        for x in self.start_names.winfo_children():
            x.destroy()
        ls = self.st.d["start_lucks"]
        if not ls:
            ttk.Label(self.start_names, text="고른 운명이 없습니다.", style="Sub.TLabel").pack(anchor="w")
        row, used = None, 0
        for _, n, g, desc in ls:
            bg, fg = self._grade_col(g)
            x = tk.Label(self.start_names, text=n, bg=bg, fg=fg, font=(FONT, 11), padx=6, pady=1)
            w = x.winfo_reqwidth() + 4
            if row is None or used + w > 280:
                row, used = ttk.Frame(self.start_names), 0
                row.pack(anchor="w", pady=(0, 4))
            used += w
            x.pack(in_=row, side="left", padx=(0, 4))
            x.lift()
            Tip(self, x, desc or "게임에 연결하면 설명을 읽어 옵니다.")

    def _grade_col(self, g):
        """등급의 (바탕, 글자) 색. 등급을 모르면 목록의 기본 색"""
        return GRADE_COL.get(self.st.d["theme"], GRADE_COL["블랙"])[g - 1] if 1 <= g <= 7 else (self.col["card"], self.col["fg"])

    def _grade_tags(self, tree):
        for g in range(8):
            bg, fg = self._grade_col(g)
            tree.tag_configure("g%d" % g, background=bg, foreground=fg)

    def _pick_start(self):
        """선천운명을 이름으로 고르는 창. 이름은 게임에서 읽으므로 세이브를 불러오기 전에도 쓸 수 있다"""
        def read():
            if not self.worker.eng.check_alive():
                raise TrainerError("게임을 먼저 켜 주세요. 운명 이름을 게임에서 읽어 옵니다.")
            return self.worker.fates()
        self.say("선천운명 목록을 읽는 중...")
        self.worker.do(read, self._open_picker)

    def _refresh_start(self, rows):
        """고른 운명의 이름·등급·설명을 지금 게임 기준으로 맞춘다"""
        now = {r[0]: [r[0], r[1], r[4], r[2]] for r in rows}
        self.st.set("start_lucks", [now.get(x[0], x) for x in self.st.d["start_lucks"]])
        self._show_start()

    def _open_picker(self, rows):
        if self.picker and self.picker.winfo_exists():
            self.picker.destroy()
        self.say("선천운명 %d개를 읽었습니다." % len(rows))
        self._refresh_start(rows)
        w = self.picker = tk.Toplevel(self.root, bg=self.col["bg"])
        w.title("선천 운명 고르기")
        w.transient(self.root)
        w.minsize(760, 520)
        g = self.st.d["picker"]
        w.geometry(g if self._on_screen(g) else "900x640+%d+%d" % (self.root.winfo_rootx() + 80, self.root.winfo_rooty() + 60))
        w.bind("<Configure>", lambda e: e.widget is w and self._picker_moved(w))
        p = ttk.Frame(w, padding=12)
        p.pack(fill="both", expand=True)
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        foot = ttk.Frame(p)
        foot.pack(side="bottom", fill="x", pady=(8, 0))
        count = ttk.Label(foot)
        count.pack(side="left")
        order = []

        def chosen():
            return [x[0] for x in self.st.d["start_lucks"]]

        def values(r):
            return ("✔" if r[0] in chosen() else "", r[1], GRADE_NAME[r[4]] if 1 <= r[4] <= 7 else "-", r[2], r[3])

        def fill():
            on = chosen()
            order[:] = sorted((r for r in rows if not r[1].startswith("role_feature")), key=lambda r: (r[0] not in on, -r[4], r[1]))
            self._fill(tree, order, q, values, lambda r: r[3], lambda r: r[4])
            count.configure(text="%d / 9개 고름 · 줄을 누르면 고르거나 뺍니다" % len(on))

        def toggle(e=None):
            it = tree.identify_row(e.y) if e else tree.focus()
            if e:
                tree.selection_set(())      # 선택 표시가 등급 색을 가리지 않게
            r = self.rows[str(tree)].get(it)
            if e and tree.identify_region(e.x, e.y) != "cell":
                return
            if not r:
                return
            now = [x for x in self.st.d["start_lucks"] if x[0] != r[0]]
            if len(now) == len(self.st.d["start_lucks"]):
                if len(now) >= 9:
                    count.configure(text="9개까지만 고를 수 있습니다. 다른 운명을 먼저 빼 주세요.")
                    return
                now.append([r[0], r[1], r[4], r[2]])
            self.st.set("start_lucks", now)
            self._show_start()
            tree.full[it][0] = "✔" if r[0] in chosen() else ""
            if it in tree.shown:
                tree.shown[it][0] = tree.full[it][0]
            tree.set(it, "0", tree.full[it][0])
            count.configure(text="%d / 9개 고름 · 줄을 누르면 고르거나 뺍니다" % len(now))

        def clear():
            self.st.set("start_lucks", [])
            self._show_start()
            fill()
        q, tree = self._table(p, bar, None, lambda: fill(), (("선택", 50), ("이름", 150), ("등급", 60), ("효과", 330), ("모드", 130)), "picker")
        w.tree = tree
        tree.column("3", stretch=True)       # 창을 넓히면 효과 칸이 늘어난다
        tree.column("4", stretch=False)
        tree.bind("<ButtonRelease-1>", toggle)
        tree.bind("<space>", lambda e: toggle())
        ttk.Button(foot, text="닫기", command=w.destroy).pack(side="right")
        ttk.Button(foot, text="모두 빼기", command=clear).pack(side="right", padx=8)
        fill()
        w.lift()

    def _on_screen(self, g):
        m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", g or "")
        if not m:
            return False
        w, h, x, y = map(int, m.groups())
        vx, vy, vw, vh = (ctypes.windll.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        return x + 80 < vx + vw and x + w > vx + 80 and vy <= y < vy + vh - 60

    def _to_box(self, p):
        """받는 사람의 이름. 인물 탭에서 고른 인물을 따라간다"""
        ttk.Label(p, text="받는 사람").pack(side="left")
        b = ttk.Label(p, textvariable=self.to_text, style="Head.TLabel")
        b.pack(side="left", padx=(8, 16))
        Tip(self, b, "인물 탭에서 고른 인물에게 지급합니다. 다른 사람에게 주려면 인물 탭에서 그 인물을 고르세요.")

    def _set_to(self, uid, name):
        self.to = (uid, name if uid else "")
        self.to_text.set(name if uid else "%s (주인공)" % name if name else "주인공")
        self._held_changed()
        self._growth_clear("")
        self._growth_seen()
        self._guide_seen()

    def _held_changed(self):
        """보유한 운명이 바뀌었을 때: '보유 중' 목록이면 목록째, 아니면 표시만 고친다"""
        if self.mine is not None:
            self._my_lucks()
        else:
            self._load_held()

    def _picked(self, tree):
        """목록에서 고른 줄 모두 (Ctrl·Shift로 여러 줄)"""
        rows = self.rows.get(str(tree), {})
        v = [rows[i] for i in tree.selection() if i in rows]
        if not v:
            self.say("목록에서 먼저 선택해 주세요.")
        return v

    def _many(self, title, rows, call, done):
        """고른 것마다 call을 실행한다. 일부가 거부돼도 나머지는 계속하고, 안 된 것은 이유와 함께 알린다"""
        if not rows or len(rows) > 30 and not messagebox.askyesno(title, "고른 %d개를 모두 추가할까요?" % len(rows), parent=self.root):
            return

        def run():
            ok, bad = [], []
            for i, r in enumerate(rows):
                try:
                    call(r)
                    ok.append(r)
                except TrainerError as x:
                    if len(rows) == 1:
                        raise
                    bad.append((r[1], str(x)))
                    if "응답하지" in str(x) or "연결되지" in str(x):
                        bad += [(y[1], "앞의 문제로 건너뛰었습니다.") for y in rows[i + 1:]]
                        break
            return ok, bad

        def end(v):
            ok, bad = v
            if ok:
                done(ok)
            if bad:
                if not ok:
                    self.say("고른 %d개를 모두 처리하지 못했습니다." % len(bad))
                more = "\n외 %d개" % (len(bad) - 10) if len(bad) > 10 else ""
                messagebox.showwarning(title, "%d개는 처리했고 %d개는 하지 못했습니다.\n\n%s%s" % (len(ok), len(bad), "\n".join("· %s: %s" % x for x in bad[:10]), more), parent=self.root)
        self.worker.do(run, end)

    @staticmethod
    def _names_of(rows):
        return ", ".join(r[1] for r in rows[:4]) + (" 외 %d개" % (len(rows) - 4) if len(rows) > 4 else "")

    def _who(self, to):
        return "%s에게 " % to[1] if to[0] else ""

    def _picker_moved(self, w):
        """창 크기와 위치는 움직임이 멈추면 저장"""
        if self.picker_job:
            self.root.after_cancel(self.picker_job)

        def save():
            self.picker_job = None
            if w.winfo_exists() and w.state() == "normal":
                self.st.set("picker", w.geometry())
        self.picker_job = self.root.after(300, save)

    def _cancel_start_lucks(self):
        self.worker.do(lambda: self.worker.eng.cancel_start_lucks(), lambda n: self.say(
            "운명 고정 %d개를 풀었습니다. 주사위를 자유롭게 굴려 주세요." % n if n else "고정된 운명이 없습니다. 주사위를 자유롭게 굴리시면 됩니다."))

    def _set_start_lucks(self):
        ids = [x[0] for x in self.st.d["start_lucks"]]
        if not ids:
            self.say("먼저 '선천 운명 고르기'에서 운명을 골라 주세요.")
            return
        if not self.vars["lockany"].get():
            self.vars["lockany"].set(True)      # 이 기능이 있어야 여러 개를 고정할 수 있다
            self._option_changed()

        def run():
            e = self.worker.eng
            if e.check_alive() and not e.flags["lockany"]:
                self.worker._apply(("lockany",))
            e.set_start_lucks(ids)
        self.worker.do(run, lambda r: self.say("운명 %d개를 고정했습니다. 주사위를 굴려 주세요." % len(ids)))

    def _sure(self, text):
        return messagebox.askokcancel("확인", text, parent=self.root)

    def _set_relic(self):
        v = self.relic.get()
        if self._sure("가지고 있는 신기를 '%s'(으)로 바꿀까요?\n되돌릴 수 있게 세이브를 따로 저장해 두는 것이 좋습니다." % v[2:]):
            self.worker.do(lambda: self.worker.eng.set_relic(int(v[0])), lambda r: self.say("신기를 바꿨습니다. 저장한 뒤 세이브를 다시 불러오세요."))

    def _set_pisces(self):
        n = self._int(self.pisces.get(), "쌍어패 점수", 0, 1000000)
        if n is not None:
            self.worker.do(lambda: self.worker.eng.pisces_point(n), lambda r: self.say("쌍어패 점수를 %d(으)로 바꿨습니다." % r))

    def _unlock_sword(self):
        if self._sure("식혼검의 특수 효과를 모두 열고 최고 단계까지 올릴까요?\n세이브에 저장하면 다시 잠글 수 없습니다."):
            self.worker.do(self.worker.eng.unlock_sword, lambda n: self.say("식혼검 효과 %d개를 새로 열었습니다." % n if n else "식혼검 효과가 이미 모두 열려 있습니다."))

    def _empty(self, where):
        """무엇이 없어지는지 먼저 보여 주고, 확인을 받은 뒤에만 없앤다"""
        e, name = self.worker.eng, {"bag": "가방", "storage": "창고"}[where]

        def ask(rows):
            if not rows:
                self.say("%s에 없앨 것이 없습니다. (비급·서적·퀘스트 아이템은 지우지 않습니다)" % name)
                return
            total = {}
            for n, c in rows:
                total[n] = total.get(n, 0) + c
            if self._ask_list("%s 비우기" % name, "%s에서 아래 %d칸을 없앱니다.\n저장하면 되돌릴 수 없습니다. 저장하기 전이라면 세이브를 다시 불러오면 돌아옵니다." % (name, len(rows)),
                              ["%s × %d" % x for x in total.items()], "없애기"):
                self.worker.do(lambda: e.clear_junk(where), lambda r: self.say("%s에서 %d칸을 없앴습니다." % (name, r)))
        self.worker.do(lambda: e.junk_list(where), ask)

    def _ask_list(self, title, text, rows, ok):
        """긴 목록을 보여 주고 확인을 받는 창. 반환: 확인을 눌렀는지"""
        w = tk.Toplevel(self.root, bg=self.col["bg"])
        w.title(title)
        w.transient(self.root)
        done = []
        ttk.Label(w, text=text, padding=(14, 12, 14, 6)).pack(anchor="w")
        foot = ttk.Frame(w, padding=(14, 6, 14, 12))
        foot.pack(side="bottom", fill="x")
        ttk.Button(foot, text="취소", command=w.destroy).pack(side="right")
        ttk.Button(foot, text=ok, command=lambda: (done.append(1), w.destroy())).pack(side="right", padx=8)
        box = ttk.Frame(w, padding=(14, 0, 14, 0))
        box.pack(fill="both", expand=True)
        lb = tk.Listbox(box, width=52, height=min(18, max(4, len(rows))), font=(FONT, 11), bg=self.col["card"], fg=self.col["fg"],
                        highlightthickness=0, relief="flat", activestyle="none")
        sb = ttk.Scrollbar(box, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        lb.insert("end", *rows)
        w.bind("<Escape>", lambda ev: w.destroy())
        w.update_idletasks()
        w.geometry("+%d+%d" % (self.root.winfo_rootx() + (self.root.winfo_width() - w.winfo_reqwidth()) // 2, self.root.winfo_rooty() + 90))
        w.grab_set()
        self.root.wait_window(w)
        return bool(done)

    def _set_level(self):
        v = self.level.get()
        if self._sure("지금 세이브의 난이도를 '%s'(으)로 바꿀까요?" % v[2:]):
            self.worker.do(lambda: self.worker.eng.game_level(int(v[0])), lambda r: self.say("난이도를 바꿨습니다."))

    def _unlock_levels(self):
        if self._sure("새 게임의 모든 난이도를 열까요?\n게임 설정에 저장되어 다시 잠글 수 없습니다."):
            self.worker.do(self.worker.eng.unlock_levels, lambda n: self.say("난이도 %d개를 새로 열었습니다." % n if n else "이미 모두 열려 있습니다."))

    def _set_intimacy(self):
        n = self._int(self.intimacy.get(), "기령 친밀도", 0, 1000000)
        if n is not None:
            self.worker.do(lambda: self.worker.eng.set_sprite_intimacy(n), lambda r: self.say("기령 %d명의 친밀도를 바꿨습니다." % r if r else "가지고 있는 기령이 없습니다."))

    def _fill_people(self):
        """인물 목록. 주인공은 정렬·검색과 관계없이 맨 위. 기본 순서는 관계 → 친밀도"""
        n = self._fill(self.htree, self.people, self.hq, lambda r: (r[1], r[8], r[2], r[3], r[4], r[7] if r[0] else ""), lambda r: "",
                       limit=0, top=lambda r: not r[0])
        self.people_count.configure(text="%d명" % n)
        self._mark_person()

    def _mark_person(self):
        """목록에서 지금 보고 있는 인물을 선택해 둔다"""
        it = next((i for i, r in self.rows[str(self.htree)].items() if r[0] == self.person), None)
        if it and self.htree.selection() != (it,):
            self.htree.selection_set(it)

    def _pick_person(self):
        s = self.htree.selection()
        r = self.rows[str(self.htree)].get(s[0]) if s else None
        if r and r[0] != self.person:      # 목록을 새로 채우며 다시 선택된 경우에는 고치던 값을 지우지 않는다
            if self._changed_attrs():
                self.say("적용하지 않은 변경은 취소했습니다.")
            self._show_person(r[0])

    def _changed_attrs(self):
        return [(k, n) for k, n in ATTRS if k in self.attr_old and self.attr[k].get().strip() != str(self.attr_old[k])]

    def _show_person(self, uid):
        """인물의 능력치와 얼굴 그림을 불러온다"""
        self.person, self.attr_old = uid, {}
        for v in self.attr.values():
            v.set("")
        self._person_head()
        self._set_to(uid, next((x[1] for x in self.people if x[0] == uid), ""))
        self._load_attrs()
        self.prof = None
        self._draw_profile()
        self._load_profile()
        if self.face_job:
            self.root.after_cancel(self.face_job)
        self.face_box.configure(image=self.no_face, text="불러오는 중…")
        self.face_job = self.root.after(200, self._load_face, uid)      # 방향키로 빠르게 넘길 때 모두 그리지 않게 한다

    def _person_head(self):
        uid = self.person
        r = next((x for x in self.people if x[0] == uid), None)
        if r:
            self.person_name.configure(text=r[1])
            self.person_info.configure(text="\n".join(x for x in (r[8], "%s · %s세" % (r[2], r[3]), r[4], "친밀도 %s" % r[7] if uid else "") if x))

    def _load_face(self, uid):
        self.face_job = None

        def read():
            if uid != self.person:
                return None
            try:
                return png(*self.worker.eng.face(uid))
            except TrainerError:
                return b""

        def done(d):
            if uid != self.person or d is None:
                return
            if d:
                self.face_pic = tk.PhotoImage(master=self.root, data=d)
            self.face_box.configure(image=self.face_pic if d else self.no_face, text="" if d else "그림을 불러오지 못했습니다")
        self.worker.do(read, done)

    def _load_attrs(self):
        uid = self.person or ""

        def done(d):
            if uid != (self.person or ""):
                return
            self.attr_old = d
            for k, v in d.items():
                self.attr[k].set(str(v))
        self.worker.do(lambda: self.worker.eng.read_attrs(uid), done)

    # ---------------- 인물의 장착·운명
    def _load_profile(self, say=""):
        """장착과 운명을 읽어 다시 그린다. say: 다 읽은 뒤 알릴 말"""
        uid, e = self.person or "", self.worker.eng

        def done(d):
            if uid != (self.person or "") or not isinstance(d, dict) or "worn" not in d:
                return
            if d != self.prof or uid != self.prof_uid:
                self.prof, self.prof_uid = d, uid
                self._draw_profile()
            if say:
                self.say(say)
            if self.prof_job:
                self.root.after_cancel(self.prof_job)
            self.prof_job = self.root.after(250, self._load_martials, uid)      # 빠르게 넘길 때 모두 읽지 않게 한다
        self.worker.do(lambda: e.profile(uid), done)

    def _load_martials(self, uid):
        """장착한 무예의 품질과 부가 효과를 하나씩 읽는다 (게임 함수를 여러 번 불러 조금 걸린다)"""
        self.prof_job = None
        if uid != (self.person or "") or not self.prof:
            return
        x = next((x for x in self.prof["worn"] if x[3] and x[4] and (uid, x[3], x[4]) not in self.minfo), None)
        if not x:
            return
        key = (uid, x[3], x[4])

        def read():
            try:
                return self.worker.eng.martial_info(uid, x[3]) if uid == (self.person or "") else None
            except TrainerError as err:
                return str(err)

        def done(v):
            if v is None:
                return
            if len(self.minfo) > 400:
                self.minfo.clear()
            self.minfo[key] = v
            if uid == (self.person or "") and self.prof:
                w = self.prof_chips.get(x[0])
                if w and w.winfo_exists():
                    self._paint_martial(w, x)
                self._load_martials(uid)
        self.worker.do(read, done)

    def _chip(self, parent, text, grade, about, menu):
        """누르면 할 수 있는 일이 나오는 작은 칸. about: 마우스를 올렸을 때의 설명, menu: 누를 때 [(이름, 할 일)]을 돌려주는 함수"""
        bg, fg = self._grade_col(grade)
        w = tk.Label(parent, text=text, bg=bg, fg=fg, font=(FONT, 11), padx=8, pady=3, cursor="hand2" if menu else "")
        w.tip, w.menu = Tip(self, w, about), menu
        if menu:
            w.bind("<Button-1>", lambda e: self._popup(w, e))
            w.bind("<Button-3>", lambda e: self._popup(w, e))
        return w

    def _popup(self, w, e):
        c = self.col
        m = tk.Menu(self.root, tearoff=0, bg=c["card"], fg=c["fg"], activebackground=c["sel"], activeforeground="#ffffff", font=(FONT, 11), bd=1)
        for name, fn in w.menu():
            m.add_command(label=name, command=fn)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _martial_base(self, kind, i):
        """무예 번호의 목록 행 (이름·설명)"""
        return self.martial_by.get((kind, i))

    def _paint_martial(self, w, x):
        """장착 칸 하나의 이름·색·설명"""
        part, kind, _, sole, row = x
        if not sole or not row:
            w.configure(text="비어 있음")
            w.tip.text = "%s 칸이 비어 있습니다. 눌러서 장착할 수 있습니다." % part
            return
        r, v = self._martial_base(kind, row[1]), self.minfo.get((self.person or "", sole, row))
        realm = self.grade_names.get(row[2], "%d단계" % row[2])
        name = r[1] if r else "무예 %d" % row[1]
        if type(v) is not tuple:
            w.configure(text="%s · %s" % (name, realm))
            w.tip.text = "%s\n%s · %s\n\n%s" % (name, part, realm, v or "자세한 내용을 읽는 중입니다…")
            return
        full, q, desc, more, step, exp, top = v
        bg, fg = self._grade_col(q)
        w.configure(text="%s · %s" % (full if kind == 4 and full else name, realm), bg=bg, fg=fg)      # 심법은 표의 이름이 '식', '공'뿐이라 게임이 붙인 이름을 쓴다
        kind_name = r[5] if r else part
        w.tip.text = "\n".join([full or name, " · ".join(z for z in (kind_name, realm, "품질 %d %s" % (q, GRADE_NAME[q]) if 1 <= q <= 6 else "", "숙련도 %s (%d/%d)" % (step, exp, top) if top else "") if z),
                                "", desc.strip() or "설명이 없습니다."] + (["", "부가 효과"] + ["· " + z for z in more] if more else []))

    def _draw_profile(self):
        """장착과 운명 칸들을 다시 그린다"""
        if not hasattr(self, "prof_box"):
            return
        if Tip.now:
            Tip.now.destroy()
            Tip.now = None
        for x in self.prof_box.winfo_children():
            x.destroy()
        self.prof_chips, d = {}, self.prof
        self._fill_builds()
        if not d:
            ttk.Label(self.prof_box, text="장착과 운명은 세이브를 불러오면 여기에 나옵니다.", style="Sub.TLabel").pack(anchor="w")
            return

        def head(text, add=None):
            f = ttk.Frame(self.prof_box)
            f.pack(fill="x", pady=(10 if self.prof_box.winfo_children()[1:] else 0, 4))
            ttk.Label(f, text=text, style="Head.TLabel").pack(side="left")
            if add:
                ttk.Button(f, text="추가", style="Small.TButton", width=5, command=add).pack(side="left", padx=10)
            return f
        ttk.Label(head("장착"), text="칸을 누르면 바꿀 수 있고, 마우스를 올리면 설명이 나옵니다.", style="Sub.TLabel").pack(side="left", padx=10)
        g = ttk.Frame(self.prof_box)
        g.pack(fill="x")
        for c in (0, 1):
            g.columnconfigure(c * 2 + 1, weight=1, uniform="worn")
        for i, x in enumerate(d["worn"]):
            r, c = divmod(i, 2)
            ttk.Label(g, text=x[0], style="Sub.TLabel").grid(row=r, column=c * 2, sticky="e", padx=(4, 6), pady=2)
            w = self.prof_chips[x[0]] = self._chip(g, "", 0, "", lambda x=x: self._worn_menu(x))
            w.configure(anchor="w")
            w.grid(row=r, column=c * 2 + 1, sticky="ew", padx=(0, 8), pady=2)
            self._paint_martial(w, x)
        gear = [self.item_by[i] for i in d["gear"] if i in self.item_by]
        if gear:
            head("장비")
            f = Flow(self.prof_box)
            f.pack(fill="x")
            for r in gear:
                f.add(self._chip(f, r[1], r[4][0] if r[4] else 0, self._about(r, r[4][0] if r[4] else 0, self._item_kind(r), self._effect(r)), None))
            f.lay()
        hide = getattr(self.worker.eng, "hidden", None)
        hide = hide if isinstance(hide, set) else set()
        more = [x for x in d["lucks"] if x[0] not in hide]
        fate = [x for x in more if self._luck_name(x[0])[1] == "역천개명"]
        rest = sorted((x for x in more if x not in fate), key=lambda x: (x[1] < 0, x[1]))      # 곧 끝나는 것부터
        for title, rows, add in (("선천운명", [(i, -1, n) for n, (i, _) in enumerate(d["born"]) if i], None),
                                 ("역천개명", [x + (None,) for x in fate], lambda: self._pick_luck("역천개명")),
                                 ("후천운명", [x + (None,) for x in rest], lambda: self._pick_luck("후천운명"))):
            head(title, add)
            f = Flow(self.prof_box)
            f.pack(fill="x")
            for i, left, at in rows:
                name, kind, grade, about = self._luck_name(i)
                left_text = "%d개월" % left if left >= 0 else ""
                w = self._chip(f, name + (" (%s)" % left_text if left_text else ""), grade, about + ("\n\n남은 기간: %s" % left_text if left_text else ""),
                               lambda i=i, left=left, at=at, title=title: self._luck_menu(title, i, left, at))
                f.add(w)
            if not rows:
                f.add(ttk.Label(f, text="없음", style="Sub.TLabel"))
            f.lay()

    def _fill_builds(self):
        names = [x["name"] for x in self.builds.of(self.prof["unit"])] if self.prof and self.prof.get("unit") else []
        self.build_box.configure(values=names)
        if self.build.get() not in names:
            self.build.set(names[0] if names else "")

    def _build_now(self):
        return next((x for x in self.builds.of((self.prof or {}).get("unit", "")) if x["name"] == self.build.get()), None)

    def _save_build(self):
        d = self.prof
        if not d or not d.get("unit"):
            self.say("먼저 목록에서 인물을 골라 주세요.")
            return
        worn = []
        for part, kind, at, sole, row in d["worn"]:
            r = self._martial_base(kind, row[1]) if row else None
            worn.append([part, kind, at, sole if row else "", row[1] if row else 0, r[1] if r else ""])
        if not any(x[3] for x in worn):
            self.say("장착한 무예나 심법이 없어 저장할 것이 없습니다.")
            return
        name = simpledialog.askstring("빌드 저장", "빌드 이름 (예: 보스용, 사냥용)", parent=self.root, initialvalue=self.build.get())
        name = (name or "").strip()[:30]
        if not name:
            return
        old = next((x for x in self.builds.of(d["unit"]) if x["name"] == name), None)
        if old and not messagebox.askyesno("빌드 저장", "'%s' 빌드가 이미 있습니다. 지금 구성으로 덮어쓸까요?" % name, parent=self.root):
            return
        new = {"name": name, "unit": d["unit"], "saved": time.strftime("%Y-%m-%d %H:%M"), "worn": worn}
        if old:
            old.update(new)
        else:
            self.builds.d.append(new)
        self.build.set(name)
        self._builds_changed("'%s' 빌드를 저장했습니다. (무예·심법 %d개)" % (name, sum(1 for x in worn if x[3])))

    def _builds_changed(self, msg):
        self.say(msg if self.builds.save() else "빌드를 파일에 저장하지 못했습니다. 폴더 쓰기 권한을 확인해 주세요.")
        self._fill_builds()

    def _del_build(self):
        x = self._build_now()
        if x and self._sure("'%s' 빌드를 삭제할까요?" % x["name"]):
            self.builds.d.remove(x)
            self._builds_changed("'%s' 빌드를 삭제했습니다." % x["name"])

    def _use_build(self):
        x, uid, e = self._build_now(), self.person or "", self.worker.eng
        if not x:
            self.say("이 인물에게 저장한 빌드가 없습니다. 먼저 '지금 구성 저장…'을 눌러 주세요.")
            return
        rows = [tuple(r[:5]) for r in x["worn"]]
        label = {r[0]: r[5] for r in x["worn"]}

        def msg(bad):
            if bad:
                messagebox.showwarning("빌드 장착", "아래 칸은 장착하지 못했습니다.\n\n" + "\n".join("· %s%s: %s" % (p, " (%s)" % label[p] if label.get(p) else "", why) for p, why in bad), parent=self.root)
            return "'%s' 빌드를 장착했습니다.%s" % (x["name"], " 못 한 칸 %d개" % len(bad) if bad else "")
        self._edit(lambda: e.apply_build(uid, rows), msg)

    def _rename_person(self):
        """성과 이름을 적는 작은 창"""
        uid, e = self.person, self.worker.eng
        if uid is None:
            self.say("먼저 목록에서 인물을 골라 주세요.")
            return

        def show(now):
            c = self.col
            w = self.renamer = tk.Toplevel(self.root, bg=c["bg"])
            w.title("이름 바꾸기")
            w.transient(self.root)
            w.resizable(False, False)
            w.geometry("+%d+%d" % (self.root.winfo_rootx() + 520, self.root.winfo_rooty() + 180))
            f = ttk.Frame(w, padding=16)
            f.pack()
            ttk.Label(f, text="지금 이름: %s" % ("".join(now) or NONAME)).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            w.vars, both = [tk.StringVar(value=x.strip()) for x in now], all(x.strip() for x in now)
            w.gap = tk.BooleanVar(value=not both or now[0] != now[0].rstrip() or now[1] != now[1].lstrip())      # 게임은 '영 ' + '호충'처럼 띄어쓰기를 넣어 저장한다
            for i, (n, v) in enumerate(zip(("성", "이름"), w.vars)):
                ttk.Label(f, text=n).grid(row=i + 1, column=0, sticky="e", padx=(0, 8), pady=3)
                x = ttk.Entry(f, textvariable=v, width=20)
                x.grid(row=i + 1, column=1, sticky="w")
                x.bind("<Return>", lambda e: go())
                if i:
                    x.focus_set()
            note = ttk.Label(f, text="한쪽은 비워도 됩니다. 각각 %d글자까지입니다." % NAME_MAX, style="Sub.TLabel")
            note.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 4))
            ttk.Checkbutton(f, text="성과 이름 사이 띄어쓰기", variable=w.gap).grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 10))

            def go():
                a, b = (v.get().strip() for v in w.vars)
                bad = "이름을 적어 주세요." if not a + b else "각각 %d글자까지 쓸 수 있습니다." % NAME_MAX if max(len(a), len(b)) > NAME_MAX else \
                    "쓸 수 없는 글자가 있습니다: < > | , _ \\ \" { } # $ &" if re.search(r'[<>|,_\\"{}#$&\x00-\x1f]', a + b) else ""
                if bad:
                    note.configure(text=bad, foreground=self.col["bad"])
                    return
                a += " " if a and b and w.gap.get() else ""
                w.destroy()
                if a + b != "".join(now):
                    self.worker.do(lambda: e.set_name(uid, a, b), lambda _: done(a + b))

            def done(name):
                self.people = [r[:1] + (name,) + r[2:] if r[0] == uid else r for r in self.people]
                self.npcs = [r[:1] + (name,) + r[2:] if r[0] == uid else r for r in self.npcs]
                self._fill_npcs()
                self._fill_people()
                self._mark_person()
                if uid == self.person:
                    self._person_head()
                    self._set_to(uid, name)
                self.say("이름을 바꿨습니다: %s → %s. 게임을 저장해야 남습니다." % ("".join(now) or NONAME, name))
            b = ttk.Frame(f)
            b.grid(row=5, column=0, columnspan=2, sticky="e")
            ttk.Button(b, text="바꾸기", style="Go.TButton", command=go).pack(side="left", padx=8)
            ttk.Button(b, text="취소", command=w.destroy).pack(side="left")
            w.go = go
            w.lift()
        self.worker.do(lambda: e.read_name(uid), show)

    def _luck_name(self, i):
        """운명 번호의 (이름, 구분, 등급, 설명)"""
        r = self.names.get(i)
        if not r:
            return "운명 %d" % i, "기타", 0, "이 운명의 설명을 찾지 못했습니다."
        return r[1], self._luck_kind(r), self._luck_level(i), self._about(self._told(r), self._luck_level(i), self._luck_kind(r), self._terms(r))

    def _edit(self, fn, msg):
        """인물의 것을 고치고 다시 읽는다. msg: 끝난 뒤 알릴 말"""
        to = self.to

        def done(v):
            if to[0] == (self.person or ""):
                self._load_profile("%s%s" % (to[1] + ": " if to[0] else "", msg(v) if callable(msg) else msg))
            self._held_changed()
        self.worker.do(fn, done)

    def _worn_menu(self, x):
        part, kind, at, sole, _ = x
        out = [("바꾸기…" if sole else "장착하기…", lambda: self._pick_martial(x))]
        if sole:
            uid, e = self.person or "", self.worker.eng

            def master():
                e.set_mastery(uid, sole)
            out += [("숙련도 최대로", lambda: (self.minfo.clear(), self._edit(master, "%s 숙련도를 최대로 올렸습니다." % part))),
                    ("장착 해제", lambda: self._edit(lambda: e.unequip_martial(uid, kind, at), "%s 장착을 풀었습니다. 배운 것은 그대로 남습니다." % part))]
        return out

    def _luck_menu(self, title, i, left, at):
        uid, e, name = self.person or "", self.worker.eng, self._luck_name(i)[0]
        out = [("바꾸기…", lambda: self._pick_luck(title, i, at))]
        if at is not None:      # 선천운명은 칸이 정해져 있어 바꾸기만 한다
            return out
        if left >= 0:
            def months():
                n = simpledialog.askinteger("남은 기간", "%s의 남은 개월 (1~9999)" % name, parent=self.root, initialvalue=left, minvalue=1, maxvalue=9999)
                if n:
                    self._edit(lambda: e.set_luck_months(uid, i, n), "%s의 남은 기간을 %d개월로 바꿨습니다." % (name, n))
            out += [("남은 기간 바꾸기…", months), ("사라지지 않게", lambda: self._edit(lambda: e.set_luck_months(uid, i, -1), "%s이(가) 사라지지 않게 했습니다." % name))]

        def drop():
            if self._sure("%s 운명을 삭제할까요?" % name):
                self._edit(lambda: e.del_luck(i, uid), "%s 운명을 삭제했습니다." % name)
        return out + [("삭제", drop)]

    def _choose(self, title, note, rows, cols, show, grade, about, ok, many=False, tools=None):
        """고르는 창. rows: 함수(지금 보여 줄 행들), ok: 고른 행들로 할 일, tools: 위쪽에 칸을 더 넣는 함수(틀, 다시 채우기)"""
        if self.chooser and self.chooser.winfo_exists():
            self.chooser.destroy()
        w = self.chooser = tk.Toplevel(self.root, bg=self.col["bg"])
        w.title(title)
        w.transient(self.root)
        w.minsize(720, 460)
        g = self.st.d["chooser"]
        w.geometry(g if self._on_screen(g) else "920x640+%d+%d" % (self.root.winfo_rootx() + 80, self.root.winfo_rooty() + 60))
        p = ttk.Frame(w, padding=12)
        p.pack(fill="both", expand=True)
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        foot = ttk.Frame(p)
        foot.pack(side="bottom", fill="x", pady=(8, 0))
        fill = lambda: self._fill(tree, rows(), q, show, lambda r: r[3], grade, limit=0)
        q, tree = self._table(p, bar, None, fill, cols, "choose_" + cols[0][0])
        tree.configure(selectmode="extended" if many else "browse")
        RowTip(self, tree, about)

        def go(e=None):
            if e and tree.identify_region(e.x, e.y) != "cell":
                return
            v = [self.rows[str(tree)][i] for i in tree.selection() if i in self.rows[str(tree)]]
            if v:
                w.destroy()
                ok(v)
        tree.bind("<Double-1>", go)
        if tools:
            tools(bar, fill)
        ttk.Button(foot, text="취소", command=w.destroy).pack(side="right")
        ttk.Button(foot, text="고르기", style="Go.TButton", command=go).pack(side="right", padx=8)
        t = ttk.Label(foot, text=note, style="Sub.TLabel", justify="left")
        t.pack(side="left", fill="x", expand=True)
        t.bind("<Configure>", lambda e: t.configure(wraplength=max(e.width - 8, 200)))
        w.tree, w.go, w.job = tree, go, None

        def moved(e):
            if e.widget is w:
                if w.job:
                    w.after_cancel(w.job)
                w.job = w.after(300, lambda: w.state() == "normal" and self.st.set("chooser", w.geometry()))
        w.bind("<Configure>", moved)
        fill()
        w.lift()

    def _pick_luck(self, title, old=None, at=None):
        """old: 바꿀 운명(없으면 추가), at: 선천운명의 칸 번호"""
        uid, e, held = self.person or "", self.worker.eng, {i for k in ("born", "lucks") for i, _ in (self.prof or {}).get(k, [])}
        rows = sorted((r for r in self.lucks if self._luck_kind(r) == title and r[0] not in held and r[1] != "(이름 없음)" and not r[1].startswith("role_feature")),
                      key=lambda r: (-self._luck_level(r[0]), r[1]))
        name = self._luck_name(old)[0] if old is not None else ""

        def ok(v):
            new = v[0]
            if old is None:
                self._edit(lambda: [e.add_luck(r[0], uid) for r in v], "%s 운명을 추가했습니다." % self._names_of(v))
            elif at is not None:
                self._edit(lambda: e.set_born_luck(uid, at, new[0]), "선천운명을 바꿨습니다: %s → %s" % (name, new[1]))
            else:
                self._edit(lambda: e.replace_luck(uid, old, new[0]), "%s을 바꿨습니다: %s → %s" % (title, name, new[1]))
        self._choose("%s 추가" % title if old is None else "%s 바꾸기: %s" % (title, name),
                     "Ctrl이나 Shift를 누른 채 누르면 여러 개를 고릅니다." if old is None else "두 번 누르거나 고르기를 누르면 바꿉니다.", lambda: rows,
                     (("등급", 56), ("이름", 150), ("모드", 120), ("설명", 330)), lambda r: (grade_name(self._luck_level(r[0])), r[1], r[3], self._told(r)[2]), lambda r: self._luck_level(r[0]),
                     lambda r: self._about(self._told(r), self._luck_level(r[0]), title, self._terms(r)), ok, old is None)

    def _pick_martial(self, x):
        """장착 칸 하나에 넣을 무예. 이미 배운 것과 새로 만들 것을 함께 보여 준다"""
        part, kind, at, _, _ = x
        uid, e = self.person or "", self.worker.eng
        mine = []
        for sole, row in (self.prof or {}).get("known", []):
            if row[0] == kind:
                r = self._martial_base(kind, row[1])
                b = r or (row[1], "무예 %d" % row[1], "", "", (0, 0, 0, ""), part, kind)
                mine.append((sole,) + b[1:7] + (row[2],))
        new = [r for r in self.martial if r[6] == kind]
        known = lambda r: type(r[0]) is str
        realm = lambda r: self.grade_names.get(r[7], "") if known(r) else self._realms(r)

        def about(r):
            return self._about(self._told(r), 0, " · ".join(z for z in ("이미 배운 것" if known(r) else r[5], school(r), realm(r), "" if known(r) or "&" not in r[2] else self._basis(r)) if z), self._terms(r))

        def ok(v):
            r = v[0]
            if known(r):
                self._edit(lambda: e.equip_martial(uid, at, r[0]), "%s 칸에 %s을(를) 장착했습니다." % (part, r[1]))
                return
            pick, q = next((g for g, n in self.grade_names.items() if n == self.grade.get()), None), int(self.quality.get()[0])

            def run():
                lo, hi = r[4][1:3]
                g = min(max(pick or (e.person_grade(uid) if uid else e.player_grade()), lo), hi if hi > 0 else 99)
                e.put_martial(uid, kind, at, r[0], g, q)
                return g
            self._edit(run, lambda g: "%s 칸에 %s을(를) 배워 장착했습니다. (%s, 품질 %d)" % (part, r[1], self.grade_names.get(g, g), q))

        def tools(bar, fill):
            def save():
                self.st.set("grade", self.grade.get())
                self.st.set("quality", self.quality.get())
                self._fill_martial()
            ttk.Label(bar, text="새로 만들 경지").pack(side="left")
            self._combo(bar, self.grade, self.grade_box.cget("values"), 9, save)
            ttk.Label(bar, text="품질").pack(side="left")
            self._combo(bar, self.quality, QUALITY, 7, save)
        self._choose("%s 칸에 장착할 무예" % part, "새로 배우는 것은 숙련도가 최대로 들어갑니다. 원래 있던 것은 배운 것으로 남아 다시 고를 수 있습니다.", lambda: mine + new,
                     (("구분", 66), ("이름", 140), ("계열", 50), ("경지", 100), ("모드", 100), ("설명", 220)),
                     lambda r: ("배운 것" if known(r) else r[5], r[1], school(r), realm(r), r[3], self._told(r)[2]), None, about, ok, tools=tools)

    def _apply_attrs(self):
        if not self.attr_old:
            self.say("먼저 목록에서 인물을 골라 주세요.")
            return
        ch, uid = [], self.person or ""
        for k, n in self._changed_attrs():
            v = self._int(self.attr[k].get().strip(), n, -1000000000, 2000000000)
            if v is None:
                return
            ch.append((k, v))
        if not ch:
            self.say("바뀐 값이 없습니다.")
            return

        def run():
            for k, v in ch:
                self.worker.eng.write_attr(k, v, uid)

        def done(_):
            who = next((r[1] for r in self.people if r[0] == uid), "주인공")
            self.say("%s: 능력치 %d개를 적용했습니다." % (who, len(ch)))
            if uid == (self.person or ""):
                self._load_attrs()
        self.worker.do(run, done)

    @staticmethod
    def _about(r, grade=0, kind="", more=""):
        """목록 한 줄의 설명: 이름, 등급·종류·모드, 전체 설명, more: 효과나 용어 풀이"""
        info = " · ".join(x for x in (kind, GRADE_NAME[grade] if 1 <= grade <= 7 else "", "모드: " + r[3] if r[3] else "") if x)
        return "\n".join([r[1]] + ([info] if info else []) + ["", r[2].strip() or "설명이 없습니다."] + (["", more] if more else []))

    @staticmethod
    def _effect(r):
        """아이템을 쓰거나 지녔을 때 오르는 수치"""
        return r[4][4] if len(r[4]) > 4 else ""

    def _basis(self, r=None):
        """무예 설명의 수치를 어느 경지와 품질로 계산했는지"""
        g, q = self._level_of(r)
        return "%s, 품질 %d 기준" % (self.grade_names.get(g, "%d단계" % g), q)

    def _level_of(self, r):
        """(경지, 품질): 무예는 넣을 비급과 같은 것, 운명은 주인공 경지"""
        if len(r) <= 5:
            return self.my_grade, 0
        lo, hi = r[4][1:3] if len(r[4]) > 2 else (0, 0)
        g = next((g for g, n in self.grade_names.items() if n == self.grade.get()), 0) or self.my_grade
        return min(max(g, lo), hi if hi > 0 else 99), int(self.quality.get()[0])

    def _told(self, r):
        """설명의 자리표시를 실제 수치와 용어로 바꾼 행"""
        if not re.search(r"[&$]", r[2]):
            return r
        return r[:2] + (clean(self.worker.eng.values.text(r[2], *self._level_of(r))),) + r[3:]

    def _terms(self, r):
        """설명에 나온 용어(유혈, 검참 …)의 풀이"""
        v = self.worker.eng.values
        out = []
        for k in dict.fromkeys(re.findall(r"\$(\w+)\$", r[2])):
            if v.terms.get(k + "_desc"):
                out.append("· %s: %s" % (v.terms.get(k, k), clean(v.text(v.terms[k + "_desc"], *self._level_of(r)))))
        return "\n".join(out)

    def _luck_kind(self, r):
        """운명의 구분. 역천개명은 게임의 역천개명 표에 있는 것, 선천·후천은 운명 종류(type) 1·2"""
        if r[0] in self.fate_ids:
            return "역천개명"
        return {1: "선천운명", 2: "후천운명", 3: "역천개명"}.get(r[4][0] if len(r) > 4 and r[4] else 0, "기타")

    def _luck_level(self, i):
        r = self.names.get(i)
        return r[4][1] if r and len(r) > 4 and len(r[4]) > 1 else 0

    def _paint_names(self, tree, grade, col):
        """이름 칸(col)을 등급 색으로 칠한다. grade: 행의 등급(1~7)"""
        by = {}
        for it, r in self.rows[str(tree)].items():
            by.setdefault(grade(r), []).append(it)
        for g, its in by.items():
            if not 1 <= g <= 7:
                continue
            try:
                tree.tk.call(tree, "tag", "cell", "add", "g%d" % g, tuple((it, col) for it in its))
            except tk.TclError:
                for it in its:
                    tree.item(it, tags=("g%d" % g,))      # Tk 8.6은 칸별 색이 없어 줄 전체를 칠한다

    def _fill(self, tree, rows, q, show, mod, grade=None, col="1", limit=500, top=None):
        """rows: 원본 행, show: 화면에 보일 값, mod: 모드 이름, grade: 이름 칸(col)을 칠할 등급, limit: 보여 줄 최대 개수(0=모두), top: 항상 맨 위에 둘 행"""
        tree.delete(*tree.get_children())
        text = q.get().strip().lower()
        only = bool(q.mod and q.mod.get())
        self.rows[str(tree)] = keep = {}
        tree.full, tree.tall, tree.shown = {}, {}, {}
        found = []
        for r in rows:
            if only and not mod(r):
                continue
            v = [" ".join(str(x).split()) for x in show(r)]
            if not text or any(text in x.lower() for x in v) or top and top(r):
                found.append((v, r))
        c, down = self.st.d["sort"].get(tree.sort_name) or (-1, False)
        for i, t in enumerate(tree.titles):
            tree.heading(str(i), text=t + ((" ▼" if down else " ▲") if i == c else ""))
        if 0 <= c < len(tree.titles):       # 500개로 자르기 전에 정렬하고, 빈칸은 방향과 관계없이 맨 뒤에 둔다
            realms = [x for _, x in sorted(self.grade_names.items())]
            full = [x for x in found if x[0][c].strip()]
            full.sort(key=lambda x: sort_key(tree.titles[c], x[0][c], realms), reverse=down)
            found = full + [x for x in found if not x[0][c].strip()]
        if top:
            found.sort(key=lambda x: not top(x[1]))
        for v, r in found[:limit or None]:
            it = tree.insert("", "end", values=v)
            keep[it], tree.full[it] = r, v
        self._rewrap(tree, True)
        n = len(found)
        if grade:
            self._paint_names(tree, grade, col)
        return n

    def _item_kind(self, r):
        """게임의 세부 종류 이름. 이름이 없는 종류는 큰 분류로 대신한다"""
        n = self.itypes.get(r[4][2], "") if len(r[4]) > 2 else ""
        return n or item_group(r)

    def _realm(self, r):
        """아이템의 경지 이름. 게임 자료에 경지가 없으면 빈칸"""
        g = r[4][3] if len(r[4]) > 3 else 0
        return self.grade_names.get(g, "%d단계" % g) if g > 0 else ""

    def _realms(self, r):
        """무예가 존재하는 경지의 범위 (예: 축기경~오도경)"""
        lo, hi = r[4][1:3] if len(r[4]) > 2 else (0, 0)
        a, b = (self.grade_names.get(g, "%d단계" % g) if g > 0 else "" for g in (max(lo, 1) if hi > 0 else lo, hi))
        return a if a == b else "%s~%s" % (a, b)

    def _item_subs(self):
        """세부 종류 목록을 지금 고른 큰 분류에 있는 것으로 맞춘다"""
        g = self.item_group.get()
        v = sorted({self._item_kind(r) for r in self.items if g in ("전체", item_group(r))})
        self.sub_box.configure(values=["전체"] + v)
        if self.items and self.item_sub.get() not in v:
            self.item_sub.set("전체")

    def _fill_items(self):
        g, k, m, c = self.item_group.get(), self.item_sub.get(), self.item_realm.get(), self.item_grade.get()
        color = lambda r: grade_name(r[4][0] if r[4] else 0)
        self._fill(self.itree, [r for r in self.items if g in ("전체", item_group(r)) and k in ("전체", self._item_kind(r)) and m in ("전체", self._realm(r) or "없음")
                                and c in ("전체", color(r))], self.iq,
                   lambda r: (r[0], self._item_kind(r), color(r), r[1], self._realm(r), self._effect(r), r[3], r[2]), lambda r: r[3],
                   lambda r: r[4][0] if r[4] else 0, "3")

    def _fill_lucks(self):
        rows = self.lucks
        if self.mine is not None:
            rows = [self.names.get(i, (i, "(알 수 없음)", "", "")) for i in self.mine]
        g, k, level = self.luck_group.get(), self.luck_grade.get(), lambda r: self._luck_level(r[0])
        # 게임에 이름이 없는 운명은 보유 중일 때만 보여 준다
        rows = [r for r in rows if g in ("전체", self._luck_kind(r)) and k in ("전체", grade_name(level(r))) and (r[1] != NONAME or self.mine is not None)]
        self._fill(self.ltree, rows, self.lq, lambda r: (r[0], self._luck_kind(r), grade_name(level(r)), r[1], self._held_mark(r[0]), r[3], self._told(r)[2]), lambda r: r[3], level, "3")

    def _fill_martial(self):
        k, s = self.kind.get(), self.school.get()
        g = next((g for g, n in self.grade_names.items() if n == self.grade.get()), 0)      # 0 = 내 경지
        self._fill(self.mtree, [r for r in self.martial if (k in ("전체", r[5]) or k == "심법" and r[6] == 4) and s in ("전체", school(r))
                                and (not g or r[4][1] <= g and (r[4][2] <= 0 or g <= r[4][2]))], self.mq,      # 고른 경지에 없는 무예는 뺀다
                   lambda r: (r[0], r[5], school(r), r[1], self._realms(r), r[3], self._told(r)[2]), lambda r: r[3],
                   lambda r: int(self.quality.get()[0]), "3")      # 무예는 추가할 비급의 품질이 색을 정한다

    def _npc_mod(self, r):
        """이 월드 NPC를 추가한 모드. 월드 추가 표는 이름과 성별을 함께 비교한다"""
        k = norm(r[1])
        for sex, mod in self.added.get(k, ()):
            if sex not in SEX or SEX[sex] == r[2]:
                return mod
        return self.mods.npc_names.get(k, "") if self.mods else ""

    def _story_rows(self):
        """월드에 없는 NPC까지 포함한 게임 설정 목록: (ID, 이름, 성별, 구분, 모드)"""
        return ([(r[0], full_name(r), SEX.get(r[4][0], "-"), "월드에 추가", r[3] or "모드") for r in self.data.get("addnpc", [])]
                + [(r[0], r[1], "-", "대화·이벤트", r[3]) for r in self.data.get("story", []) if r[1] != NONAME or r[3]])

    def _fill_npcs(self):
        story = self.npc_view.get() != NPC_VIEWS[0]
        for c, n in ((3, "구분" if story else "경지"), (4, "ID" if story else "위치")):
            self.ntree.titles[c] = n
        if story:
            n = self._fill(self.ntree, self._story_rows(), self.nq, lambda r: (r[1], r[2], "-", r[3], r[0], "-", r[4]), lambda r: r[4])
            self.npc_count.configure(text="%d명%s" % (n, " (500명까지 표시)" if n > 500 else ""))
            return
        n = self._fill(self.ntree, self.npcs, self.nq, lambda r: (r[1], r[2], r[3], r[4], "%d, %d" % (r[5], r[6]), r[7], self._npc_mod(r)),
                       self._npc_mod)
        self.npc_count.configure(text="%d명%s" % (n, " (500명까지 표시)" if n > 500 else ""))

    def _fill_places(self):
        self._fill(self.ptree, self.places, self.pq, lambda r: (r[0], r[1], "%d, %d" % r[2:4]), lambda r: "")

    def _fill_extra(self):
        self._fill(self.etree, self.data.get(EXTRA.get(self.extra.get()), []), self.eq,
                   lambda r: (r[0], r[1], r[3], self._told(r)[2]), lambda r: r[3])

    def _selected(self, tree):
        s = tree.selection()
        if not s:
            self.say("목록에서 먼저 선택해 주세요.")
            return None
        return self.rows[str(tree)].get(s[0])

    def _item_ranks(self):
        """목록에서 고른 아이템과 이름·종류·경지가 같고 품계만 다른 것들을 품계 칸에 넣는다"""
        s = self._picked_items()
        r = s[0] if len(s) == 1 else None      # 여러 줄을 고르면 품계는 각 줄 그대로다
        self.ranks = {}
        if r:
            key = lambda x: (item_rank(x[1])[1], x[4][2:4])
            mine, same = item_rank(r[1])[0], {}
            for x in sorted((x for x in self.items if x[1] != NONAME and key(x) == key(r)), key=lambda x: abs(x[0] - r[0])):
                same.setdefault(item_rank(x[1])[0], x)      # 같은 품계가 여럿이면 번호가 가장 가까운 것
            same[mine] = r
            name = {k: "%s (%s)" % (k or "일반", grade_name(x[4][0] if x[4] else 0)) for k, x in same.items()}
            self.ranks = {name[k]: same[k] for k in sorted(same, key=RANKS.index)}
            self.rank.set(name[mine])
        else:
            self.rank.set("")
        self.rank_box.configure(values=list(self.ranks))
        self._rank_info()

    def _picked_items(self):
        """목록에서 고른 아이템들 (Ctrl·Shift로 여러 줄)"""
        rows = self.rows.get(str(self.itree), {})
        return [rows[i] for i in self.itree.selection() if i in rows]

    def _rank_info(self):
        v = self._picked_items()
        if len(v) > 1:
            self.rank_info.configure(text="%d가지 선택: %s%s" % (len(v), ", ".join(r[1] for r in v[:4]), " 외 %d가지" % (len(v) - 4) if len(v) > 4 else ""))
            return
        r = self.ranks.get(self.rank.get())
        self.rank_info.configure(text=" · ".join(x for x in (r[1], self._realm(r), self._effect(r)) if x) if r else "목록에서 아이템을 고르세요. Ctrl이나 Shift를 누른 채 누르면 여러 개를 고릅니다.")

    def _add_item(self):
        v, to = self._picked_items(), self.to
        if len(v) > 1:
            n = self._int(self.count.get(), "개수", 1, 999999)
            if n and (len(v) <= 30 or messagebox.askyesno("아이템 추가", "고른 아이템 %d가지를 %d개씩 모두 추가할까요?" % (len(v), n), parent=self.root)):
                self.st.set("count", n)
                self.worker.do(lambda: self.worker.eng.add_items([(r[0], n) for r in v], *to[:1] * bool(to[0])), lambda _: self.say(self._who(to) + "아이템 %d가지를 %d개씩 추가했습니다." % (len(v), n)))
            return
        s = self._selected(self.itree)
        s = s and self.ranks.get(self.rank.get(), s)
        n = s and self._int(self.count.get(), "개수", 1, 999999)
        if n:
            self.st.set("count", n)
            self.worker.do(lambda: self.worker.eng.add_item(s[0], n, *to[:1] * bool(to[0])), lambda r: self.say(self._who(to) + "%s %d개를 추가했습니다." % (s[1], n)))

    def _set_breaks(self):
        """경지 표에 붙어 온 돌파 재료를 경지마다 하나로 묶는다 (초기·중기·후기).
        인도·지도·천도처럼 갈래가 있는 돌파는 갈래마다 한 세트이고, 갈래가 없는 중기·후기 재료는 모든 갈래에 들어간다"""
        item, realms = {r[0]: r for r in self.items}, {}
        for r in sorted((r for r in self.data.get("grade", []) if len(r[4]) > 3 and r[4][3]), key=lambda r: (r[4][:2], r[0])):
            v = [(item[i], n) for i, n in r[4][3] if i in item]
            if v:
                realms.setdefault(r[4][0], {}).setdefault(r[4][1], []).append((clean(r[4][2]), r[1], r[2], v))
        rows = []      # (이름, 갈래의 재료, [(시기, 재료)])
        for phases in realms.values():
            forks = [k for k, x in phases.items() if len(x) > 1]
            top = forks[0] if forks else min(phases)
            for i, (n, realm, _, v) in enumerate(phases[top]):
                parts = [(x[min(i, len(x) - 1)] if k == top else x[0])[2:] for k, x in sorted(phases.items())]
                rows.append((n if n and forks else realm, v, parts))
        names = [n for n, _, _ in rows]
        self.breaks, self.break_parts = {}, {}
        for n, v, parts in rows:
            if names.count(n) > 1:      # 게임이 같은 이름으로 부르는 돌파(오도)는 돌파 재료로 구분한다
                k = item_group(v[0][0]), v[0][0][4][2]
                same = sum(1 for x, _ in v if (item_group(x), x[4][2]) == k)
                n = "%s (%s%s)" % (n, v[0][0][1], " 등 %d개" % same if same > 1 else "")
            sums = {}      # 여러 시기에 같은 재료가 들어가면 개수를 더한다
            for _, x in parts:
                for r, c in x:
                    sums[r[0]] = (r, sums.get(r[0], (r, 0))[1] + c)
            self.breaks[n], self.break_parts[n] = list(sums.values()), parts
        self.break_box.configure(values=list(self.breaks))
        old = self.brk.get()
        if old not in self.breaks and self.breaks:      # 이전 버전이 저장한 '금단 중기'는 같은 경지의 세트로
            self.brk.set(next((n for n in self.breaks if old and old.split()[0] in n), next(iter(self.breaks))))
        elif not self.breaks:
            self.brk.set("")
        self._break_info()

    def _break_info(self):
        self.break_info.configure(text="\n".join("%s: %s" % (t, ", ".join(r[1] + (" %d개" % n if n > 1 else "") for r, n in v))
                                                 for t, v in self.break_parts.get(self.brk.get(), [])))

    def _add_break(self):
        k, to = self.brk.get(), self.to
        v = self.breaks.get(k)
        if not v:
            self.say("세이브를 불러오면 돌파 재료 세트를 고를 수 있습니다.")
            return
        self.worker.do(lambda: self.worker.eng.add_items([(r[0], n) for r, n in v], *to[:1] * bool(to[0])), lambda _: self.say(self._who(to) + "%s 돌파 재료 %d가지를 추가했습니다." % (k, len(v))))

    # ---------------- 돌파 옵션
    def _tab_growth(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="돌파 옵션")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="고치는 사람").pack(side="left")
        b = ttk.Label(bar, textvariable=self.to_text, style="Head.TLabel")
        b.pack(side="left", padx=(8, 16))
        Tip(self, b, "인물 탭에서 고른 인물의 것을 고칩니다. 다른 사람의 것을 고치려면 인물 탭에서 그 인물을 고르세요.")
        ttk.Button(bar, text="바꾼 값 적용", style="Go.TButton", command=self._growth_apply).pack(side="left")
        ttk.Button(bar, text="다시 불러오기", command=self._growth_load).pack(side="left", padx=8)
        ttk.Label(bar, text="돌파로 이미 얻은 것만 고칠 수 있습니다.", style="Sub.TLabel").pack(side="left", padx=4)
        self.grow_box = self._scroll(p)
        pw, panes = self._split(self.grow_box, "growth", first=.5, low=340)
        pw.pack(fill="both", expand=True)
        self.grow_cols = [ttk.Frame(x) for x in panes]
        for c, f in enumerate(self.grow_cols):
            f.pack(fill="x", anchor="n", padx=(10 if c else 0, 8))

        def tall(e=None):      # 나누는 칸은 내용이 줄어도 스스로 낮아지지 않는다
            pw.configure(height=max(f.winfo_reqheight() if f.winfo_manager() else 1 for f in self.grow_cols))
        for f in self.grow_cols:
            for ev in ("<Configure>", "<Map>", "<Unmap>"):
                f.bind(ev, tall)
        self.grow_frames, self.grow, self.grow_old, self.grow_uid, self.grow_info = {}, {}, {}, None, {}
        self._growth_clear("세이브를 불러오면 여기에 나옵니다.")

    # ---------------- 육성: 자질을 올리는 아이템과 돌파 재료를 구할 수 있는 곳
    def _tab_guide(self):
        p = ttk.Frame(self.nb, padding=12)
        self.nb.add(p, text="육성")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 8))
        ttk.Label(bar, text="육성하는 사람").pack(side="left")
        b = ttk.Label(bar, textvariable=self.to_text, style="Head.TLabel")
        b.pack(side="left", padx=(8, 6))
        Tip(self, b, "인물 탭에서 고른 인물의 자질, 경지, 가방을 봅니다. 순간이동은 언제나 주인공이 합니다.")
        self.guide_realm = ttk.Label(bar, style="Sub.TLabel")
        self.guide_realm.pack(side="left", padx=(0, 16))
        ttk.Label(bar, text="목표 돌파").pack(side="left")
        self.guide_goal, self.guide_goals = tk.StringVar(value=GOAL_NEXT), {}
        self.guide_box = self._combo(bar, self.guide_goal, [GOAL_NEXT], 30, self._guide_pick)
        ttk.Button(bar, text="새로고침", command=self._guide_load).pack(side="left", padx=4)
        self.guide_watch = tk.BooleanVar(value=bool(self.st.d["guide_watch"]))
        b = ttk.Checkbutton(bar, text="달이 바뀌면 알림", variable=self.guide_watch, command=lambda: self.st.set("guide_watch", self.guide_watch.get()))
        b.pack(side="left", padx=8)
        Tip(self, b, "달이 바뀔 때, 목표 돌파에 부족한 재료의 대요수가 새로 나타나거나 파는 곳이 새로 생기면 게임 화면과 화면 오른쪽 아래에 알려 줍니다. 다른 탭을 보고 있어도 알려 줍니다.")
        pw, (left, right) = self._split(p, "guide", first=.45, low=340)
        pw.pack(fill="both", expand=True)
        left, right = [ttk.Frame(x) for x in (left, right)]
        left.pack(fill="both", expand=True, padx=(0, 6))
        right.pack(fill="both", expand=True, padx=(10, 0))
        top = ttk.Label(left, text="자질을 누르면 지금 쓸 수 있는 아이템만 나옵니다. 흐린 자질은 지금 쓸 것이 없습니다.", style="Sub.TLabel", justify="left")
        top.pack(fill="x")
        self.guide_hint = top
        top.bind("<Configure>", lambda e: top.configure(wraplength=max(e.width - 4, 200)))
        self.guide_fresh = ttk.Label(left, justify="left")      # 달이 바뀌어 새로 구할 수 있게 된 것
        self.guide_fresh.bind("<Configure>", lambda e: self.guide_fresh.configure(wraplength=max(e.width - 4, 200)))
        self.guide_attrs, names = {}, dict(ATTRS)
        for title, keys in GUIDE_ATTRS:
            ttk.Label(left, text=title, style="Head.TLabel").pack(anchor="w", pady=(4, 2))
            f = Flow(left)
            f.pack(fill="x")
            for k in keys:
                w = tk.Label(f, text=names[k], bg=self.col["card"], fg=self.col["fg"], font=(FONT, 11), padx=8, pady=3, cursor="hand2")
                w.bind("<Button-1>", lambda e, k=k: self._guide_attr(k))
                f.add(w)
                self.guide_attrs[k] = w
        ttk.Label(left, text="만들기", style="Head.TLabel").pack(anchor="w", pady=(4, 2))
        f, self.guide_makes = Flow(left), {}
        f.pack(fill="x")
        for k, n, tip in (("@shape", "법보", "법보의 재료를 구할 곳과 만드는 곳, 만드는 방법을 보여 줍니다."), ("@pill", "단약", "지금 경지에 쓸 수 있는 단약의 단방·단로·약재를 구할 곳과 만드는 방법을 보여 줍니다.")):
            w = tk.Label(f, text=n, bg=self.col["card"], fg=self.col["fg"], font=(FONT, 11), padx=8, pady=3, cursor="hand2")
            w.bind("<Button-1>", lambda e, k=k: self._guide_attr(k))
            Tip(self, w, tip)
            f.add(w)
            self.guide_makes[k] = w
        head = ttk.Frame(left)
        head.pack(fill="x", pady=(10, 2))
        self.guide_title = ttk.Label(head, text="돌파 재료", style="Head.TLabel")
        self.guide_title.pack(side="left")
        self.guide_back = ttk.Button(head, text="돌파 재료 보기", style="Small.TButton", command=lambda: self._guide_attr(None))
        self.guide_all = ttk.Button(head, text="장보기 동선", style="Small.TButton", command=self._guide_tour)
        Tip(self, self.guide_all, "부족한 재료를 모두 모으려면 어디를 어떤 순서로 들르면 되는지 오른쪽에 보여 줍니다. 한곳에서 여러 가지를 구할 수 있으면 묶습니다.")
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=(0, 6))
        self.gq, self.gtree = self._table(left, bar, None, self._fill_guide, (("재료", 130), ("필요", 150), ("보유", 40)), "guide")
        self.gtree.bind("<<TreeviewSelect>>", lambda e: self._guide_show())
        RowTip(self, self.gtree, lambda r: self._about(self._told(r[0]), more=self._terms(r[0])))
        self.guide_name = ttk.Label(right, text="구할 수 있는 곳", style="Head.TLabel")
        self.guide_name.pack(anchor="w")
        self.guide_note = ttk.Label(right, style="Sub.TLabel", justify="left")
        self.guide_note.pack(fill="x", pady=(2, 6))
        self.guide_note.bind("<Configure>", lambda e: self.guide_note.configure(wraplength=max(e.width - 4, 200)))
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(0, 6))
        self.sq, self.stree = self._table(right, bar, None, self._fill_spots, (("장소", 100), ("할 일", 150), ("지역", 60), ("좌표", 60), ("거리", 40)), "spots")
        ttk.Button(bar, text="순간이동", style="Go.TButton", command=self._guide_go).pack(side="left")
        b = ttk.Button(bar, text="다음 장소", command=self._guide_next)
        b.pack(side="left", padx=8)
        Tip(self, b, "장보기 동선에서 다음에 들를 곳으로 순간이동합니다. 필요한 것을 구한 뒤 다시 누르면 구한 재료를 빼고 그다음 곳으로 갑니다.")
        self.stree.bind("<Double-1>", lambda e: self._guide_go())
        self.world, self.guide_attr, self.guide_item, self.guide_job, self.guide_why = None, None, None, 0, ""
        self.guide_route, self.guide_been, self.month_world = False, set(), None      # 동선을 보고 있는지, 동선에서 이미 들른 일들, 지난달의 지도

    def _guide_clear(self):
        """세이브에서 나가면 비운다"""
        self.world, self.guide_item, self.month_world = None, None, None
        self.guide_been.clear()
        self._show_fresh([])
        self.guide_realm.configure(text="")
        self._fill_guide()
        self._guide_show()

    def _guide_seen(self):
        """탭이 보일 때마다 다시 읽는다. 가게 재고와 대요수의 위치는 달마다 바뀐다"""
        if hasattr(self, "world") and self.data and self.nb.tab("current", "text") == "육성":
            self._guide_load()

    def _guide_load(self):
        uid, e = self.to[0], self.worker.eng
        self.guide_job += 1
        job = self.guide_job

        def done(w):
            if job != self.guide_job or uid != self.to[0]:
                return
            self._guide_put(w)
        self.worker.do(lambda: e.guide_world(uid), done)

    def _guide_put(self, w):
        """새로 읽은 지도로 화면을 고친다"""
        self.world = w
        self.guide_realm.configure(text=w["realm"])
        names = dict(ATTRS)
        for k, x in self.guide_attrs.items():
            x.configure(text="%s %s" % (names[k], w["attrs"].get(k, "")))
            x.master.after_idle(x.master.lay)
        self._set_goals()
        self._fill_guide()

    def _goals_of(self, w):
        """고를 수 있는 돌파: 지금 경지보다 뒤의 것. 같은 이름(오도)은 첫 재료로 구분한다"""
        needs = [x for x in getattr(self.worker.eng, "guide", {}).get("needs", []) if x[0] > tuple(w["at"])]
        same, out = [x[1] for x in needs], {}
        for x in needs:
            n = x[1]
            if same.count(n) > 1:
                k, fam = x[2][0]
                n = "%s (%s%s)" % (n, self._guide_item_name(fam[0]), " 등 %d개" % k if k > 1 else "")
            out[n] = x
        return out

    def _goal_in(self, goals):
        return goals.get(self.st.d["guide_goal"]) or next(iter(goals.values()), None)

    def _guide_needs(self, w):
        """목표 돌파에 아직 없는 재료: [(더 구할 가짓수, [(이름, 등급별 아이템 ID)])]"""
        out, goal = [], self._goal_in(self._goals_of(w))
        for n, fams in goal[2] if goal else ():
            lack = [ids for ids in fams if sum(w["bag"].get(i, 0) for i in ids) < BREAK_COUNT.get(ids[0], 1)]
            left = n - (len(fams) - len(lack))
            lack = [(self._guide_item_name(ids), ids) for ids in lack if ids[0] in self.item_by]
            if left > 0 and lack:
                out.append((left, lack))
        return out

    def _guide_tour(self):
        self.guide_route = True
        self.gtree.selection_set(())
        self._guide_show()

    def _guide_next(self):
        """동선의 다음 곳으로. 그사이 구한 것이 빠지도록 지도와 가방을 다시 읽는다"""
        uid, e = self.to[0], self.worker.eng

        def done(w):
            if uid != self.to[0]:
                return
            self.guide_attr, self.guide_route = None, True
            self._guide_put(w)
            r = next((r for r in self.spots if r[7] == "go"), None)
            if r:
                self._guide_go(r)
            elif self.guide_been:
                self.guide_been.clear()
                self.say("지금 갈 수 있는 곳을 모두 들렀습니다. 다시 누르면 아직 없는 재료를 처음부터 돕니다.")
                self._guide_show()
            else:
                self.say("목표 돌파의 재료가 모두 준비됐습니다." if not self._guide_needs(w) else "부족한 재료를 지금 구할 수 있는 곳이 없습니다. 달이 바뀐 뒤 다시 확인해 주세요.")
        self.worker.do(lambda: e.guide_world(uid), done)

    def _month_seen(self, first):
        """달이 바뀌면 지도를 다시 읽어 화면을 고치고, 새로 구할 수 있게 된 재료를 알린다. first: 세이브를 불러온 뒤 처음이라 견줄 지난달이 없음"""
        if not first:
            self.guide_been.clear()
            self._show_fresh([])
        watch, uid, e = self.guide_watch.get(), self.to[0], self.worker.eng
        if not watch:
            self.month_world = None
            if not first:
                self._guide_seen()
            return

        def read():
            try:
                return e.guide_world(uid)
            except TrainerError:      # 고른 NPC가 사라졌거나 화면을 옮기는 중
                return None

        def done(w):
            old, self.month_world = self.month_world, w or self.month_world
            if not w or not self.data:
                return
            if uid == self.to[0] and self.world and self.nb.tab("current", "text") == "육성":
                self._guide_put(w)
            if old and not first:
                self._tell_news(guide_news(self._guide_needs(w), e.guide, old, w))
        self.worker.do(read, done)

    def _tell_news(self, news):
        if not news:
            return
        area, e, at = self.worker.eng.guide["area"], self.worker.eng, {}
        for n, r in news:      # 한곳에서 여러 가지를 구하면 한 줄로
            at.setdefault(r, []).append(n)
        news = [(", ".join(n), r) for r, n in at.items()]
        text = ["%s: %s, %s (%s %d, %d)" % (n, r[0], r[1], area.get(r[2], ""), r[3], r[4]) for n, r in news]
        self._show_fresh(text)
        more = ["외 %d가지" % (len(text) - 4)] if len(text) > 4 else []
        Toast(self, "새로 구할 수 있는 돌파 재료", "\n".join(text[:4] + more), self._open_guide)
        self.say("새로 구할 수 있는 돌파 재료: " + ", ".join(n for n, _ in news))

        def tip():
            try:
                for n, r in news[:3]:
                    e.tip("%s: %s (%s %d, %d)" % (n, r[0], area.get(r[2], ""), r[3], r[4]))
            except TrainerError as x:      # 트레이너 쪽 알림은 이미 떴다
                self.diary.error("게임 화면 알림 실패", x)
        self.worker.do(tip)

    def _show_fresh(self, text):
        self.guide_fresh.configure(text="이번 달 새로 구할 수 있는 것\n" + "\n".join("· " + x for x in text[:6]) if text else "", foreground=self.col["on"])
        if text:
            self.guide_fresh.pack(fill="x", pady=(4, 0), after=self.guide_hint)
        else:
            self.guide_fresh.pack_forget()

    def _open_guide(self):
        self.root.deiconify()
        self.root.lift()
        self.nb.select(next(i for i in self.nb.tabs() if self.nb.tab(i, "text") == "육성"))

    def _set_goals(self):
        self.guide_goals = self._goals_of(self.world)
        self.guide_box.configure(values=[GOAL_NEXT] + list(self.guide_goals))
        old = self.st.d["guide_goal"]
        self.guide_goal.set(old if old in self.guide_goals else GOAL_NEXT)

    def _guide_pick(self):
        self.st.set("guide_goal", self.guide_goal.get())
        self.guide_attr = None
        self.guide_been.clear()
        self._fill_guide()

    def _guide_attr(self, k):
        """k: 고른 자질. None이면 돌파 재료로 돌아간다"""
        self.guide_attr, self.guide_route = k, False
        self._fill_guide()

    def _guide_ups(self, k):
        """자질 k를 올리는 아이템: (지금 쓸 수 있는 [(행, 오르는 수치)], 경지가 모자라 못 쓰는 [행])"""
        if getattr(self, "guide_up_of", None) is not self.items:      # 모든 아이템을 훑으므로 목록이 바뀔 때만
            self.guide_up_of, self.guide_up, names = self.items, {}, dict(ATTRS)
            for (_, keys), more in zip(GUIDE_ATTRS, ("모든 공법(?: 자질)?", "모든 영근(?: 자질)?", "모든 기예(?: 자질)?")):
                for a in keys:
                    self.guide_up[a] = re.compile(r"(?:^|, )(?:%s(?: 자질)?|%s) \+(\d+)" % (re.escape(names[a]), more)), []
            for r in self.items:
                s = self._effect(r) or ""
                for up, out in self.guide_up.values() if "+" in s else ():
                    g = up.search(s)
                    if g:
                        out.append((r, int(g[1])))
        ok, late, g = [], [], getattr(self.worker.eng, "guide", {})
        for r, n in self.guide_up[k][1] if self.world and g else ():
            why = guide_block(r[0], g, self.world, r[4][3] if len(r[4]) > 3 else 0, self.vars["pill"].get())
            if why == "grade":
                late.append(r)
            elif not why:
                ok.append((r, n))
        return ok, late

    def _guide_made(self, kind):
        """만들 수 있는 것의 줄. 지금 경지에 맞는 것, 재료가 모인 것부터"""
        g, w, rows = getattr(self.worker.eng, "guide", {}), self.world, []
        at = w["at"][0] if w else 0
        realm = lambda r: r[4][3] if len(r[4]) > 3 else 0
        word = lambda n: self.grade_names.get(n, "%d단계" % n) if n else "경지 무관"
        if kind == "@shape":
            for i in g.get("craft", {}) if w else ():
                r = self.item_by.get(i)
                if r:
                    ready = craft_ready(i, g, w)
                    rows.append(((realm(r) > at, -realm(r) if realm(r) <= at else realm(r), not ready), (r, word(realm(r)) + (", 재료 준비됨" if ready else ""), w["bag"].get(i, 0), [i])))
        else:
            made = {}
            for i, rid in g.get("recipe", {}).items() if w else ():
                r = self.item_by.get(i)
                if r and rid in g.get("brew", {}) and not guide_block(i, g, w, realm(r), self.vars["pill"].get()):
                    made.setdefault(rid, []).append(r)
            for rid, rs in made.items():
                rs.sort(key=lambda r: -r[4][0])
                ready = all(w["bag"].get(h, 0) >= n for h, n in g["brew"][rid][1])
                lv = max(g["use"].get(rs[0][0], ("", 0, 0))[2], realm(rs[0]))
                rows.append(((not ready, -lv, rs[0][0]), (rs[0], word(lv) + (", 약재 준비됨" if ready else ""), sum(w["bag"].get(r[0], 0) for r in rs), [r[0] for r in rs])))
        return [r for _, r in sorted(rows, key=lambda x: x[0])]

    def _guide_item_name(self, ids):
        r = self.item_by.get(ids[0])
        return re.sub(r"^\d품 ", "", r[1]) if r and len(ids) > 1 else r[1] if r else "?"

    def _fill_guide(self):
        """왼쪽 목록. 줄: (아이템 행, 필요 글, 보유 수, 등급별 아이템 ID)"""
        if not hasattr(self, "guide_goals"):
            return
        c, rows, w = self.col, [], self.world
        for k, x in self.guide_attrs.items():
            x.configure(bg=c["sel"] if k == self.guide_attr else c["card"], fg="#ffffff" if k == self.guide_attr else c["fg"] if w and self._guide_ups(k)[0] else c["sub"])
        for k, x in self.guide_makes.items():
            x.configure(bg=c["sel"] if k == self.guide_attr else c["card"], fg="#ffffff" if k == self.guide_attr else c["fg"] if w else c["sub"])
        self.guide_back.pack_forget()
        self.guide_all.pack_forget()
        if not self.guide_attr:
            self.guide_all.pack(side="left", padx=8)
        if self.guide_attr in self.guide_makes:
            self.guide_title.configure(text="만들 수 있는 법보" if self.guide_attr == "@shape" else "지금 경지에 쓸 수 있는 단약")
            self.guide_back.pack(side="left", padx=8)
            rows = self._guide_made(self.guide_attr)
            self.guide_why = "만들 수 있는 것이 없습니다."
        elif self.guide_attr:
            name = dict(ATTRS)[self.guide_attr]
            now, g = w["attrs"].get(self.guide_attr, 0) if w else 0, getattr(self.worker.eng, "guide", {})
            self.guide_title.configure(text="%s %s: 지금 쓸 수 있는 아이템" % (name, now))
            self.guide_back.pack(side="left", padx=8)
            ok, late = self._guide_ups(self.guide_attr)
            # 가진 것, 지금 구할 수 있는 것, 많이 올려 주는 것 순서
            for r, n in sorted(ok, key=lambda x: (not w["bag"].get(x[0][0]), not guide_ready(guide_spots(x[0][0], g, w)), -x[1])):
                cap = g.get("use", {}).get(r[0], ("", 0))
                rows.append((r, "+%d%s" % (n, " (%d 미만일 때)" % cap[1] if cap[0] else ""), w["bag"].get(r[0], 0), [r[0]]))
            low = min((g["use"].get(r[0], ("", 0, r[4][3]))[2] for r in late), default=0)
            self.guide_why = "지금 %s %s에 쓸 수 있는 아이템이 없습니다." % (name, now) + (
                " %s부터 쓸 수 있습니다: %s" % (self.grade_names.get(low, "%d단계" % low), ", ".join(r[1] for r in late if g["use"].get(r[0], ("", 0, r[4][3]))[2] == low)) if late else "")
        else:
            goal = self.guide_goals.get(self.guide_goal.get()) or next(iter(self.guide_goals.values()), None) if w else None
            self.guide_title.configure(text="돌파 재료" + (": " + next(n for n, x in self.guide_goals.items() if x is goal) if goal else ""))
            for n, fams in goal[2] if goal else ():
                got = {ids[0]: sum(w["bag"].get(i, 0) for i in ids) for ids in fams}
                done = {i for i, x in got.items() if x >= BREAK_COUNT.get(i, 1)}
                left = n - len(done)      # 이 묶음에서 더 구해야 하는 가짓수
                for ids in fams:
                    r = self.item_by.get(ids[0])
                    if not r or left <= 0 and ids[0] not in done:      # 이미 채운 묶음의 나머지는 필요 없다
                        continue
                    many = BREAK_COUNT.get(ids[0], 1)
                    text = "준비됨" if ids[0] in done else "%d개" % many if len(fams) == 1 or many > 1 else "%d가지 중 %d가지" % (len(fams) - len(done), left)
                    if len([x for x in ids if x in self.item_by]) > 1 and ids[0] not in done:
                        text += " (등급 무관)"
                    rows.append((r, text, got[ids[0]], ids))
            rows.sort(key=lambda r: r[1] == "준비됨")
            if rows and all(r[1] == "준비됨" for r in rows):
                self.guide_title.configure(text=self.guide_title.cget("text") + " (모두 준비됨)")
        self.gtree.titles[0] = {"@shape": "법보", "@pill": "단약"}.get(self.guide_attr, "아이템" if self.guide_attr else "재료")
        self.gtree.titles[1] = "경지" if self.guide_attr in self.guide_makes else "오르는 수치" if self.guide_attr else "필요"
        old = self.guide_item and self.guide_item[0][0]
        self._fill(self.gtree, rows, self.gq, lambda r: (self._guide_item_name(r[3]), r[1], r[2]), lambda r: "", lambda r: r[0][4][0] if r[0][4] else 0, "0", limit=0)
        keep = self.rows[str(self.gtree)]
        it = next((i for i, r in keep.items() if r[0][0] == old), None) or next(iter(keep), None)
        if self.guide_route:
            self._guide_show()
        elif it:
            self.gtree.selection_set(it)      # 고르면 오른쪽이 따라 바뀐다
        else:
            self.guide_item = None
            self._guide_show()

    def _guide_show(self):
        """오른쪽: 고른 재료를 구할 수 있는 곳"""
        s = self.gtree.selection()
        self.guide_item = self.rows.get(str(self.gtree), {}).get(s[0]) if s else None
        if self.guide_item:      # 재료를 고르면 그 재료만 보여 준다
            self.guide_route = False
        g, r, w, self.spots = getattr(self.worker.eng, "guide", {}), self.guide_item, self.world, []
        if self.guide_route and w and g:
            needs = self._guide_needs(w)
            self.spots, lost = guide_route(needs, g, w, self.guide_been)
            go = [r for r in self.spots if r[7] == "go"]
            self.guide_name.configure(text="장보기 동선" + (": %d곳" % len(go) if go else ""))
            text = "목표 돌파의 재료가 모두 준비됐습니다." if not needs else "가까운 순서입니다. [다음 장소]를 누르면 차례로 순간이동합니다. 필요한 것을 구한 뒤 다시 누르세요." if go else "지금 더 갈 수 있는 곳이 없습니다."
            if lost:
                text += "\n지금 파는 곳이 없는 것: %s. 왼쪽에서 그 재료를 누르면 얻는 방법이 나옵니다." % ", ".join(lost)
            self.guide_note.configure(text=text)
            n = 0
            for i, r in enumerate(self.spots):
                n += r[7] == "go"
                self.spots[i] = ({"go": "%d. " % n, "been": "(다녀옴) ", "later": "(나중에) "}[r[7]] + r[0],) + r[1:]
            return self._fill_spots()
        if not r or not w or not g:
            self.guide_name.configure(text="구할 수 있는 곳")
            self.guide_note.configure(text=(self.guide_why if self.guide_attr else "") if w else "세이브를 불러오면 여기에 나옵니다.")
            return self._fill_spots()
        seen = set()
        for i in r[3]:      # 등급이 달라도 같은 재료라 한꺼번에 보여 준다
            for x in guide_spots(i, g, w):
                if x not in seen:
                    seen.add(x)
                    self.spots.append(x)
        text = guide_text(r[3][0], g)
        text = re.sub(r"\{#(areaName|building1001Name)(\d+)\}", lambda m: g["area" if m[1] == "areaName" else "ground"].get(int(m[2]), "?"), text)
        text = " ".join(re.sub(r"</?[A-Za-z]\w*>", "", re.sub(r"</root\d>", "\n", text)).split("\n")).strip()
        made = craft_text(r[3][0], g, w) or brew_text(r[3][0], g, w)
        text = made or text
        if r[1] == "준비됨":
            text = "이미 가지고 있어 더 구하지 않아도 됩니다." + ("\n" + text if text else "")
        if not self.spots and r[3][0] not in STEPS and r[3][0] not in HINTS:
            text = (text + "\n" if text else "") + ("지금 지도에서는 구할 곳을 찾지 못했습니다. 달이 바뀌거나 그 지역이 열린 뒤에 새로고침해 보세요." if text else "게임에 출처 안내가 없고, 지금 파는 가게도 없습니다.")
        self.guide_name.configure(text="%s %s" % (self._guide_item_name(r[3]), "만드는 방법" if made else "구할 수 있는 곳"))
        self.guide_note.configure(text=text or "지금 재고가 있는 가게입니다.")
        self._fill_spots()

    def _fill_spots(self):
        w, g = self.world, getattr(self.worker.eng, "guide", {})
        me = w["me"] if w else (0, 0)
        self._fill(self.stree, getattr(self, "spots", []), self.sq, lambda r: (r[0], r[1], g["area"].get(r[2], ""), "%d, %d" % r[3:5], max(abs(r[3] - me[0]), abs(r[4] - me[1]))), lambda r: "", limit=0)
        its = self.stree.get_children()
        if its:
            self.stree.selection_set(its[0])

    def _guide_go(self, r=None):
        r, e = r or self._selected(self.stree), self.worker.eng
        if not r:
            return

        def run():
            at = e.event_point(r[5]) if r[5] else r[3:5]      # 대요수는 그사이 움직였을 수 있다
            return tuple(at), tuple(e.teleport_near(*at))

        def done(v):
            want, at = v
            name = re.sub(r"^(\d+\. |\(\S+\) )", "", r[0])      # 동선의 순서 표시를 뺀다
            if len(r) > 6:
                self.guide_been.update(r[6])
            self.say("%s (%d, %d) 위치로 이동했습니다." % ((name,) + at) if want == at else
                     "%s (%d, %d)은 게임이 막아 둔 칸이라 가장 가까운 (%d, %d)로 이동했습니다." % ((name,) + want + at))
            if self.world:
                self.world["me"] = tuple(at)
                self._guide_show()
        self.worker.do(run, done)

    def _growth_clear(self, text):
        """grow: 화면에서 고른 값 {항목: [숫자들]}, grow_old: 게임의 값, grow_uid: 읽은 인물 (None이면 아직 읽지 않음)"""
        if not hasattr(self, "grow_cols"):
            return
        self.grow, self.grow_old, self.grow_uid = {}, {}, None
        for f in self.grow_frames.values():
            f.destroy()
        self.grow_frames = {}
        if text:
            f = self.grow_frames["none"] = ttk.Label(self.grow_cols[0], text=text, style="Sub.TLabel")
            f.pack(anchor="w")

    def _growth_seen(self):
        """이 탭이 보이는데 아직 읽지 않았으면 읽는다. 고르던 값은 지우지 않는다"""
        if hasattr(self, "grow_cols") and self.nb.tab("current", "text") == "돌파 옵션" and self.grow_uid is None and self.data:
            self._growth_load()

    def _growth_load(self, say=""):
        uid, e = self.to[0], self.worker.eng

        def done(g):
            if uid == self.to[0]:
                self._growth_show(uid, g)
                if say:
                    self.say(say)
        self.worker.do(lambda: e.growth(uid), done)

    def _growth_show(self, uid, g):
        self._growth_clear("")
        self.grow_uid, self.grow_info = uid, g
        v = {}
        for k in ("heart", "seed", "field"):
            if g[k]:
                v[k] = list(g[k])
        if g["elder"]:
            i, exp = g["elder"]
            v["elder"] = [i, max((r[4][1] for r in self.data.get("elderlv", []) if r[4][0] == i and r[4][3] <= exp), default=1)]
        if g["wing"]:
            w, eff, pre, ups = g["wing"]
            v["wing"] = [w] + eff + pre + [ups.count(x) for x in pre]
        for n, (sole, types) in enumerate(g["soul"]):
            v["soul", sole] = list(types)
        self.grow, self.grow_old = v, {k: list(x) for k, x in v.items()}
        souls = [k for k in v if type(k) is tuple]
        for col, keys in zip(self.grow_cols, (["heart", "seed", "elder"] + (souls or ["soul"]), ["wing", "field"])):
            for k in keys:
                f = self.grow_frames[k] = ttk.Frame(col)
                f.pack(fill="x", pady=(0, 18))
                self._growth_draw(k)

    def _growth_rows(self, k):
        """항목의 고를 칸들: [(칸 이름, 값의 자리, [(값, 이름, 설명)])]"""
        d, v, tell = self.data, self.grow[k], lambda s: clean(self.worker.eng.values.text(s, self.grow_info.get("grade", 1), 0))
        rows = lambda t: [(r[0], r[1], tell(r[2])) for r in d.get(t, [])]
        types = [(t, n, "") for t, n in ELEMENTS.items()]
        if type(k) is tuple:
            return [(n, i, types) for i, n in enumerate(("주속성", "부속성 1", "부속성 2"))]
        if k == "seed":
            return [("종류", 0, rows("doseed"))]
        if k == "heart":
            by = {r[4][:2]: r[4] for r in d.get("heartfx", [])}
            name = lambda i: self.names[i][1] if i in self.names else ""
            gain = lambda c, n: tell(self.names[by[c, n][2]][2]).replace("\n", ", ") if (c, n) in by and by[c, n][2] in self.names else ""
            kinds = []
            for r in d.get("heart", []):
                top = gain(r[0], 3)      # 도심응결일 때만 나오는 그 종류의 고유 효과
                if top or r[0] == v[0]:      # 효과도 이름도 없는 '미지'는 고르지 않게
                    own = r[4][-1] if r[4] and type(r[4][-1]) is tuple else ()
                    kinds.append((r[0], r[1], "\n".join(["고유 효과(도심응결일 때): " + (top or "없음")] + ["전용 역천개명: %s - %s" % (name(i), tell(self.names[i][2])) for i in own if i in self.names] + [tell(r[2])])))
            # 효과는 쌓인다: 도심응결은 출생·승화의 효과도, 도심쇠락은 동요의 효과도 함께 받는다
            total = lambda n: " / ".join(x for x in (gain(v[0], k) for k in (range(1, n + 1) if n > 0 else range(-1, n - 1, -1))) if x)
            return [("종류", 0, kinds), ("상태", 1, [(n, name(by[c, n][3]) or "%+d단계" % n, total(n)) for c, n in sorted(by, key=lambda x: -x[1]) if c == v[0] and (n > -3 or n == v[1])])]      # -3은 도심소멸
        if k == "elder":
            lv = sorted(r[4] for r in d.get("elderlv", []) if r[4][0] == v[0] and (r[4][2] <= self.grow_info.get("grade", 1) or r[4][1] == v[1]))
            return [("종류", 0, rows("elder")), ("단계", 1, [(x[1], "%d단계" % x[1], "") for x in lv])]
        if k == "field":
            return [(n, i, types) for i, n in enumerate(x + y for x in ("첫째 ", "둘째 ", "셋째 ") for y in ("주속성", "부속성 1", "부속성 2"))]
        _, eff, pre, _ = self.grow_info["wing"]
        ne, np = len(eff), len(pre)
        fix = {}
        for r in d.get("wingfix", []):
            fix.setdefault(r[4][0], []).append((r[0], r[1], tell(r[2])))
        names = [(i, n if n not in (NONAME, "0", "") else t, t if n not in (NONAME, "0", "") else "") for i, n, t in rows("wingeff")]      # 게임이 이름을 붙이지 않은 효과는 설명으로 고른다
        out = [("종류", 0, [x for x in rows("wing") if x[0] == v[0] or np and len(fix.get(x[0], ())) >= np])]
        out += [("효과 %d" % (i + 1), 1 + i, names) for i in range(ne)]
        for i in range(np):
            out.append(("접두 %d" % (i + 1), 1 + ne + i, fix.get(v[0], [])))
            out.append(("강화", 1 + ne + np + i, [(n, "%d번" % n, "") for n in range(3)]))
        return out

    def _growth_draw(self, k):
        f = self.grow_frames[k]
        for x in f.winfo_children():
            x.destroy()
        title = GROWTH["soul" if type(k) is tuple else k]
        ttk.Label(f, text=title, style="Head.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        f.columnconfigure(2, weight=1)
        if k not in self.grow:
            ttk.Label(f, text="가방에 도혼이 없습니다." if k == "soul" else "아직 얻지 않았습니다.", style="Sub.TLabel").grid(row=1, column=0, columnspan=3, sticky="w")
            return
        v = self.grow[k]
        for n, (label, i, ch) in enumerate(self._growth_rows(k), 1):
            if v[i] not in [x[0] for x in ch]:      # 표에 없는 값도 그대로 보여 준다
                ch = [(v[i], "알 수 없음 (%d)" % v[i], "")] + ch
            at = [x[0] for x in ch].index(v[i])
            ttk.Label(f, text=label).grid(row=n, column=0, sticky="ne", padx=(4, 6), pady=4)
            b = ttk.Combobox(f, values=[x[1] for x in ch], state="readonly", width=16)
            b.current(at)
            b.grid(row=n, column=1, sticky="nw", pady=2)
            t = ttk.Label(f, text=ch[at][2], style="Sub.TLabel", justify="left")
            t.grid(row=n, column=2, sticky="new", padx=(8, 4), pady=4)
            t.bind("<Configure>", lambda e, t=t: t.configure(wraplength=max(e.width - 8, 120)))
            b.bind("<<ComboboxSelected>>", lambda e, b=b, i=i, ch=ch: self._growth_pick(k, i, ch[b.current()][0]))
        if k == "field":
            by = {r[4]: r[2] for r in self.data.get("field", [])}
            main = v[0::3]
            text = ["%s %d개: %s" % (ELEMENTS.get(t, "?"), main.count(t), clean(self.worker.eng.values.text(by.get((t, main.count(t)), ""), self.grow_info.get("grade", 1), 0))) for t in dict.fromkeys(main)]
            t = ttk.Label(f, text="주속성 효과\n" + "\n".join(text), style="Sub.TLabel", justify="left")
            t.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(6, 0))
            t.bind("<Configure>", lambda e: t.configure(wraplength=max(e.width - 8, 200)))

    def _growth_pick(self, k, i, x):
        v = self.grow[k]
        old, v[i] = v[i], x
        if k == "wing":
            _, eff, pre, _ = self.grow_info["wing"]
            a, n = 1 + len(eff), len(pre)
            if i == 0 and x != old:      # 접두는 명우마다 다르므로 새 명우의 것으로 채운다
                was = self.grow_old[k]
                new = was[a:a + n] if x == was[0] else [r[0] for r in self.data.get("wingfix", []) if r[4][0] == x][:n]
                v[a:a + n] = new
            elif a <= i < a + n:      # 이미 고른 접두를 고르면 두 자리를 맞바꾼다
                for j in range(a, a + n):
                    if j != i and v[j] == x:
                        v[j] = old
        self.root.after_idle(lambda: k in self.grow_frames and k in self.grow and self._growth_draw(k))

    def _growth_apply(self):
        ch = {k: list(v) for k, v in self.grow.items() if v != self.grow_old.get(k)}
        if self.grow_uid is None or not ch:
            self.say("바뀐 값이 없습니다." if self.grow_uid is not None else "먼저 세이브를 불러와 주세요.")
            return
        uid, to, e, info = self.grow_uid, self.to, self.worker.eng, self.grow_info

        def one(k, v):
            if type(k) is tuple:
                e.set_soul(uid, k[1], v)
            elif k == "wing":
                a, n = 1 + len(info["wing"][1]), len(info["wing"][2])
                pre = v[a:a + n]
                e.set_wing(uid, v[0], v[1:a], pre, [p for p, c in zip(pre, v[a + n:]) for _ in range(c)])
            elif k == "field":
                e.set_field(uid, v)
            else:
                getattr(e, "set_" + k)(uid, *v)

        def run():
            ok, bad = [], []
            for k, v in ch.items():
                name = GROWTH["soul" if type(k) is tuple else k]
                try:
                    one(k, v)
                    ok.append(name)
                except TrainerError as x:
                    bad.append("· %s: %s" % (name, x))
            return ok, bad

        def done(r):
            ok, bad = r
            if uid == self.to[0]:
                self._growth_load("%s%s 옵션을 바꿨습니다." % (self._who(to), ", ".join(dict.fromkeys(ok))) if ok else "")
            if bad:
                messagebox.showwarning("돌파 옵션", "바꾸지 못한 것이 있습니다.\n\n" + "\n".join(bad), parent=self.root)
        self.worker.do(run, done)

    def _tab_changed(self, _):
        self.st.set("tab", self.nb.index("current"))
        if self.nb.tab("current", "text") == "운명":      # 게임에서 새로 얻은 운명도 보이게
            self._load_held()
        if self.nb.tab("current", "text") == "인물" and self.data and self.person is not None:      # 게임이나 다른 탭에서 바뀐 장착·운명
            self._load_profile()
        self._growth_seen()
        self._guide_seen()

    def _held_mark(self, i):
        return "보유 중" if i in self.held else ""

    def _load_held(self):
        """받는 사람이 가진 운명을 다시 읽어 보유 표시를 맞춘다. 고른 줄과 스크롤은 그대로 둔다"""
        to, e = self.to, self.worker.eng

        def read():
            try:
                return set(e.lucks(*to[:1] * bool(to[0])))
            except TrainerError:
                return set()      # 세이브를 불러오기 전이거나 사라진 NPC

        def done(v):
            if to != self.to or v == self.held:
                return
            self.held, t = v, self.ltree
            for it, r in self.rows.get(str(t), {}).items():
                m = self._held_mark(r[0])
                if t.full[it][4] != m:
                    t.full[it][4] = m
                    if it in t.shown:
                        t.shown[it][4] = m
                    t.set(it, "4", m)
        if self.names:
            self.worker.do(read, done)

    def _all_lucks(self):
        self.mine = None
        self._fill_lucks()

    def _my_lucks(self):
        def done(r):
            self.mine, self.held = r, set(r)
            self._fill_lucks()
        to = self.to
        self.worker.do(lambda: self.worker.eng.lucks(*to[:1] * bool(to[0])), done)

    def _luck(self, add):
        v, to = self._picked(self.ltree), self.to
        if not v:
            return
        if not add and not messagebox.askyesno("운명 삭제", "%s%s 운명을 삭제할까요?" % (to[1] + "의 " if to[0] else "", self._names_of(v)), parent=self.root):
            return
        e, gone, skip = self.worker.eng, [], []
        if add:      # 같은 계열을 함께 골랐으면 가장 높은 단계만 넣는다
            top = {}
            for r in v:
                g, n = self.fate_line.get(r[0], (0, 0))
                top[g] = max(top.get(g, n), n)
            skip = [r for r in v if r[0] in self.fate_line and self.fate_line[r[0]][1] < top[self.fate_line[r[0]][0]]]
            v = [r for r in v if r not in skip]

        def run(r):
            if add:
                gone.extend(e.add_luck(r[0], *to[:1] * bool(to[0])) or ())
            else:
                e.del_luck(r[0], *to[:1] * bool(to[0]))

        def done(ok):
            more = " 같은 계열의 하위 단계는 지웠습니다: %s" % ", ".join(self.names[i][1] if i in self.names else str(i) for i in gone) if gone else ""
            more += " 함께 고른 하위 단계는 넣지 않았습니다: %s" % self._names_of(skip) if skip else ""
            self.say("%s%s 운명을 %s했습니다.%s" % (self._who(to) if add else to[1] + "의 " if to[0] else "", self._names_of(ok), "추가" if add else "삭제", more))
            self._held_changed()
        self._many("운명 추가" if add else "운명 삭제", v, run, done)

    def _swap_fate(self):
        if self.to[0]:
            self.say("역천개명 교체는 주인공만 할 수 있습니다. 인물 탭에서 주인공을 골라 주세요.")
            return
        if len(self.ltree.selection()) > 1:
            self.say("교체할 역천개명은 하나만 골라 주세요.")
            return
        new = self._selected(self.ltree)
        if not new:
            return
        if new[0] not in self.fate_ids:
            self.say("역천개명이 아닙니다. 구분을 역천개명으로 바꾼 뒤 골라 주세요.")
            return

        def pick(cur):
            if not cur:
                messagebox.showinfo("역천개명 교체", "보유한 역천개명이 없습니다.", parent=self.root)
                return
            w = tk.Toplevel(self.root, bg=self.col["bg"])
            w.title("역천개명 교체")
            w.transient(self.root)
            f = ttk.Frame(w, padding=16)
            f.pack()
            ttk.Label(f, text="새 역천개명: %s\n보유한 것 중 무엇과 바꿀까요?" % new[1]).pack(anchor="w", pady=(0, 8))
            for g, lid, _ in cur:
                old = self.names.get(lid, (lid, str(lid)))[1]

                def go(g=g, old=old):
                    w.destroy()
                    self.worker.do(lambda: self.worker.eng.swap_fate(g, new[0]),
                                   lambda r: (self.say("역천개명을 바꿨습니다: %s → %s" % (old, new[1])), self._held_changed()))
                ttk.Button(f, text="%s · %s" % (self.grade_names.get(g, "%d단계" % g), old), command=go).pack(fill="x", pady=2)
            ttk.Button(f, text="취소", command=w.destroy).pack(pady=(10, 0))
            w.grab_set()
        self.worker.do(self.worker.eng.fates, pick)

    def _add_martial(self):
        v, to, e, learn = self._picked(self.mtree), self.to, self.worker.eng, self.learn.get()
        pick = next((g for g, n in self.grade_names.items() if n == self.grade.get()), None)
        q = int(self.quality.get()[0])

        used, off = {}, []

        def add(r):
            lo, hi = r[4][1:3]
            g = min(max(pick or (e.person_grade(to[0]) if to[0] else e.player_grade()), lo), hi if hi > 0 else 99)      # 해당 무예가 존재하는 경지로 맞춤
            why = e.add_martial(r[6], r[0], g, q, *(to[0], learn) if to[0] else ())
            used[r[0]] = g
            if why:
                off.append("%s(%s)" % (r[1], why))

        def done(ok):
            g = {used[r[0]] for r in ok}
            self.say("%s%s 비급(%s품질 %d)을 %s했습니다." % (self._who(to), self._names_of(ok), "%s, " % self.grade_names.get(*g, *g) if len(g) == 1 else "", q,
                                                    "배우게" if to[0] and learn else "추가") + (" 장착하지 못한 것: " + ", ".join(off[:4]) + (" 외 %d개" % (len(off) - 4) if len(off) > 4 else "") if off else ""))
        self._many("비급 추가", v, add, done)

    def _selected_npc(self):
        """월드에 있는 NPC만 돌려준다 (대화·이벤트 NPC는 월드에 없어 값을 바꿀 수 없음)"""
        if self.npc_view.get() != NPC_VIEWS[0]:
            self.say("대화·이벤트 NPC는 보기만 할 수 있습니다. '%s' 목록에서 골라 주세요." % NPC_VIEWS[0])
            return None
        return self._selected(self.ntree)

    def _load_npcs(self):
        def done(r):
            self.people, self.npcs = r, r[1:]
            self._fill_npcs()
            self._fill_people()
            if self.person is None or not any(x[0] == self.person for x in r):
                self._show_person("")
                self._mark_person()
            else:
                self._person_head()
                if not self._changed_attrs():      # 고치던 값이 있으면 그대로 둔다
                    self._load_attrs()
                self._load_profile()
            self.say("NPC %d명을 읽었습니다." % len(self.npcs))
        self.worker.do(self.worker.eng.people, done)

    def _set_intim(self):
        r = self._selected_npc()
        n = self._int(self.intim.get(), "친밀도", -1000, 1000) if r else None
        if n is not None:
            def done(_):
                self.say("%s의 친밀도를 바꿨습니다. (%d)" % (r[1], n))
                self._load_npcs()
            self.worker.do(lambda: self.worker.eng.set_intim(r[0], n), done)

    def _set_relation(self):
        r = self._selected_npc()
        k = self.rel.get()
        if r and messagebox.askyesno("관계 맺기", "%s 님과 '%s' 관계를 맺을까요?" % (r[1], k), parent=self.root):
            self.worker.do(lambda: self.worker.eng.set_relation(r[0], RELATIONS[k]), lambda _: (self._load_npcs(), self.say("%s: %s 관계를 맺었습니다." % (r[1], k))))

    def _go(self, get, name):
        def run():
            x, y = get()
            self.worker.eng.teleport(x, y)
            return x, y
        self.worker.do(run, lambda p: self.say("%s(%d, %d) 위치로 이동했습니다." % ((name,) + p)))

    def _goto_npc(self):
        r = self._selected_npc()
        if r:
            self._go(lambda: self.worker.eng.npc_point(r[0]), r[1] + " ")

    def _goto_place(self):
        r = self._selected(self.ptree)
        if r:
            self._go(lambda: r[2:4], r[0] + " ")

    def _goto_xy(self):
        x = self._int(self.px.get(), "X 좌표", 0, 5000)
        y = self._int(self.py.get(), "Y 좌표", 0, 5000) if x is not None else None
        if y is not None:
            self._go(lambda: (x, y), "")

    def _my_pos(self):
        self.worker.do(self.worker.eng.position, lambda p: (self.px.set(str(p[0])), self.py.set(str(p[1]))))

    def _load_places(self):
        def done(r):
            self.places = r
            self._fill_places()
            self.say("마을·종문 %d곳을 읽었습니다." % len(r))
        self.worker.do(self.worker.eng.places, done)

    def _load_school(self):
        def done(d):
            self.sch_old = d
            for k, v in d.items():
                self.sch[k].set(str(v))
            self.say("종문 자원을 읽었습니다.")
        self.worker.do(self.worker.eng.school, done)

    def _apply_school(self):
        if not self.sch_old:
            self.say("먼저 '읽기'를 눌러 주세요.")
            return
        ch = {}
        for k, n in SCHOOL:
            if self.sch[k].get().strip() != str(self.sch_old.get(k)):
                ch[k] = self._int(self.sch[k].get(), n, 0, 2000000000)
                if ch[k] is None:
                    return
        if ch:
            self.worker.do(lambda: self.worker.eng.set_school(ch), lambda r: self._load_school())

    def _add_extra(self):
        v = self._picked(self.etree)
        e, t = self.worker.eng, EXTRA[self.extra.get()]
        fn = {"potmon": e.add_potmon, "godeye": e.add_god_eye, "sprite": e.add_sprite}[t]
        self._many(self.extra.get() + " 추가", v, lambda r: fn(r[0]), lambda ok: self.say("%s 추가를 요청했습니다. 게임에서 확인해 주세요." % self._names_of(ok)))

    def _fill_looks(self):
        self._fill(self.ktree, self.looks.d, self.kq, lambda r: (r["name"], SEX[r["sex"]], r.get("saved", ""), ", ".join(
            "%s %s" % (n, "/".join(str(r["no"].get(k) or "없음") for k in ks)) for n, ks in LOOK_SHOW)), lambda r: "")

    def _looks_changed(self, msg):
        self.say(msg if self.looks.save() else "외형 프리셋을 파일에 저장하지 못했습니다. 폴더 쓰기 권한을 확인해 주세요.")
        self._fill_looks()

    def _save_look(self):
        def done(d):
            name = self.look_name.get().strip()[:40]
            if not name:                      # 이름을 비우면 자동으로 붙인다
                n = 1
                while self.looks.find("프리셋 %d" % n):
                    n += 1
                name = "프리셋 %d" % n
            d.update(name=name, saved=time.strftime("%Y-%m-%d %H:%M"))
            old = self.looks.find(name)
            if old:
                if not messagebox.askyesno("외형 저장", "'%s' 프리셋이 이미 있습니다. 현재 외형으로 덮어쓸까요?" % name, parent=self.root):
                    return
                old.update(d)
            else:
                self.looks.d.append(d)
            self.look_name.set("")
            self._looks_changed("'%s' 외형을 저장했습니다." % name)
        self.worker.do(self.worker.eng.read_look, done)

    def _load_look(self):
        r = self._selected(self.ktree)
        if r:
            self.worker.do(lambda: self.worker.eng.apply_look(r), lambda lost: self.say(
                "'%s' 외형을 불러왔습니다.%s" % (r["name"], " 지금 게임에 없는 부위는 그대로 두었습니다: " + ", ".join(lost) if lost else "")))

    def _rename_look(self):
        r = self._selected(self.ktree)
        name = self.look_name.get().strip()[:40]
        if not r:
            return
        if not name:
            self.say("이름 칸에 새 이름을 적은 뒤 다시 눌러 주세요.")
        elif self.looks.find(name):
            self.say("'%s' 프리셋이 이미 있습니다. 다른 이름을 적어 주세요." % name)
        else:
            old, r["name"] = r["name"], name
            self.look_name.set("")
            self._looks_changed("프리셋 이름을 바꿨습니다: %s → %s" % (old, name))

    def _del_look(self):
        r = self._selected(self.ktree)
        if r and messagebox.askyesno("프리셋 삭제", "'%s' 프리셋을 삭제할까요? 되돌릴 수 없습니다." % r["name"], parent=self.root):
            self.looks.d.remove(r)
            self._looks_changed("'%s' 프리셋을 삭제했습니다." % r["name"])

    def _set_names(self, v):
        self.data, self.grade_names, self.mods = v
        self.added = {}      # 모드가 월드에 추가한 NPC: 이름 -> [(성별, 모드)]
        for r in self.data.get("addnpc", []):
            if r[1] != NONAME and r[2]:      # 성이나 이름이 비면 게임이 무작위로 지어 구분할 수 없다
                self.added.setdefault(norm(full_name(r)), []).append((r[4][0], r[3] or "모드"))
        self.items, self.lucks = self.data["items"], self.data["lucks"]
        # 번역되지 않은 키(item_type_name…)나 0, ??? 는 이름으로 쓰지 않는다
        self.itypes = {r[0]: r[1] for r in self.data.get("itype", []) if re.search("[가-힣一-龥]", r[1]) and r[1] != NONAME}
        self._item_subs()
        self._set_breaks()
        self.names, self.fate_ids = {r[0]: r for r in self.lucks}, {r[0] for r in self.data.get("fate", [])}
        self.fate_line = {r[0]: (r[4][2], n) for n, r in enumerate(self.data.get("fate", [])) if len(r[4]) > 2 and r[4][2]}      # 단계가 있는 역천개명: (계열, 단계 순서)
        self.slots = {**SLOTS, **getattr(self.worker.eng, "slots", {})}
        self.kind_box.configure(values=self._kinds())
        if self.kind.get() not in self._kinds():
            self.kind.set("심법")
        self.mine = None
        self._set_to("", "")      # 다른 세이브의 NPC에게 주지 않게
        self.martial = []
        for t, name, mt in (("skill", "", 0), ("step", "신법", 3), ("ability", "심법", 4)):
            for r in self.data.get(t, []):
                k = SKILL_KIND.get(r[4][0]) if t == "skill" else (name, mt)
                if t == "ability" and r[4][0] in self.slots:
                    k = ("심법(%s)" % self.slots[r[4][0]], mt)
                if k and r[1] != "(이름 없음)":
                    self.martial.append(r + k)
        self.martial_by, self.item_by = {(r[6], r[0]): r for r in self.martial}, {r[0]: r for r in self.items}
        self.minfo = {}
        realms = [n for _, n in sorted(self.grade_names.items())]
        self.grade_box.configure(values=["내 경지"] + realms)
        self.realm_box.configure(values=["전체"] + realms + ["없음"])
        if self.item_realm.get() not in realms + ["없음"]:
            self.item_realm.set("전체")
        for f in (self._fill_items, self._fill_lucks, self._fill_martial, self._fill_npcs, self._fill_extra):
            f()
        n = sum(1 for rs in (self.items, self.lucks, self.martial) for r in rs if r[3])
        self.say("아이템 %d, 운명 %d, 무예·신법·심법 %d개를 읽었습니다. (모드 항목 %d개)" % (len(self.items), len(self.lucks), len(self.martial), n))
        self.person = None      # 게임이나 세이브가 바뀌었을 수 있어 주인공부터 다시 보여 준다
        self._load_npcs()
        self._load_places()

    # ---------------- 메시지
    def _pump(self):
        try:
            while True:
                k, v = self.msgs.get_nowait()
                if k == "log":
                    self.say(v)
                elif k == "error":
                    self.say(v)
                    messagebox.showwarning("알림", v, parent=self.root)
                elif k == "status":
                    self.state = v[0]
                    self.dot.configure(fg=self.col[v[0]])
                    self._run_state()
                    self.status.configure(text=v[1])
                elif k == "update":
                    self._update_done(*v)
                    if self.restart:
                        return
                elif k == "view":
                    self._show_view(v)
                elif k == "leave":      # 다른 세이브의 NPC에게 주지 않게
                    self.mine, self.person, self.people, self.attr_old = None, None, [], {}
                    self._fill_people()
                    self.person_name.configure(text="")
                    self.person_info.configure(text="")
                    for x in self.attr.values():
                        x.set("")
                    self._set_to("", "")
                    self._guide_clear()
                elif k == "enter":      # 다른 세이브일 수 있으므로 인물과 장소를 새로 읽는다
                    self._load_npcs()
                    self._load_places()
                elif k == "month":
                    self._month_seen(v)
                elif k == "mygrade":
                    self.my_grade = v
                    self._fill_martial()
                    self._fill_lucks()
                    self._fill_extra()
                elif k == "names":
                    self._set_names(v)
                elif k == "call":
                    v[0](v[1])
        except queue.Empty:
            pass
        finally:      # 하나를 처리하다 오류가 나도 다음 소식은 계속 받는다
            self.root.after(60, self._pump)

    def close(self):
        self._save_geometry()
        self.worker.stop = True
        self.worker.join(6)       # 후킹을 원래대로 되돌릴 때까지 대기
        self.diary.write("트레이너 종료")
        self.diary.close()
        self.root.destroy()


def main():
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise SystemExit("64비트 파이썬이 필요합니다.")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    main.mutex = k.CreateMutexW(None, False, "GGBH_PyTrainer")
    dup = ctypes.get_last_error() == 183
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except OSError:
        pass
    root = tk.Tk()
    if dup:
        root.withdraw()
        messagebox.showinfo("귀곡팔황 트레이너", "트레이너가 이미 실행 중입니다.")
        return
    app = App(root)
    root.mainloop()
    if app.restart:
        k.CloseHandle(ctypes.c_void_p(main.mutex))      # 새로 켠 트레이너가 중복 실행으로 보이지 않게
        updater.relaunch()


if __name__ == "__main__":
    main()
