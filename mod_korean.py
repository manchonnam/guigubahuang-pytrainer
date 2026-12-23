# -*- coding: utf-8 -*-
"""한자로 나오는 모드의 문구를 한글로 바꾼다. (검법 3820144259, 의상 3856089399, 한글화 DLL의 버전 표시)

사용법:  python mod_korean.py            번역 적용 (모드가 업데이트되어 되돌아갔을 때 다시 실행)
         python mod_korean.py restore    백업한 원본으로 되돌리기
원본은 backup 폴더에 보관하고, 게임이 읽는 암호화 형식과 나머지 데이터는 그대로 유지한다.
"""
import json
import os
import re
import sys

from mods import _HEAD, _KEY, _decode

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
WORKSHOP = os.path.join(os.path.dirname(os.path.dirname(GAME)), "workshop", "content", "1468810")
BACKUP = os.path.join(HERE, "backup")
SWORD = os.path.join(WORKSHOP, "3820144259")
CLOTH = os.path.join(WORKSHOP, "3856089399")
DLL = os.path.join(GAME, "ModExportData", "귀축팔황v11.2한글화", "ModCode", "dll", "MOD_Tc85Yz.dll")

# 이름: 한자 -> 한글. 고유명사이므로 뜻으로 풀지 않고 한자음 그대로 옮긴다
NAMES = {
    "落雨剑": "낙우검", "碧玉剑": "벽옥검", "血影剑": "혈영검", "紫炎剑": "자염검", "金蛇剑": "금사검", "青羽剑": "청우검",
    "黑白世界": "흑백세계", "金翎剑意": "금령검의", "幽冥剑": "유명검", "诛仙剑阵": "주선검진", "金羽剑阵": "금우검진",
    "瞬击": "순격", "破碎虚空": "파쇄허공", "万剑诀": "만검결",
    "灵爆": "영폭", "灵盾": "영순", "青莲": "청련", "乱斩": "난참", "血斩": "혈참", "封天印": "봉천인",
    "紫星剑": "자성검", "紫麟大蛇": "자린대사", "金陵剑": "금릉검", "金蛇狂舞": "금사광무", "落羽": "낙우", "冥羽": "명우",
    "阴阳斩-阳": "음양참-양", "阴阳斩-阴": "음양참-음", "归一决": "귀일결", "万剑": "만검", "深渊地刺": "심연지자", "冥爆": "명폭",
    "缚仙阵": "박선진", "锁仙阵": "쇄선진", "陨星": "운성", "金灵爆": "금령폭", "天灵盾": "천령순", "狮王": "사왕",
    "流星": "유성", "命陨": "명운", "寂灭斩": "적멸참", "圣盾": "성순",
    "Muyi原创技能": "MuYi 창작 무예",
}
# 문장: 게임 공식 한글 번역의 표현을 따른다
PATTERNS = [
    (r"此技能的冷却时间(&\w+&)秒。", r"이 기술의 재사용 대기시간 \1초."),
    (r"此技能的射程(&\w+&)。", r"이 기술의 사거리 \1."),
    (r"此技能的弹道速度(&\w+&)。", r"이 기술의 탄도 속도 \1."),
    (r"此技能的弹道数量(&\w+&)。", r"이 기술의 탄 수 \1."),
    (r"此技能的灵力消耗(&\w+&)点。", r"이 기술의 영력 소모 \1."),
]

SWORD_NAME = "창작 검법·무예 (제작: MuYi)"
SWORD_DESC = """낙우검: 추적
벽옥검: 단일 대상 (청풍검과 비슷함)
혈영검: 기본 게임의 월영검과 비슷함
자염검: 특수 효과 탄막
금사검: 추적하며 주위를 맴돎
청우검: 관통, 원거리, 빠른 탄도
-------------------------------------------
흑백세계: 흑백 탄막을 앞으로 계속 발사, 관통, 밀쳐내기
금령검의: 넓은 원형 광역 공격
유명검: 1단 베기, 2단 폭발, 3단 검기
주선검진: 기본 게임의 낙일검과 비슷함
금우검진: 1단은 거대한 검, 이후 무수한 금빛 깃털이 추적하며 맴돎
순격: 1단 돌진 찌르기, 2단 전체 화면 베기
-------------------------------------------
파쇄허공: 여러 번 전체 화면 베기 (대나무 숲 지도에서는 쓰지 마세요. 효과에 작은 버그가 있으며 게임 자체의 문제입니다)
만검결: 1단은 무수한 비검이 하늘로 솟구치고, 2단은 비검과 천둥이 무작위로 공격
===========================================
복잡한 것은 만들기 어려워(배우기 귀찮아서) 간단한 것만 만들었고, 부가 효과도 기본 게임의 것을 활용했습니다. 대부분의 기술은 경지가 오르면 탄 수가 늘어납니다. 비급은 수정기로 추가하거나, 적을 처치해 얻거나, 마을의 낭야각에서 살 수 있습니다. (기연을 만들기 싫어서가 아니라 무작위 세계를 더 좋아해서입니다) 기본 게임의 기술이 조금 질려서 만든 것이라 NPC도 이 무예를 얻거나 처음부터 가지고 있을 수 있습니다. 수치는 기본 게임과 큰 차이가 없으며 지나치게 강하지 않게 했습니다. (신통마다 발동 조건을 만드는 일이 번거로워 넣지 않았기 때문에 신통을 바로 쓸 수 있습니다. 그래서 신통의 피해를 높이지 않았고, 절기보다 약할 수도 있습니다)
도움을 주신 단체방의 不吃糖, 太白金星布狼牙, 只有梦长 님께 특별히 감사드립니다.

모두 14권
무예 6
절기 6
신통 2
----------
개인 사용 목적으로 만들었습니다. 문제가 있으면 댓글을 남겨 주세요."""
SWORD_UPDATE = """모든 기술에 추가 부가 효과를 넣었습니다.
낙우검
-영폭: 빠른 탄을 추가로 발동하고 적을 1초 동안 얼림
-영순: 2초 동안 무적
==============================
벽옥검
-청련: 푸른 연꽃
-난참: 마구 베기
==============================
혈영검
-혈참: 붉은 베기, 전체 화면 피해
-봉천인: 맞은 적의 모든 기술을 2초 동안 침묵
==============================
자염검
-자성검: 보랏빛 전체 화면 베기
-자린대사: 뱀이 앞의 적을 공격
==============================
금사검
-금릉검: 전체 화면 노란 베기
-금사광무: 뱀이 가운데에서 사방으로 퍼짐
==============================
청우검
-낙우: 지속 피해
-명우: 앞으로 깃털 발사
==============================
흑백세계
-음양참-양: 체력을 일정 비율로 회복
-음양참-음: 체력에 비례한 피해
==============================
금령검의
-귀일결: 2초 동안 무적
-만검: 사방으로 빠른 탄 발사
==============================
유명검
-심연지자: 보랏빛 가시
-명폭: 보랏빛 폭발 구체
==============================
주선검진
-박선진: 적을 제자리에 2초 동안 고정
-쇄선진: 적 주위에 회오리를 불러 계속 공격
==============================
금우검진
-운성: 구체가 적을 2초 동안 기절시킴
-금령폭: 적 주위에서 계속 폭발
==============================
순격
-천령순: 돌진 중 2초 동안 무적
-사왕: 이 기술을 쓴 뒤 회심률 +100%
==============================
파쇄허공
-유성: 1분 동안 유성검이 화면에 무작위로 나타남. 닿은 적은 작은 피해를 입고 1초 동안 속도 50% 감소
-명운: 5초 동안 마우스 방향으로 충격파를 계속 발사
=============================
만검결
-적멸참: 전체 화면 베기
-성순: 1초 동안 적의 탄을 흡수
=============================
기술마다 전용 대기시간 감소 효과가 있습니다. 함께 써도 되고 안 써도 됩니다. 함께 쓰면 대기시간이 보통 3~5초, 쓰지 않으면 15~20초이니 취향대로 고르세요. 이 모드는 거의 완성되어 큰 업데이트는 없을 예정이며, 이후 피해 수치를 일부 조정할 수 있습니다.

새로 시작하는 것을 권장합니다!!!

B站 시연 영상: https://www.bilibili.com/video/BV1N6Jy6pEoi/

대기시간 조정"""
CLOTH_NAME = "<color=#2422CE>[오명객]</color><color=#FF0000><size=30>기본 게임풍 의복 추가</size></color>"
CLOTH_DESC = """<color=#FF0000><size=30>이 모드는 다른 선행 모드가 필요 없습니다</size></color>

<size=150%><color=#2422CE>NPC가 입고 팔 수 있는 의복입니다. 기본 게임의 그림체이며, 게임 속 NPC가 10% 확률로 자동 착용합니다</color></size>

<size=150%><color=#2422CE>만들기 쉽지 않았습니다. 이 일러스트가 마음에 드신다면 추천을 부탁드립니다! 여러분의 반응은 더 많은 일러스트를 만드는 힘이 되고, 어떤 그림체를 좋아하시는지 아는 데도 도움이 됩니다. 도우 여러분의 응원에 감사드립니다!</color></size>

<size=130%><color=#FF0000>
일러스트 6벌, 전투 화면의 작은 캐릭터에도 적용됩니다.

새 세이브와 기존 세이브 모두 바로 추가할 수 있습니다.

NPC를 지우려면 모드 폴더의 modexcel에서 DramaModel과 ModNpcAddWorld를 삭제하세요.

더 많은 일러스트를 보거나 신고로 모드가 내려갈 때를 대비하려면 단체 채팅방 861371564에 들어오세요.

일러스트 주문 제작은 단체 채팅방에서 오명객(吾命客)에게 개인 메시지를 보내 주세요. 빠르면 사흘 안에 완성됩니다. 도우 여러분의 응원에 감사드립니다.

Just a clothing mod, and it won't affect the gameplay due to different language systems.
</color>"""


def encode(b):
    n = len(_KEY)
    return _HEAD + bytes((x + _KEY[i % n]) & 255 for i, x in enumerate(b))


def korean(s):
    """번역문. 모르는 문구면 None"""
    if s in NAMES:
        return NAMES[s]
    if s.endswith("CD减少") and s[:-4] in NAMES:
        return NAMES[s[:-4]] + " 대기시간 감소"
    for a, b in PATTERNS:
        if re.fullmatch(a, s):
            return re.sub(a, b, s)
    return None


def tr_text(t):
    """LocalText: 원문(ch)은 두고 한국어(kr)만 추가"""
    miss = []

    def add(m):
        k = korean(json.loads(m[2]))
        if k is None:
            miss.append(m[2])
            return m[0]
        return m[0] + "," + m[1] + '"kr": ' + json.dumps(k, ensure_ascii=False)
    t = re.sub(r'(\s*)"ch": ("(?:\\.|[^"\\])*")(?!\s*,\s*"kr")', add, t)
    return t, miss


def tr_cloth(t):
    return t.replace('"name": "衣服"', '"name": "의복"').replace('"desc": "无"', '"desc": "없음"'), []


def tr_info(values):
    """모드 목록에 보이는 제목·설명"""
    def f(t):
        d = json.loads(t)
        p = d.get("projectData", d)
        for k, v in values.items():
            a, b = (json.dumps(k) + ":" + json.dumps(x, ensure_ascii=False) for x in (p.get(k), v))
            if a not in t and p.get(k) != v:
                return t, [k]
            t = t.replace(a, b, 1)
        return t, []
    return f


SWORD_INFO = tr_info({"name": SWORD_NAME, "desc": SWORD_DESC, "curUpdateDesc": SWORD_UPDATE})
JOBS = [
    (os.path.join(SWORD, "debug", "Mod_RcOfus", "ModExcel", "LocalText.json"), tr_text),
    (os.path.join(SWORD, "debug", "Mod_RcOfus", "ModExportData.cache"), SWORD_INFO),
    (os.path.join(SWORD, "ModProject", "ModProject.cache"), SWORD_INFO),
    (os.path.join(CLOTH, "ModExcel", "ItemProps.json"), tr_cloth),
    (os.path.join(CLOTH, "ModExportData.cache"), tr_info({"name": CLOTH_NAME, "desc": CLOTH_DESC, "curUpdateDesc": "형제님, 향기가 좋군요"})),
]


def backup_path(p):
    base = WORKSHOP if p.startswith(WORKSHOP) else os.path.join(GAME, "ModExportData")
    return os.path.join(BACKUP, os.path.relpath(p, base))


def write(p, old, new):
    """원본(old)을 백업하고 임시 파일을 거쳐 안전하게 교체"""
    b = backup_path(p)
    if old is not None:
        os.makedirs(os.path.dirname(b), exist_ok=True)
        with open(b, "wb") as f:
            f.write(old)
    with open(p + ".tmp", "wb") as f:
        f.write(new)
    os.replace(p + ".tmp", p)


def apply():
    for p, fn in JOBS:
        name = os.path.relpath(p, WORKSHOP)
        if not os.path.exists(p):
            print("없음(건너뜀):", name)
            continue
        with open(p, "rb") as f:
            raw = f.read()
        enc = raw.startswith(_HEAD)
        plain = _decode(raw)
        b = backup_path(p)
        redo = os.path.exists(b) and re.search("[가-힣]", plain.decode("utf-8", "replace")) is not None
        if redo:      # 이미 번역한 파일이면 백업한 원본에서 다시 번역하고, 원본 백업은 덮어쓰지 않는다
            with open(b, "rb") as f:
                src = f.read()
            enc, plain = src.startswith(_HEAD), _decode(src)
        if enc and encode(plain) != (src if redo else raw):
            print("형식이 달라 건너뜀:", name)
            continue
        new, miss = fn(plain.decode("utf-8"))
        json.loads(new, strict=False)      # 깨진 파일은 쓰지 않는다
        for x in miss:
            print("번역이 없는 문구:", name, x)
        out = new.encode("utf-8")
        out = encode(out) if enc else out
        if out == raw:
            print("이미 적용됨:", name)
        else:
            write(p, None if redo else raw, out)
            print("번역함:", name)
    # DLL: 버전 표시의 '읽는 중' 문구만 같은 길이로 교체 (다른 한자는 세이브 기록 키·로그라 바꾸면 안 됨)
    if os.path.exists(DLL):
        with open(DLL, "rb") as f:
            raw = f.read()
        a, b = (b"\x07" + s.encode("utf-16-le") + b"\x01" for s in ("读取中", "로딩중"))
        if raw.count(a) == 1:
            write(DLL, raw, raw.replace(a, b))
            print("번역함: 한글화 DLL의 버전 표시")
        else:
            print("이미 적용됨 또는 대상 없음: 한글화 DLL")


def restore():
    for p in [j[0] for j in JOBS] + [DLL]:
        b = backup_path(p)
        if os.path.exists(b) and os.path.exists(p):
            with open(b, "rb") as f:
                d = f.read()
            with open(p + ".tmp", "wb") as f:
                f.write(d)
            os.replace(p + ".tmp", p)
            print("되돌림:", os.path.basename(p))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    restore() if sys.argv[1:] == ["restore"] else apply()
