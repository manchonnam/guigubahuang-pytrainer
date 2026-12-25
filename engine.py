# -*- coding: utf-8 -*-
"""귀곡팔황 트레이너 엔진 (표준 라이브러리만 사용, 64비트 파이썬 전용)

- 고정 주소를 쓰지 않고 il2cpp 공개 API로 클래스/함수/필드를 '이름'으로 찾는다.
- 게임 함수 호출은 game.Update 후킹을 통해 게임 메인 스레드에서만 실행한다.
- 코드 후킹은 옵션을 켤 때만 설치하고, 끄거나 종료하면 원래 바이트로 되돌린다.
"""
import ctypes as C
import ctypes.wintypes as W
import contextlib
import re
import struct
import threading
import time

PROCESS_NAME = "guigubahuang.exe"
MODULE_NAME = "GameAssembly.dll"
MAGIC = b"GGBHPYT1"

k32 = C.WinDLL("kernel32", use_last_error=True)


class TrainerError(Exception):
    """사용자에게 그대로 보여줄 수 있는 오류"""


# ---------------------------------------------------------------- Win32
class PROCESSENTRY32W(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("pid", W.DWORD), ("heap", C.c_size_t),
                ("mod", W.DWORD), ("threads", W.DWORD), ("ppid", W.DWORD), ("pri", W.LONG),
                ("flags", W.DWORD), ("exe", W.WCHAR * 260)]


class MODULEENTRY32W(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("mid", W.DWORD), ("pid", W.DWORD), ("g", W.DWORD), ("p", W.DWORD),
                ("base", C.c_void_p), ("size", W.DWORD), ("hmod", W.HMODULE),
                ("name", W.WCHAR * 256), ("path", W.WCHAR * 260)]


class THREADENTRY32(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("usage", W.DWORD), ("tid", W.DWORD), ("pid", W.DWORD),
                ("base", W.LONG), ("delta", W.LONG), ("flags", W.DWORD)]


class MEMORY_BASIC_INFORMATION(C.Structure):
    _fields_ = [("BaseAddress", C.c_size_t), ("AllocationBase", C.c_size_t), ("AllocationProtect", W.DWORD),
                ("PartitionId", W.WORD), ("RegionSize", C.c_size_t), ("State", W.DWORD),
                ("Protect", W.DWORD), ("Type", W.DWORD)]


def _api(name, res, *args):
    f = getattr(k32, name)
    f.restype, f.argtypes = res, args
    return f


_Snap = _api("CreateToolhelp32Snapshot", W.HANDLE, W.DWORD, W.DWORD)
_P1 = _api("Process32FirstW", W.BOOL, W.HANDLE, C.POINTER(PROCESSENTRY32W))
_P2 = _api("Process32NextW", W.BOOL, W.HANDLE, C.POINTER(PROCESSENTRY32W))
_M1 = _api("Module32FirstW", W.BOOL, W.HANDLE, C.POINTER(MODULEENTRY32W))
_M2 = _api("Module32NextW", W.BOOL, W.HANDLE, C.POINTER(MODULEENTRY32W))
_T1 = _api("Thread32First", W.BOOL, W.HANDLE, C.POINTER(THREADENTRY32))
_T2 = _api("Thread32Next", W.BOOL, W.HANDLE, C.POINTER(THREADENTRY32))
_Close = _api("CloseHandle", W.BOOL, W.HANDLE)
_Open = _api("OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_RPM = _api("ReadProcessMemory", W.BOOL, W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t))
_WPM = _api("WriteProcessMemory", W.BOOL, W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t))
_Alloc = _api("VirtualAllocEx", C.c_void_p, W.HANDLE, C.c_void_p, C.c_size_t, W.DWORD, W.DWORD)
_Query = _api("VirtualQueryEx", C.c_size_t, W.HANDLE, C.c_void_p, C.POINTER(MEMORY_BASIC_INFORMATION), C.c_size_t)
_Protect = _api("VirtualProtectEx", W.BOOL, W.HANDLE, C.c_void_p, C.c_size_t, W.DWORD, C.POINTER(W.DWORD))
_Flush = _api("FlushInstructionCache", W.BOOL, W.HANDLE, C.c_void_p, C.c_size_t)
_CRT = _api("CreateRemoteThread", W.HANDLE, W.HANDLE, C.c_void_p, C.c_size_t, C.c_void_p, C.c_void_p, W.DWORD, C.c_void_p)
_Wait = _api("WaitForSingleObject", W.DWORD, W.HANDLE, W.DWORD)
_ExitCode = _api("GetExitCodeProcess", W.BOOL, W.HANDLE, C.POINTER(W.DWORD))
_OpenThread = _api("OpenThread", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_Suspend = _api("SuspendThread", W.DWORD, W.HANDLE)
_Resume = _api("ResumeThread", W.DWORD, W.HANDLE)
_GetCtx = _api("GetThreadContext", W.BOOL, W.HANDLE, C.c_void_p)

_INVALID = C.c_void_p(-1).value


def find_pid(name=PROCESS_NAME):
    s = _Snap(2, 0)
    e = PROCESSENTRY32W()
    e.dwSize = C.sizeof(e)
    try:
        ok = _P1(s, C.byref(e))
        while ok:
            if e.exe.lower() == name.lower():
                return e.pid
            ok = _P2(s, C.byref(e))
    finally:
        _Close(s)
    return None


def process_age(pid):
    h = _Open(0x1000, False, pid)
    if not h:
        return 0.0
    try:
        t = [W.FILETIME() for _ in range(4)]
        if not k32.GetProcessTimes(W.HANDLE(h), *[C.byref(x) for x in t]):
            return 0.0
        return time.time() - (((t[0].dwHighDateTime << 32) | t[0].dwLowDateTime) / 1e7 - 11644473600)
    finally:
        _Close(h)

def find_module(pid, name=MODULE_NAME):
    s = _Snap(0x18, pid)
    if not s or s == _INVALID:
        return None
    e = MODULEENTRY32W()
    e.dwSize = C.sizeof(e)
    try:
        ok = _M1(s, C.byref(e))
        while ok:
            if e.name.lower() == name.lower():
                return e.base, e.size, e.path
            ok = _M2(s, C.byref(e))
    finally:
        _Close(s)
    return None


# ---------------------------------------------------------------- 원격 메모리
class Memory:
    def __init__(self, pid):
        self.pid = pid
        self.h = _Open(0x43A, False, pid)  # 스레드 생성 + VM + 정보 조회
        if not self.h:
            raise TrainerError("게임 프로세스를 열 수 없습니다. 게임을 관리자 권한으로 실행했다면 트레이너도 관리자 권한으로 실행하세요.")

    def close(self):
        if self.h:
            _Close(self.h)
            self.h = None

    def alive(self):
        c = W.DWORD()
        return bool(self.h) and bool(_ExitCode(self.h, C.byref(c))) and c.value == 259

    def exit_code(self):
        """게임이 끝난 까닭: 0=정상 종료, 0xC0000005=잘못된 메모리 접근 등"""
        c = W.DWORD()
        _ExitCode(self.h, C.byref(c))
        return c.value

    def read(self, a, n):
        b = C.create_string_buffer(n)
        g = C.c_size_t()
        if not a or a < 0x10000 or not _RPM(self.h, a, b, n, C.byref(g)) or g.value != n:
            raise TrainerError("메모리 읽기 실패 (0x%X)" % (a or 0))
        return b.raw

    def write(self, a, d):
        g = C.c_size_t()
        if not a or a < 0x10000 or not _WPM(self.h, a, bytes(d), len(d), C.byref(g)) or g.value != len(d):
            raise TrainerError("메모리 쓰기 실패 (0x%X)" % (a or 0))

    def u64(self, a): return struct.unpack("<Q", self.read(a, 8))[0]
    def i32(self, a): return struct.unpack("<i", self.read(a, 4))[0]
    def u8(self, a): return self.read(a, 1)[0]
    def w_u64(self, a, v): self.write(a, struct.pack("<Q", v))
    def w_i32(self, a, v): self.write(a, struct.pack("<i", v))

    def cstr(self, a, limit=256):
        out = b""
        while len(out) < limit:
            n = min(64, 0x1000 - (a + len(out)) % 0x1000)
            out += self.read(a + len(out), n)
            if b"\0" in out:
                return out.split(b"\0")[0].decode("utf-8", "replace")
        return out.decode("utf-8", "replace")

    def string(self, a):
        """System.String 읽기"""
        if not a:
            return ""
        n = self.i32(a + 0x10)
        if n <= 0 or n > 20000:
            return ""
        return self.read(a + 0x14, n * 2).decode("utf-16-le", "replace")

    def alloc_near(self, base, size, span):
        """rel32로 닿는 위치에 실행 가능한 메모리를 할당"""
        mbi = MEMORY_BASIC_INFORMATION()
        a = (base + span + 0xFFFF) & ~0xFFFF
        end = base + 0x7FF00000 - size
        while a < end:
            if not _Query(self.h, a, C.byref(mbi), C.sizeof(mbi)):
                break
            nxt = mbi.BaseAddress + mbi.RegionSize
            if mbi.State == 0x10000:
                p = (max(a, mbi.BaseAddress) + 0xFFFF) & ~0xFFFF
                if p + size <= nxt:
                    r = _Alloc(self.h, p, size, 0x3000, 0x40)
                    if r:
                        return r
            a = max(nxt, a + 0x10000)
        raise TrainerError("게임 모듈 근처에 메모리를 확보하지 못했습니다.")

    def threads(self):
        s = _Snap(4, 0)
        e = THREADENTRY32()
        e.dwSize = C.sizeof(e)
        out = []
        try:
            ok = _T1(s, C.byref(e))
            while ok:
                if e.pid == self.pid:
                    out.append(e.tid)
                ok = _T2(s, C.byref(e))
        finally:
            _Close(s)
        return out

    def patch_code(self, addr, data):
        """모든 스레드를 잠시 멈추고, 해당 위치를 실행 중인 스레드가 없을 때만 교체"""
        for _ in range(50):
            hs = []
            busy = False
            try:
                for tid in self.threads():
                    t = _OpenThread(0x4A, False, tid)  # SUSPEND_RESUME | GET_CONTEXT | QUERY
                    if not t:
                        continue
                    if _Suspend(t) == 0xFFFFFFFF:
                        _Close(t)
                        continue
                    hs.append(t)
                    raw = C.create_string_buffer(1232 + 16)
                    p = (C.addressof(raw) + 15) & ~15
                    C.c_uint32.from_address(p + 0x30).value = 0x100001  # CONTEXT_CONTROL
                    if not _GetCtx(t, p):
                        busy = True
                        break
                    rip = C.c_uint64.from_address(p + 0xF8).value
                    if addr < rip < addr + len(data):
                        busy = True
                        break
                if not busy:
                    old = W.DWORD()
                    if not _Protect(self.h, addr, len(data), 0x40, C.byref(old)):
                        raise TrainerError("코드 영역 보호를 변경하지 못했습니다.")
                    try:
                        self.write(addr, data)
                    finally:
                        _Protect(self.h, addr, len(data), old.value, C.byref(old))
                    _Flush(self.h, addr, len(data))
                    return
            finally:
                for t in hs:
                    _Resume(t)
                    _Close(t)
            time.sleep(0.01)
        raise TrainerError("게임이 해당 코드를 실행 중이라 적용하지 못했습니다. 다시 시도하세요.")


# ---------------------------------------------------------------- PE 파일
class PEFile:
    """디스크의 원본 DLL. export 주소와 '깨끗한' 원본 바이트를 얻는다."""

    def __init__(self, path):
        self.f = open(path, "rb")
        hd = self.f.read(4096)
        pe = struct.unpack_from("<I", hd, 0x3C)[0]
        ns = struct.unpack_from("<H", hd, pe + 6)[0]
        opt = struct.unpack_from("<H", hd, pe + 20)[0]
        self.secs = [struct.unpack_from("<IIII", hd, pe + 24 + opt + 40 * i + 8) for i in range(ns)]
        er, es = struct.unpack_from("<II", hd, pe + 24 + 112)
        ex = self.read(er, es)
        g = lambda fmt, r: struct.unpack_from(fmt, ex, r - er)
        nn = g("<I", er + 24)[0]
        fr, nr, orr = g("<III", er + 28)
        self.exports = {}
        for i in range(nn):
            p = g("<I", nr + 4 * i)[0] - er
            name = ex[p:ex.index(b"\0", p)].decode("ascii", "replace")
            self.exports[name] = g("<I", fr + 4 * g("<H", orr + 2 * i)[0])[0]

    def read(self, rva, n):
        for vs, va, rs, ro in self.secs:
            if va <= rva < va + max(vs, rs):
                self.f.seek(ro + rva - va)
                return self.f.read(n)
        raise TrainerError("DLL에서 주소를 찾지 못했습니다.")

    def close(self):
        self.f.close()


# ---------------------------------------------------------------- 작은 x64 도구
def insn_len(b, i):
    """함수 첫머리에 나오는 명령만 해석한다. (길이, rip상대 disp 위치 또는 None). 모르면 예외."""
    s = i
    while b[i] in (0x66, 0xF2, 0xF3):
        i += 1
    if 0x40 <= b[i] <= 0x4F:
        i += 1
    op = b[i]
    i += 1
    imm = 0
    if 0x50 <= op <= 0x5F:
        return i - s, None
    if op == 0xE8:                          # call
        return i + 4 - s, i - s
    if op == 0x0F:
        op2 = b[i]
        i += 1
        if 0x80 <= op2 <= 0x8F:             # 조건 분기
            return i + 4 - s, i - s
        if op2 not in (0x10, 0x11, 0x28, 0x29, 0x57, 0xB6, 0xB7, 0xBE, 0xBF, 0x1F, 0x6E, 0x7E, 0x5B):
            raise TrainerError("해석할 수 없는 함수 시작 코드입니다.")
    elif op in (0x80, 0x83, 0xC6):
        imm = 1
    elif op in (0x81, 0xC7):
        imm = 4
    elif op not in (0x01, 0x03, 0x29, 0x2B, 0x31, 0x33, 0x38, 0x39, 0x3B, 0x84, 0x85, 0x88, 0x89, 0x8A, 0x8B, 0x8D, 0x63):
        raise TrainerError("해석할 수 없는 함수 시작 코드입니다.")
    m = b[i]
    i += 1
    mod, rm = m >> 6, m & 7
    rip = None
    if mod != 3:
        if rm == 4:
            sib = b[i]
            i += 1
            if mod == 0 and sib & 7 == 5:
                i += 4
        elif mod == 0 and rm == 5:
            rip = i - s
            i += 4
        i += {0: 0, 1: 1, 2: 4}[mod]
    return i + imm - s, rip


class Asm:
    """라벨과 절대주소(rip상대)를 지원하는 초소형 조립기"""

    def __init__(self, org):
        self.org, self.b, self.lab, self.fix = org, bytearray(), {}, []

    def raw(self, h):
        self.b += bytes.fromhex(h)
        return self

    def rip(self, h, target, tail=""):
        """h + disp32(target) + tail"""
        self.raw(h)
        t = bytes.fromhex(tail)
        self.b += struct.pack("<i", target - (self.org + len(self.b) + 4 + len(t))) + t
        return self

    def j(self, h, label):
        self.raw(h)
        self.fix.append((len(self.b), label))
        self.b += b"\0\0\0\0"
        return self

    def L(self, label):
        self.lab[label] = len(self.b)
        return self

    def done(self):
        for p, l in self.fix:
            struct.pack_into("<i", self.b, p, self.lab[l] - p - 4)
        return bytes(self.b)


JE, JNE, JGE, JLE, JL, JG, JAE, JBE, JMP = "0F84", "0F85", "0F8D", "0F8E", "0F8C", "0F8F", "0F83", "0F86", "E9"

# 원격 버퍼 배치
OFF_FLAGS = 0x10       # 기능 플래그 (각 1바이트)
OFF_KPLAYER = 0x40     # UnitCtrlPlayer 클래스
OFF_PLAYER = 0x48      # 주인공 WorldUnitBase
OFF_STATE = 0x50       # 메인 스레드 명령 상태 0=없음 1=요청 2=완료
OFF_COUNT = 0x54
OFF_BCOUNT = 0x5C
OFF_FRAME = 0x60       # game.Update 실행 횟수
OFF_DROP = 0x68        # 드랍 확률 기준값 (만분율)
OFF_ROLL = 0x70        # 드랍: rsp(8) + 원래 난수(4) + 바꾼 난수(4)
OFF_LOCKS = 0x80       # 추가로 고정한 선천운명 ID 16개 (첫 번째 고정은 게임의 lockLuckID가 갖는다)
OFF_RATES = 0xC0       # 수련 배수, 도심 배수, 탐색 범위, 가방 칸 (각 4바이트)
OFF_CODE = 0x100
OFF_HOOKS = 0x800
OFF_CALLS = 0x3000     # 메인 스레드용 호출 목록
OFF_BCALLS = 0x6000    # 준비 단계(원격 스레드)용 호출 목록
OFF_DATA = 0x9000
SIZE = 0x20000
CALL_SIZE = 48         # fn, a, b, c, d, out

FLAGS = ["floorfix", "god", "onehit", "mp", "sp", "dp", "cd", "item", "time", "study", "steal", "upgrade",
         "escape", "relation", "drop", "redluck", "luck9", "lockany", "pill", "durable", "view", "luckinf",
         "train10", "trainmax", "studyone", "perfect", "heart", "contract", "enter", "orangeluck",
         "nomeet", "absorb", "godup", "doorup", "seed", "fastreal", "relicpick", "bag"]

# NPC 응답 결과(1=수락)를 확인하는 'cmp dword ptr [r14+30h], 1' 명령
_ACCEPT = ("41837E3001", 0x1800)
# 고른 개수를 3과 비교하는 'mov eax, [rdi+18h]; cmp eax, 3'
_PICK = ("8B471883F8037E", 0x280)
# 칸 이름(운명 ID)과 고정된 ID를 문자열로 비교하기 직전의 'xor r8d,r8d; mov rdx,rax'
_SAME = "4533C0488BD0"
_LOCK0 = "UICreatePlayerProperty/<>c__DisplayClass19_0"
# 후킹 대상: 이름 -> (클래스, 메서드, 인자 수, 관련 플래그[, (함수 안에서 찾을 바이트, 찾을 범위)])
HOOKS = {
    "hp": ("UnitDataBase", "AddHP", 1, ("god", "onehit")),
    "mp": ("UnitDataBase", "AddMP", 2, ("mp",)),
    "sp": ("UnitDataBase", "AddSP", 2, ("sp",)),
    "dp": ("UnitDataBase", "AddDP", 2, ("dp",)),
    "cd_skill": ("SkillDataAttack", "get_cdTime", 0, ("cd",)),
    "cd_step": ("StepDataBase", "get_cdTime", 0, ("cd",)),
    "cd_prop": ("PropItemDataBase", "get_cdTime", 0, ("cd",)),
    "item": ("UnitActionPropUse", "CostPropItem", 0, ("item",)),
    "item_use": ("WorldUnitData", "CostPropItem", 3, ("item",)),      # 약을 쓸 때는 위 함수를 거치지 않고 바로 가방을 깎는다
    "time": ("WorldUnitBase", "AddResidueDay", 2, ("time",)),
    "study": ("UnitActionPropMartialStudy", "IsBasRequire", 3, ("study",)),
    "steal": ("UnitActionRoleStealItem", "CompleteRate", 2, ("steal",)),
    "steal_found": ("UnitActionRoleStealItem", "DiscoverRate", 1, ("steal",)),
    "upgrade": ("UnitActionRoleUpGrade", "GetCompleteRate", 2, ("upgrade",)),
    "escape": ("UnitActionRoleEscape", "<PlayerToNPCAction>b__18_0", 0, ("escape",)),
    "rel_set": ("UnitActionFeedback104", "OnCreate", 0, ("relation",), _ACCEPT),
    "rel_drill": ("UnitActionFeedback1012", "OnCreate", 0, ("relation",), ("41837E3001", 0xC00)),
    "rel_talk": ("UnitActionFeedback1013", "OnCreate", 0, ("relation",), ("41837E3001", 0x880)),
    "rel_ask": ("UnitActionFeedback1003", "AddFBLog", 0, ("relation",)),
    "rel_invite": ("UnitActionRoleInvite", "PlayerToNPCAction", 0, ("relation",)),
    "rel_trains": ("UnitActionRoleTrains", "PlayerToNPCAction", 0, ("relation",)),
    "drop": ("RewardTool", "GetReward", 5, ("drop",), ("488BBC24A000000033DB4885FF", 0x1000)),
    # 캐릭터 생성 화면의 선천운명: 추첨 후보, 선택 개수 제한(일반 / 지정 인물 화면), 생성 버튼의 개수 검사
    "luck_pool": ("ConfRoleCreateFeature", "RandomItem", 4, ("redluck", "orangeluck"), ("488B9424E00000004885D20F84", 0x640)),
    "luck_pick": ("UICreatePlayerProperty/<>c__DisplayClass19_3", "<RandomProperty>b__9", 1, ("luck9",), _PICK),
    "luck_pick2": ("UICreatePlayerProperty/<>c__DisplayClass21_0", "<UpdatePropertySpecificNpc>b__3", 1, ("luck9",), _PICK),
    "luck_check": ("UICreatePlayer", "ChechIsCanCreate", 0, ("luck9",), ("488B8B98000000488BF84885C90F84", 0x5E0)),
    # 선천운명 고정: 자물쇠 누르기, 추첨에 고정 운명 넣기, 칸 만들기(이미 있으면 건너뜀), 새 칸의 자물쇠 그림, 지정 인물 전용 운명 지우기, 고정된 칸인지 이름으로 비교하는 여섯 곳
    "lock_set": ("UICreatePlayerProperty", "CancelLuckLock", 2, ("lockany",), ("4C8D7550488BF84084F6750941C70600000000EB66", 0x200)),
    "lock_list": ("UICreatePlayerProperty", "RandomProperty", 2, ("lockany",), ("8B57504533C0488BC8E8", 0x800)),
    "lock_make": (_LOCK0, "<RandomProperty>b__2", 0, ("lockany",), ("8B4150413947100F84", 0x800)),
    "lock_new": (_LOCK0, "<RandomProperty>b__2", 0, ("lockany",), ("8B495041394F10", 0x900)),
    "lock_keep": ("UICreatePlayerProperty", "UpdatePropertySpecificNpc", 1, ("lockany",), ("488D542430488BD8896C2430E8", 0xA00)),
    "lock_icon": ("UICreatePlayerProperty", "CancelLuckLock", 2, ("lockany",), (_SAME + "488BCDE8", 0x400)),
    "lock_mark": ("UICreatePlayerProperty/<>c__DisplayClass19_2", "<RandomProperty>g__UpdateUnlock|6", 0, ("lockany",), (_SAME + "488BCDE8", 0x400)),
    "lock_click": ("UICreatePlayerProperty", "RandomProperty", 2, ("lockany",), (_SAME + "488BCBE8", 0x600)),
    "lock_roll": ("UICreatePlayerProperty", "OnRandom", 0, ("lockany",), (_SAME + "488BCBE8", 0x300)),
    "lock_clear": (_LOCK0, "<RandomProperty>b__1", 0, ("lockany",), (_SAME + "488BCEE8", 0x600)),
    "lock_anim": (_LOCK0, "<RandomProperty>b__1", 0, ("lockany",), (_SAME + "498BCEE8", 0x800)),
    # 경지보다 높은 단약 사용, 경지보다 높은 장비 착용
    "pill": ("ConfItemPill", "IsUse", 3, ("pill",)),
    "equip": ("UnitActionPropEquip", "IsCreate", 1, ("pill",), ("3BD80F8E", 0x300)),
    "durable": ("PropItemArtifact", "AddDurable", 1, ("durable",)),
    "view": ("DataWorld/World", "get_worldPlayerView", 0, ("view",)),
    "luckinf": ("WorldUnitLuckBase", "OnWorldRun", 0, ("luckinf",)),
    "train": ("UnitActionMartialTrain", "OnCreate", 0, ("train10", "trainmax"), ("488B4A104885C90F84", 0x300)),
    "studyone": ("UnitActionPropMartialStudy", "OnCreate", 0, ("studyone",)),
    "study_skip": ("UIMartialLearnGame", "StartGame", 0, ("studyone",)),      # 비급 학습 미니게임
    "perfect_lv": ("UnitActionMartialRealize", ".ctor", 1, ("perfect",), ("48894C2420418BD4", 0x400)),
    "perfect_val": ("UnitActionMartialRealize", ".ctor", 1, ("perfect",), ("41894718E8", 0x400)),
    "heart": ("DataUnit/TaoistHeart", "AddHeartEffectHP", 4, ("heart",)),
    "contract": ("PotMonMgr", "GetContractNum", 0, ("contract",)),
    "enter": ("MapBuildSchool", "OpenBuild", 0, ("enter",), ("4D8B811002000041FF9108020000", 0x200)),
    # 지도에서 밟아서 만나는 적: 두 함수 모두 만남만 처리한다 (일반 지역 / 특수 지형 1001)
    # 전투 이펙트의 "장애물·바닥 숨기기" 명령. 숨긴 채 다음 방으로 넘어가면 게임이 장애물을 만들다 오류를 내고 멈춘다
    "fx_floor": ("EffectCmdCtrl", "ActionBarrierAndFloor", 1, ("floorfix",)),
    # 같은 보스용 이펙트가 주인공을 보스 방 한가운데 좌표로 옮기고 카메라를 크게 벌리는 명령 (작은 방에서는 방 밖으로 나가고 카메라가 굳는다)
    "fx_move": ("EffectCmdCtrl", "SetPlayerUnit", 1, ("floorfix",)),
    "fx_zoom": ("EffectCmdCtrl", "AddOrthoSize", 1, ("floorfix",)),
    "meet_move": ("WorldSpecialMonstAreaTrigger", "OnMovePoint", 1, ("nomeet",)),
    "meet_terr": ("WorldSpecialMonstTrigger1001", "OnSetPoint", 1, ("nomeet",)),
    "absorb": ("DevilDemonAbsorb", "GetAbsorbRate", 1, ("absorb",)),
    "godup": ("DataWorld/World/GodEyeData", "IsCanUpGrade", 1, ("godup",)),
    # 청린지 승급: 자원과 최대 단계는 그대로 확인하고, 그다음의 자격 검사만 통과시킨다
    "doorup": ("MapBuildSchoolDragonDoor", "CheckUpgradeDragonDoor", 2, ("doorup",), ("84C00F84C602000033C9", 0x400)),
    "seed": ("DataUnit/TaoistHeart", "SeedUpLevel", 2, ("seed",)),
    "fastreal": ("UIBase", "DelayTime", 3, ("fastreal",)),
    "relicpick": ("ConfGameDifficultyValue", "IsUnlock", 1, ("relicpick",)),
    "bag": ("DataUnit/UnitDataProps", "GetGridMaxNum", 0, ("bag",)),      # 가방의 최대 칸. 화면과 가득 찼는지 검사가 모두 이 함수를 쓴다
}

# 일반 호출용 메서드: 이름 -> (클래스, 메서드, 인자 수)
METHODS = {
    "update": ("game", "Update", 0), "CreateAction": ("WorldUnitBase", "CreateAction", 2),
    "Money": ("WorldUnitData", "RewardPropMoney", 1),
    "OpenMask": ("DataMap/Map", "OpenMask", 3),
    "setTimeScale": ("Time", "set_timeScale", 1), "getTimeScale": ("Time", "get_timeScale", 0),
    "inBattle": ("SceneType", "get_battle", 0), "SetIntim": ("DataUnit/RelationData", "SetIntim", 2),
    "AddPotMon": ("PotMonMgr", "AddPotMon", 3), "Script": ("DramaFunctionTool", "OptionsFunction", 2),
    "ScriptData": ("DramaFunctionData", ".ctor", 0), "MartialArg": ("RandomGetRewardData", ".ctor", 3),
    "getSchool": ("WorldUnitData", "get_school", 0), "getSchoolData": ("MapBuildSchool", "get_buildData", 0),
    "buildName": ("MapBuildBase", "get_name", 0), "RandomProperty": ("UICreatePlayerProperty", "RandomProperty", 2),
    "PropUseRun": ("UnitActionPropUse", "OnCreate", 0), "PropUseCheck": ("UnitActionPropUse", "IsCreate", 1), "PropEquipCheck": ("UnitActionPropEquip", "IsCreate", 1),
    "PillCheck": ("PropItemPill", "IsCreate", 3), "RealizeClick": ("UIMartialRealize", "OnRealizeClick", 0),
    "DynBase": ("DynInt", "get_baseValue", 0), "DynValue": ("DynInt", "get_value", 0),
    "LearnEnd": ("UIMartialLearnGame", "GameEnd", 0), "RelicList": ("UIIntoGameDrama/<>c__DisplayClass9_0", "<UpdateUI>b__4", 0),
    "SwordEffect": ("SoulDevourSwordMgr", "EffectProcess", 2), "SwordExp": ("SoulDevourSwordMgr", "AddExp", 1),
    "Auction": ("MapBuildTownAuction", "UpdateAuctionData", 0), "Transfer": ("MapBuildTownTransfer", "OpenBuild", 1),
    "Storage": ("MapBuildTownStorage", "GetPlayerStorage", 0), "OpenStorage": ("MapBuildTownStorage", "OpenBuild", 1),
}
# 게임 코드가 아닌 유니티 클래스: 이름 -> (어셈블리, 네임스페이스)
UNITY = {
    "Time": ("UnityEngine.CoreModule", "UnityEngine"), "Component": ("UnityEngine.CoreModule", "UnityEngine"),
    "GameObject": ("UnityEngine.CoreModule", "UnityEngine"), "Transform": ("UnityEngine.CoreModule", "UnityEngine"),
    "Slider": ("UnityEngine.UI", "UnityEngine.UI"), "Toggle": ("UnityEngine.UI", "UnityEngine.UI"),
    "RawImage": ("UnityEngine.UI", "UnityEngine.UI"),
}
UNITY.update({n: ("UnityEngine.CoreModule", "UnityEngine") for n in ("Object", "RectTransform", "Camera", "Texture2D", "RenderTexture")})
# 인물 얼굴 그림
METHODS.update({
    "FaceDraw": ("PortraitModel", "CreateTexture", 7), "faceSize": ("RectTransform", "set_sizeDelta", 1), "rawTexture": ("RawImage", "get_texture", 0),
    "rtWidth": ("RenderTexture", "get_width", 0), "rtHeight": ("RenderTexture", "get_height", 0),
    "rtActive": ("RenderTexture", "get_active", 0), "rtSetActive": ("RenderTexture", "set_active", 1),
    "cameras": ("Camera", "get_allCameras", 0), "camTarget": ("Camera", "get_targetTexture", 0), "camRender": ("Camera", "Render", 0),
    "compObject": ("Component", "get_gameObject", 0), "pixels": ("Texture2D", "GetWritableImageData", 1), "pixelBytes": ("Texture2D", "GetRawImageDataSize", 0),
})
# 게임의 타이머 (멈췄을 때 다시 돌린다)
UNITY["MonoBehaviour"] = ("UnityEngine.CoreModule", "UnityEngine")
# 비급을 배우고 장착까지 시키는 게임 함수 (게임이 만드는 NPC에게 쓰는 것). 모자란 자질과 도점을 채워 준다
METHODS["StudyEquip"] = ("DramaFunction", "<CreateSoulSwordNpc>g__StudyAndEquip|344_3", 2)
METHODS["MartialEquip"] = ("UnitActionMartialEquip", ".ctor", 2)
METHODS["PotOwned"] = ("DevilDemonMgr", "IsOpenDevilDemon", 0)
METHODS["PotUsable"] = ("DevilDemonMgr", "IsCanUse", 0)
METHODS["EyeUsable"] = ("DataWorld/World/GodEyeData", "IsCanUse", 0)
METHODS["TimerLoop"] = ("TimerMgr", "UpdateAllTime", 0)
METHODS.update({"nowTime": ("Time", "get_time", 0), "nowUntime": ("Time", "get_unscaledTime", 0), "nowFrame": ("Time", "get_frameCount", 0)})
# 캐릭터 생성 화면의 외형
METHODS.update({
    "SetDress": ("UICreatePlayerFacade/FacadeItemData", "SetValueInID", 1), "LookUpdate": ("UICreatePlayerFacade", "UpdateFacade", 1),
    "LookOffset": ("UICreatePlayerFacade", "UpdateModelOffset", 0), "LookRoot": ("UICreatePlayerBase/Facade", "get_goHuman", 0),
    "LookMan": ("UICreatePlayerBase/Facade", "get_tglMan", 0), "LookWoman": ("UICreatePlayerBase/Facade", "get_tglWoman", 0),
    "LookRange": ("ConfRoleFaceBase", "get_offsetMouthLevel3", 0), "goTransform": ("GameObject", "get_transform", 0),
    "GetChild": ("Transform", "GetChild", 1), "FindChild": ("Transform", "Find", 1),
    "setSlider": ("Slider", "set_value", 1), "setToggle": ("Toggle", "set_isOn", 1),
})
# 외형 부위: (저장 이름, 한국어). 순서는 생성 화면의 목록 순서와 같다
LOOKS = [("hat", "모자"), ("head", "얼굴형"), ("hair", "뒷머리"), ("hairFront", "앞머리"), ("eyebrows", "눈썹"), ("eyes", "눈"),
         ("nose", "코"), ("mouth", "입"), ("body", "옷"), ("back", "등 장식"), ("mark", "얼굴 무늬")]
LOOK_Y = {"eyebrows": 4, "eyes": 5, "nose": 6, "mouth": 7}      # 높이를 조절할 수 있는 부위 -> 순서
# 이름과 인자 수가 같은 메서드가 여럿이라 인자 타입으로 고르는 것
TYPED = {
    "LuckAdd": ("UnitActionLuckAdd", ".ctor", ("Int32",)), "LuckDel": ("UnitActionLuckDel", ".ctor", ("Int32",)),
    "SetPoint": ("UnitActionSetPoint", ".ctor", ("Vector2Int",)),
    "RelationSet": ("UnitActionRelationSet", ".ctor", ("WorldUnitBase", "UnitRelationType", "Int32")),
    "item_use": ("WorldUnitData", "CostPropItem", ("String", "Int32", "Boolean")), "DelProps": ("DataProps", "DelProps", ("String", "Int32")),
    "RewardProp": ("WorldUnitData", "RewardPropItem", ("Int32", "Int32", "Boolean")),
    "GetMartial": ("RewardTool", "GetReward", ("RandomGetRewardData", "RandomSeedData")),
    "RewardItem": ("WorldUnitData", "RewardItem", ("GameItemRewardData", "Boolean")),
    "GetComponent": ("Component", "GetComponent", ("Type",)),
    "goNew": ("GameObject", ".ctor", ("String",)), "AddComponent": ("GameObject", "AddComponent", ("Type",)), "Destroy": ("Object", "Destroy", ("Object",)),
    "StartCoroutine": ("MonoBehaviour", "StartCoroutine", ("IEnumerator",)),
    "texNew": ("Texture2D", ".ctor", ("Int32", "Int32", "TextureFormat", "Boolean")), "readPixels": ("Texture2D", "ReadPixels", ("Rect", "Int32", "Int32")),
}

# 이름으로 찾을 필드
FIELDS = {
    "g": ["game"], "game": ["conf", "data", "world"],
    "WorldMgr": ["playerUnit", "_isIntoWorld"],
    "WorldUnitBase": ["data", "allLuck"], "WorldUnitData": ["unitData", "dynUnitData"],
    "DataUnit/UnitInfoData": ["propertyData", "propData", "pointX", "pointY"],
    "DataProps": ["allProps"],
    "WorldUnitLuckBase": ["luckConf", "luckData"], "DataUnit/LuckData": ["id"],
    "ConfMgr": ["data"], "ConfMgr/Data": ["itemProps", "roleCreateFeature", "localText"],
    "ConfItemPropsBase": ["_allConfList"], "ConfRoleCreateFeatureBase": ["_allConfList"],
    "ConfBaseItem": ["id"], "ConfItemPropsItem": ["name", "desc", "level"],
    "ConfRoleCreateFeatureItem": ["name", "tips", "level"],
    "ConfLocalText": ["allText"], "ConfLocalTextItem": ["kr", "ch", "en"],
    "DataMgr": ["dataGrid", "dataMap"],
}
# 없어도 연결은 되는 필드 (없으면 해당 기능만 쓸 수 없다)
OPT_FIELDS = {
    "WorldMgr": ["unit", "build", "devilDemonMgr"], "WorldUnitMgr": ["allUnit"], "DevilDemonMgr": ["potMonMgr"],
    "DataUnit/UnitInfoData": ["unitID", "relationData"],
    "DataUnit/PropertyData": ["name", "sex", "gradeID"], "DataUnit/RelationData": ["intimToPlayerUnit"],
    "DataMgr": ["dataWorld"], "DataWorld/World": ["playerLog", "godEyeData"],
    "DataWorld/World/PlayerLogData": ["upGrade"], "DataWorld/World/PlayerLogData/GradeData": ["quality", "luck"],
    "DataWorld/World/GodEyeData": ["skillsID"],
    "DataBuildSchool/SchoolData": ["money", "propertyData"],
    "DataBuildSchool/PropertyData": ["prosperousMax", "prosperous", "loyal", "medicina", "mine"],
    "WorldBuildMgr": ["allBuildInID"], "MapBuildBase": ["points"], "RandomGetRewardData": ["baseID"],
    "UnitActionRoleInvite": ["forceAgree"], "UnitActionRoleTrains": ["isForceTrains"],
    "SceneMgr": ["allScene"], "SceneMap": ["world"], "MapWorldMgr": ["playerMoveSpeed", "maxCameraScale"],
    "WorldUnitLuckBase": ["unit"], "DataUnit/LuckData": ["duration"], "UnitActionBase": ["unit"],
    "UnitActionPropMartialStudy": ["isOneStudy"], "DataGloble/Globle": ["gameSetting"], "DataGloble/GameSetting": ["unlockGameLevel"],
    "DataWorld/World/DevilDemonData": ["isDamage", "repairMonth"], "DataUnit/ArtifactSpriteData": ["sprites"],
    "DataUnit/ArtifactSpriteData/Sprite": ["intimacy"], "UICreatePlayerProperty": ["lockLuckID"],
}
# 게임 설정 표: 이름 -> (ConfMgr/Data 필드, 클래스, 이름 필드, 설명 필드, 숫자 필드들, 모드 파일의 표 이름)
TABLES = {
    "items": ("itemProps", "ConfItemProps", "name", "desc", ("level", "type", "className"), "ItemProps"),
    "lucks": ("roleCreateFeature", "ConfRoleCreateFeature", "name", "tips", ("type", "level", "group"), "RoleCreateFeature"),
    "skill": ("battleSkillAttack", "ConfBattleSkillAttack", "name", "desc", ("type", "gradeMin", "gradeMax", "basType"), "BattleSkillAttack"),
    "itype": ("itemType", "ConfItemType", "name", "uiLabel", ("type",), ""),      # 아이템 종류 이름
    "step": ("battleStepBase", "ConfBattleStepBase", "name", "desc", ("type", "gradeMin", "gradeMax", "basType"), "BattleStepBase"),
    "ability": ("battleAbilityBase", "ConfBattleAbilityBase", "name", "desc", ("type", "gradeMin", "gradeMax", "basType"), "BattleAbilityBase"),
    "potmon": ("potmonBase", "ConfPotmonBase", "name", "abilityDesc", (), "PotmonBase"),
    "godeye": ("godEyeSkills", "ConfGodEyeSkills", "name", "desc", (), "GodEyeSkills"),
    "sprite": ("artifactSprite", "ConfArtifactSprite", "name", "", (), "ArtifactSprite"),
    "fate": ("fateFeature", "ConfFateFeature", "", "", ("gradeMin", "gradeMax", "group"), "FateFeature"),
    "story": ("dramaNpc", "ConfDramaNpc", "name", "", (), "DramaNpc"),
    "addnpc": ("modNpcAddWorld", "ConfModNpcAddWorld", "name1", "name2", ("sex",), "ModNpcAddWorld"),   # 모드가 월드에 넣는 NPC (성, 이름)
    "grade": ("roleGrade", "ConfRoleGrade", "gradeName", "phaseName", ("grade", "phase"), ""),
}
for _f, _c, _a, _b, _n, _ in TABLES.values():
    OPT_FIELDS.setdefault("ConfMgr/Data", []).append(_f)
    OPT_FIELDS[_c + "Base"] = ["_allConfList"]
    OPT_FIELDS[_c + "Item"] = [x for x in (_a, _b) + _n if x]
OPT_FIELDS["ConfRoleCreateFeatureItem"] += ["weight"]
# 아이템의 경지(1 연기경 ~ 10 오도경, 0=없음)가 적힌 표: ConfMgr/Data 필드 -> (클래스, 경지 필드). 아이템 ID가 그대로 표의 ID다
REALMS = {"itemPill": ("ConfItemPill", "grade"), "itemHorse": ("ConfItemHorse", "grade"), "ringBase": ("ConfRingBase", "grade"),
          "artifactShape": ("ConfArtifactShape", "initGrade"), "itemRarityMaterials": ("ConfItemRarityMaterials", "grade"),
          "itemFate": ("ConfItemFate", "requireGrade")}
for _f, (_c, _a) in REALMS.items():
    OPT_FIELDS["ConfMgr/Data"].append(_f)
    OPT_FIELDS[_c + "Base"] = ["_allConfList"]
    OPT_FIELDS.setdefault(_c + "Item", []).append(_a)
# 설명의 수치와 아이템 효과가 적힌 표: ConfMgr/Data 필드 -> (클래스, 숫자 필드, 글자 필드)
VALUE_TABLES = {
    "battleSkillValue": ("ConfBattleSkillValue", ("colorBind",), ("key",) + tuple("value%d" % i for i in range(1, 11)) + ("valueScale",)),
    "battleValueScale": ("ConfBattleValueScale", ("group", "grade", "color", "scale"), ()),
    "roleEffect": ("ConfRoleEffect", (), ("value",)),
    "battleEffect": ("ConfBattleEffect", ("typeID",), ("value1", "value2", "value3", "duration")),
    "itemPill": ("ConfItemPill", ("effectType", "spCost", "applyCD"), ("effectValue",)),
    "itemHorse": ("ConfItemHorse", (), ("effectValue",)),
    "ringBase": ("ConfRingBase", ("capacity",), ("effectValue",)),
    "itemHobby": ("ConfItemHobby", (), ("effectValue",)),
    "itemRarityMaterials": ("ConfItemRarityMaterials", (), ("effect",)),
    "artifactShape": ("ConfArtifactShape", ("hp", "atk", "def", "crit", "critV", "guard", "guardV", "pfr", "mfr", "durable"), ()),
    "roleGrade": ("ConfRoleGrade", ("grade", "phase", "quality", "growItemNum", "materialsNum"), ("qualityName", "itemShowA", "itemShowB")),
}
for _f, (_c, _n, _s) in VALUE_TABLES.items():
    if _f not in OPT_FIELDS["ConfMgr/Data"]:
        OPT_FIELDS["ConfMgr/Data"].append(_f)
    OPT_FIELDS[_c + "Base"] = ["_allConfList"]
    OPT_FIELDS[_c + "Item"] = list(dict.fromkeys(OPT_FIELDS.get(_c + "Item", []) + list(_n + _s)))
# 게임 글자표에 이름이 없거나 너무 긴 효과의 이름
EFFECTS = {"life": "수명", "escapeCD": "도망 대기시간", "escapeLuck": "도망 시 행운", "escapeFsp": "도망 시 각력", "gradeGrowSucceed": "경지 돌파 성공률",
           "furnaceDurable": "단로 내구도", "durable": "내구도", "basArtAll": "모든 기예 자질", "pfr": "공법 내성", "mfr": "영근 내성"}
BATTLE = {"3": "atk", "4": "def", "5": "msp", "6": "hp", "7": "mp", "8": "sp"}      # 전투 효과 3001번이 바꾸는 능력치
# 전투 단약 계열(효과 번호) -> [(값 이름, 표시 이름)]. 수치가 적힌 설명이 없어 게임의 값 표에서 직접 찾는다
THROWN = {"30101": [("shwl", "위력")], "30102": [("hdz", "보호막")], "30107": [("hywl", "화염 위력")], "30108": [("drdywl", "적에게 주는 위력"), ("zjdywl", "자신이 받는 위력")]}

# 돌파 창의 표에는 없지만 그 돌파에 필요한 아이템 (게임의 안내 글 기준): (경지, 단계) -> 아이템 ID. 등선 전에 선력을 만드는 선천일기 셋과 뇌겁을 막는 신령주
BREAK_MORE = {(10, 1): (5082235, 5082245, 5082255, 7000066)}
BREAK_COUNT = {5021404: 10, 5021714: 5}      # 여러 개가 필요한 것: 혼돈의 숨결, 상품 혼돈의 숨결


class Values:
    """설명 속 자리표시(&24111_dmg&, $s_jian$)를 게임과 같은 방법으로 실제 수치와 용어로 바꾼다.
    grade: 경지(1~10), color: 품질(1~6, 0이면 품질 배율을 쓰지 않음)"""

    def __init__(self):
        self.keys, self.scale, self.terms = {}, {}, {}

    def _raw(self, key, grade, color):
        """(값 표의 행, 배율까지 적용한 원래 값). 표에 없으면 None"""
        r = self.keys.get(key)
        if not r:
            return None
        v = float(r[1][min(max(grade, 1), 10) - 1])
        if r[0] and color:
            v = v * self.scale.get((r[0], grade, color), 100) / 100
        return r, v

    @staticmethod
    def _show(v, fmt):
        """게임의 숫자 형식(f0, f2 …). 끝의 0은 뺀다"""
        n = int(fmt[1:]) if re.fullmatch(r"f\d", fmt) else 2
        q = 10 ** n
        v = (-1 if v < 0 else 1) * int(abs(v) * q + 0.5 + 1e-6) / q
        s = "%.*f" % (n, v)
        s = s.rstrip("0").rstrip(".") if "." in s else s
        return "0" if s in ("-0", "") else s

    def calc(self, exp, grade=1, color=0):
        """자리표시 하나의 값. 알 수 없으면 None"""
        try:
            got = self._raw("&" + exp, grade, color)
            if got:
                r, v = got
                m = re.fullmatch(r"x([\d.]+)\|(f\d)", r[2])
                return self._show(v * float(m[1]), m[2]) if m else self._show(v, "f2")
            if "|" not in exp:
                return None
            v, fmt = None, "f2"
            for i, p in enumerate(exp.split("|")):      # 왼쪽부터 차례로 계산: a|x b|/10000|f0
                if i and re.fullmatch(r"f\d", p):
                    fmt = p
                    continue
                op, name = (p[0], p[1:]) if i else ("", p)
                got = self._raw("&" + name, grade, color)
                x = got[1] if got else float(name)
                if not i:
                    v = x
                elif op == "x":
                    v *= x
                elif op == "/":
                    v /= x
                elif op in "+-":
                    v += x if op == "+" else -x
                else:
                    return None
            return self._show(v, fmt)
        except (ValueError, ZeroDivisionError):
            return None

    def text(self, s, grade=1, color=0):
        """설명 글의 자리표시를 모두 바꾼다. 전투 중에야 정해지는 값은 ?로 둔다"""
        if "&" in s:
            s = re.sub(r"&([^&\s]+)&", lambda m: self.calc(m[1], grade, color) or "?", s)
        if "$" in s:
            s = re.sub(r"\$(\w+)\$", lambda m: self.terms.get(m[1], m[0]), s)
        return s


OPT_FIELDS["MapBuildBase"].append("allBuildSub")
OPT_FIELDS["DataMgr"].append("dataGloble")
OPT_FIELDS.setdefault("WorldUnitDynData", []).extend(["playerView", "propGridNum"])
OPT_FIELDS.setdefault("DataUnit/UnitDataProps", []).append("_unit")
OPT_FIELDS["DataUnit/UnitInfoData"].append("artifactSpriteData")
OPT_FIELDS["DataWorld/World"] += ["gameLevel", "animaWeapons", "devilDemonData", "resurgeCount"]
OPT_FIELDS["DevilDemonMgr"] = ["devilDemonData"]
OPT_FIELDS["DevilDemonMgr/DevilDemonData"] = ["isDamage", "repairMonth"]
OPT_FIELDS["DataWorld/World/GodEyeData"] += ["isDamage", "repairMonth", "godEyeGrade"]
OPT_FIELDS["ConfItemPropsItem"] += ["drop", "sale"]
OPT_FIELDS["WorldUnitBase"] = ["allTask"]
OPT_FIELDS["DataUnit/UnitInfoData"] += ["equips", "props", "allTask", "allActionMartial", "skillLeft", "skillRight", "ultimate", "step", "abilitys"]
OPT_FIELDS.update({"DataProps/PropsData": ["soleID", "values"], "MapBuildTownStorage": ["data"], "MapBuildTownStorage/Data": ["propData"]})
OPT_FIELDS["WorldMgr"].append("soulDevourSword")
OPT_FIELDS["ConfMgr/Data"].append("soulDevourSwordEffects")
OPT_FIELDS.update({
    "SoulDevourSwordMgr": ["data"], "SoulDevourSwordMgr/Data": ["unitId", "exp", "level", "effectsUnlockProcess", "swordWakeUp", "featureExist"],
    "ConfSoulDevourSwordEffectsBase": ["_allConfList"], "ConfSoulDevourSwordEffectsItem": ["unlockType", "process"],
})
OPT_FIELDS["ConfMgr/Data"].append("roleLogLocal")       # 대사·기록 문구 표
OPT_FIELDS["ConfMgr/Data"].append("roleFace")
OPT_FIELDS["DataUnit/PropertyData"].append("modelData")
OPT_FIELDS["DataUnit/RelationData"] += ["married", "children", "childrenPrivate", "parent", "parentBack", "brother", "childrenBack", "brotherBack", "lover", "master", "student"]
OPT_FIELDS.update({
    "game": ["ui", "scene"], "UIMgr": ["allUI"], "UICreatePlayer": ["uiFacade", "playerData", "uiProperty"], "PortraitModelData": ["sex"],
    "UICreatePlayerFacade": ["manDressItems", "womanDressItems"], "UICreatePlayerFacade/FacadeItemData": ["_index", "offsetY", "values"],
})
OPT_FIELDS["game"].append("timer")
OPT_FIELDS.update({"SceneBattle": ["battleMap"], "BattleMapMgr": ["roomNode"], "BattleRoomNode": ["roomBaseItem"], "ConfDungeonRoomBaseItem": ["height"]})
OPT_FIELDS.update({"TimerMgr": ["isDestroy", "allTime", "allUntime", "allFrame"], "TimerCoroutine": ["call", "<isStop>k__BackingField", "<loop>k__BackingField"],
                   "ModelRenderTexture": ["renderTexture"]})
OPT_FIELDS.update({"ConfRoleLogLocal": ["allConfList"], "ConfRoleLogLocalItem": ["kr", "ch"]})
# battleSkillAttack.type -> (한국어, MartialType)
SKILL_KIND = {1: ("무예", 1), 2: ("영기", 1), 3: ("절기", 2), 4: ("신통", 5)}
# 친부모·친자녀·친형제(1·2·4)는 게임 함수가 기존 관계만 지우고 새로 맺지 않으므로 뺐다
RELATIONS = {"의부모": 5, "의자녀": 6, "의형제": 7, "부부": 8, "연인": 9, "사부": 10, "제자": 11}
# 인물 목록의 관계 이름과 순서: (관계 자료의 필드, 이름)
KIN = (("married", "배우자"), ("children", "자녀"), ("childrenPrivate", "자녀"), ("parent", "부모"), ("brother", "형제자매"), ("childrenBack", "의자녀"),
       ("parentBack", "의부모"), ("brotherBack", "의형제"), ("lover", "연인"), ("master", "사부"), ("student", "제자"))
# 관계 맺기를 게임이 거부하는 이유 (UnitActionRelationSet.IsCreate의 결과)
REL_WHY = {3: "이미 그 관계입니다.", 4: "부모가 이미 두 명입니다.", 5: "연인과 부부는 성별이 달라야 합니다.", 6: "의형제는 성별이 같아야 합니다.",
           7: "둘 중 한 명에게 이미 배우자가 있습니다.", 8: "먼저 연인이 되어야 부부가 될 수 있습니다."}
# 비우기로 지워도 되는 아이템: 큰 종류(type) -> 세부 종류(className). 서적·비급·단방·도보·편지·임무 물건·돌파에 쓰는 귀한 재료는 넣지 않는다
JUNK = {1: (101, 102, 103, 104, 105, 106, 107, 108, 110, 111, 112, 120, 629), 3: (301, 302, 304, 401),
        5: (501, 502, 503, 505, 507, 511, 512, 513, 518, 522, 523, 524, 525, 526, 527, 528, 533), 6: (604, 606, 634), 7: (701, 702, 703, 704, 705, 706, 707, 708, 710)}
QUEST = re.compile("퀘스트|임무|의뢰|스토리|이벤트|사건|단서|증표|신물|任务|剧情|线索|信物|事件")      # 이름이나 설명에 이런 말이 있으면 남긴다
SCHOOL = [("money", "영석"), ("medicina", "약재"), ("mine", "광재"), ("prosperous", "번영"), ("loyal", "충성")]

# 화면에 보여줄 능력치: (필드, 한국어)
ATTRS = [
    ("age", "연령(개월)"), ("life", "수명(개월)"), ("beauty", "매력"), ("reputation", "명성"),
    ("standUp", "정도 수치"), ("standDown", "마도 수치"), ("abilityPoint", "수도 점수"), ("talent", "오성"), ("luck", "행운"),
    ("mood", "기분"), ("moodMax", "기분 상한"), ("health", "건강"), ("healthMax", "건강 상한"),
    ("energy", "정력"), ("energyMax", "정력 상한"),
    ("hp", "체력"), ("hpMax", "최대 체력"), ("mp", "영력"), ("mpMax", "최대 영력"), ("sp", "집중력"), ("spMax", "최대 집중력"),
    ("attack", "공격력"), ("defense", "방어력"), ("footSpeed", "각력"), ("moveSpeed", "이동속도"),
    ("crit", "회심"), ("critValue", "치명타 배수"), ("guard", "호심"), ("guardValue", "치명타 저항 배수"),
    ("phycicalFree", "공법 내성"), ("magicFree", "영근 내성"),
    ("basisBlade", "도법"), ("basisSpear", "창법"), ("basisSword", "검법"),
    ("basisFist", "권법"), ("basisPalm", "장법"), ("basisFinger", "지법"),
    ("basisFire", "화영근"), ("basisFroze", "수영근"), ("basisThunder", "뇌영근"),
    ("basisWind", "풍영근"), ("basisEarth", "토영근"), ("basisWood", "목영근"),
    ("refineElixir", "연단"), ("refineWeapon", "연기"), ("geomancy", "풍수"),
    ("symbol", "부적"), ("herbal", "약재"), ("mine", "광재"),
]


class Engine:
    def __init__(self, process_name=PROCESS_NAME, log=None):
        self.process_name = process_name
        self.log = log or (lambda s: None)
        self.item_conf = None
        self.slots = {}
        self.lock = threading.RLock()
        self.mem = None
        self.base = self.buf = 0
        self.pe = None
        self.off, self.klass, self.minfo = {}, {}, {}
        self.installed = {}   # 이름 -> (주소, 원본 바이트)
        self.broken = {}      # 이름 -> 실패 이유
        self.flags = dict.fromkeys(FLAGS, False)
        self.hook_pos, self.slots = OFF_HOOKS, {}      # slots: 이름 -> (위치, 원본 바이트, 코드)
        self.grades, self.grade_names = {}, {}
        self.values = Values()      # 설명의 수치 (load_names에서 채움)

    # ---------------- 연결
    @property
    def attached(self):
        return self.mem is not None

    def attach(self, pid=None, min_age=20.0):
        """min_age: 게임이 켜지는 도중에 붙지 않도록 프로세스가 최소 이만큼(초) 실행된 뒤 연결"""
        with self.lock:
            if self.mem:
                return True
            pid = pid or find_pid(self.process_name)
            if not pid or process_age(pid) < min_age:
                return False
            mod = find_module(pid)
            if not mod:
                return False
            mem = Memory(pid)
            try:
                self.mem = mem
                self.base, size, path = mod
                self.pe = PEFile(path)
                self.off, self.klass, self.minfo, self.installed, self.broken = {}, {}, {}, {}, {}
                self.flags = dict.fromkeys(FLAGS, False)
                self.hook_pos, self.slots = OFF_HOOKS, {}
                self.buf = mem.alloc_near(self.base, SIZE, size)
                mem.write(self.buf, MAGIC)
                mem.write(self.buf + OFF_RATES, struct.pack("<3i", 10, 10, 20))
                self._write_stubs()
                self._resolve()
                return True
            except Exception:
                self._drop()
                raise

    def _drop(self):
        if self.pe:
            self.pe.close()
        if self.mem:
            self.mem.close()
        self.mem = self.pe = None
        self.item_conf = None
        self.installed = {}
        self.flags = dict.fromkeys(FLAGS, False)

    def check_alive(self):
        with self.lock:
            if self.mem and not self.mem.alive():
                self.log("게임이 꺼졌습니다. (종료 코드 0x%X)" % self.mem.exit_code())
                self._drop()
            return self.attached

    def detach(self):
        """후킹을 모두 원래대로 되돌리고 연결을 끊는다."""
        with self.lock:
            if not self.mem:
                return
            if self.mem.alive():
                try:
                    self.tune_map()
                except (TrainerError, KeyError):
                    pass
                for n in list(self.installed):
                    try:
                        self._unhook(n)
                    except TrainerError as e:
                        self.log("복원 실패 %s: %s" % (n, e))
            self._drop()

    def export(self, name):
        try:
            return self.base + self.pe.exports[name]
        except KeyError:
            raise TrainerError("게임에 %s 함수가 없습니다. 지원하지 않는 버전입니다." % name)

    # ---------------- 실행 스텁
    def _write_stubs(self):
        b = self.buf
        # exec(rcx=호출목록, edx=개수): 각 항목을 호출하고 결과를 out 주소에 저장
        a = Asm(b + OFF_CODE)
        a.raw("53 56 57 48 83EC 20").raw("48 89CB 89D6")        # push rbx,rsi,rdi; sub rsp,20; rbx=목록; esi=개수
        a.L("loop").raw("85F6").j(JE, "end")
        a.raw("48 8B4B08 48 8B5310 4C 8B4318 4C 8B4B20 FF13")   # rcx,rdx,r8,r9 적재 후 call [rbx]
        a.raw("48 8B7B28 48 85FF").j(JE, "next").raw("48 8907")
        a.L("next").raw("48 83C330 FFCE").j(JMP, "loop")
        a.L("end").raw("48 83C420 5F 5E 5B C3")
        code = a.done()
        self.mem.write(b + OFF_CODE, code)
        # 준비용 원격 스레드: attach -> exec -> detach
        org = b + OFF_CODE + 0x80
        a = Asm(org)
        call = lambda t: a.raw("48B8").raw(struct.pack("<Q", t).hex()).raw("FFD0")
        a.raw("53 48 83EC 20")
        call(self.export("il2cpp_domain_get"))
        a.raw("48 89C1")
        call(self.export("il2cpp_thread_attach"))
        a.raw("48 89C3")
        a.rip("48 8D0D", b + OFF_BCALLS).rip("8B15", b + OFF_BCOUNT)
        call(b + OFF_CODE)
        a.raw("48 89D9")
        call(self.export("il2cpp_thread_detach"))
        a.raw("31C0 48 83C420 5B C3")
        self.mem.write(org, a.done())
        self.boot = org

    def _pack(self, at, calls):
        return b"".join(struct.pack("<6Q", *(list(c[:5]) + [c[5] if len(c) > 5 and c[5] else at + i * CALL_SIZE]))
                        for i, c in enumerate(calls))

    def _boot_run(self, calls):
        """il2cpp 정보 조회 전용. 결과는 각 항목의 fn 자리에 돌아온다. calls: (fn,a,b,c,d)"""
        out = []
        cap = (OFF_DATA - OFF_BCALLS) // CALL_SIZE
        at = self.buf + OFF_BCALLS
        for s in range(0, len(calls), cap):
            part = [tuple(c) + (0,) * (5 - len(c)) for c in calls[s:s + cap]]
            self.mem.write(at, self._pack(at, part))
            self.mem.w_i32(self.buf + OFF_BCOUNT, len(part))
            t = _CRT(self.mem.h, None, 0, self.boot, None, 0, None)
            if not t:
                raise TrainerError("게임에 연결하지 못했습니다. 백신이 차단했는지 확인하세요. (Windows 오류 %d)" % C.get_last_error())
            r = _Wait(t, 15000)
            _Close(t)
            if r:
                raise TrainerError("게임이 응답하지 않습니다.")
            raw = self.mem.read(at, len(part) * CALL_SIZE)
            out += [struct.unpack_from("<Q", raw, i * CALL_SIZE)[0] for i in range(len(part))]
        return out

    # ---------------- 이름 해석
    def _resolve(self):
        m = self.mem
        X = self.export
        # 문자열을 원격 버퍼에 배치
        strs, pos = {}, [self.buf + OFF_DATA + 0x1000]

        def S(s):
            if s not in strs:
                d = s.encode() + b"\0"
                m.write(pos[0], d)
                strs[s] = pos[0]
                pos[0] += len(d)
            return strs[s]

        dom = self._boot_run([(X("il2cpp_domain_get"),)])[0]
        libs = ["Assembly-CSharp", "UnityEngine.CoreModule", "UnityEngine.UI"]
        asm = self._boot_run([(X("il2cpp_domain_assembly_open"), dom, S(x)) for x in libs])
        if not all(asm):
            raise TrainerError("게임이 아직 준비되지 않았습니다.")
        imgs = dict(zip(libs, self._boot_run([(X("il2cpp_assembly_get_image"), x) for x in asm])))
        img = imgs["Assembly-CSharp"]

        names = set(FIELDS) | set(OPT_FIELDS) | {"UnitCtrlPlayer", "DataGrid/Grid", "MapBuildTown", "MapBuildSchool"}
        for d in (HOOKS, METHODS, TYPED):
            names |= {v[0] for v in d.values()}
        names -= set(UNITY)
        outer = sorted({n.split("/")[0] for n in names})
        ks = self._boot_run([(X("il2cpp_class_from_name"), img, S(""), S(n)) for n in outer])
        # 게임이 이름표를 만드는 도중이면 일부가 비어 보일 수 있어 잠시 뒤 다시 조회한다
        for _ in range(10):
            lost = [i for i, k in enumerate(ks) if not k]
            if not lost:
                break
            time.sleep(0.1)
            for i, k in zip(lost, self._boot_run([(X("il2cpp_class_from_name"), img, S(""), S(outer[i])) for i in lost])):
                ks[i] = k
        self.klass = dict(zip(outer, ks))
        self.klass.update(zip(UNITY, self._boot_run([(X("il2cpp_class_from_name"), imgs[a], S(ns), S(n)) for n, (a, ns) in UNITY.items()])))
        it = self.buf + OFF_DATA
        inner = {}
        for n in sorted((x for x in names if "/" in x), key=lambda x: x.count("/")):
            o, last = n.rsplit("/", 1)
            if o not in inner:
                inner[o] = {}
                if self.klass.get(o):
                    m.w_u64(it, 0)
                    ns = [x for x in self._boot_run([(X("il2cpp_class_get_nested_types"), self.klass[o], it)] * 160) if x]
                    for k, p in zip(ns, self._boot_run([(X("il2cpp_class_get_name"), x) for x in ns])):
                        inner[o][m.cstr(p)] = k
            self.klass[n] = inner[o].get(last, 0)
        missing = [n for n, k in self.klass.items() if not k and n in FIELDS]
        if missing:
            raise TrainerError("게임 구조가 바뀌어 연결할 수 없습니다: " + ", ".join(missing))

        # 필드 오프셋
        want = [(c, f) for d in (FIELDS, OPT_FIELDS) for c, fs in d.items() for f in fs]
        want += [("DataUnit/PropertyData", a) for a, _ in ATTRS]
        want += [("DataGrid/Grid", "mapWidth"), ("DataGrid/Grid", "mapHeight")]
        want = [w for w in want if self.klass.get(w[0])]
        fi = self._boot_run([(X("il2cpp_class_get_field_from_name"), self.klass[c], S(f)) for c, f in want])
        ok = [(w, p) for w, p in zip(want, fi) if p]
        of = self._boot_run([(X("il2cpp_field_get_offset"), p) for _, p in ok])
        self.off = {w: o & 0xFFFFFFFF for (w, _), o in zip(ok, of)}
        lost = [w for w in want if w not in self.off and w[1] in FIELDS.get(w[0], ())]
        if lost:
            raise TrainerError("게임 구조가 바뀌어 연결할 수 없습니다: " + ", ".join("%s.%s" % w for w in lost))

        # 메서드 (이름 + 인자 수)
        ms = {n: v[:3] for n, v in HOOKS.items()}
        ms.update(METHODS)
        ms = {k: v for k, v in ms.items() if self.klass.get(v[0])}
        r = self._boot_run([(X("il2cpp_class_get_method_from_name"), self.klass[c], S(f), n) for c, f, n in ms.values()])
        self.minfo = {k: p for k, p in zip(ms, r) if p}
        # 이름과 인자 수가 같은 것은 인자 타입으로 구분
        for key, (c, f, types) in TYPED.items():
            k = self.klass.get(c)
            if not k:
                continue
            m.w_u64(it, 0)
            al = [x for x in self._boot_run([(X("il2cpp_class_get_methods"), k, it)] * 200) if x]
            nm = self._boot_run([(X("il2cpp_method_get_name"), x) for x in al])
            pc = self._boot_run([(X("il2cpp_method_get_param_count"), x) for x in al])
            for x, a, n in zip(al, nm, pc):
                if n & 0xFFFFFFFF != len(types) or m.cstr(a) != f:
                    continue
                ts = self._boot_run([(X("il2cpp_method_get_param"), x, i) for i in range(len(types))])
                ts = self._boot_run([(X("il2cpp_type_get_name"), t) for t in ts])
                if all(m.cstr(t).replace("+", ".").split(".")[-1] == w for t, w in zip(ts, types)):
                    self.minfo[key] = x
        m.w_u64(self.buf + OFF_KPLAYER, self.klass.get("UnitCtrlPlayer") or 1)

    def o(self, c, f):
        try:
            return self.off[(c, f)]
        except KeyError:
            raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: %s.%s" % (c, f)) from None

    # ---------------- 후킹
    def _method_addr(self, name):
        if name not in self.minfo:
            raise TrainerError("이 게임 버전에는 해당 함수가 없습니다: " + name)
        a = self.mem.u64(self.minfo[name])  # MethodInfo 첫 필드 = methodPointer
        if not self.base <= a < self.base + 0x10000000:
            raise TrainerError("함수 주소가 올바르지 않습니다: " + name)
        return a

    def _site(self, name):
        """후킹할 주소. 함수 중간을 고칠 때는 원본 DLL에서 정해진 바이트를 찾아 위치를 정한다."""
        a = self._method_addr(name)
        h = HOOKS[name]
        if len(h) < 5:
            return a
        i = self.pe.read(a - self.base, h[4][1]).find(bytes.fromhex(h[4][0]))
        if i < 0:
            raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: " + name)
        return a + i

    def _clean(self, addr):
        """현재 코드 확인. 이전 트레이너가 남긴 후킹은 되돌린다. 반환: (현재 앞 바이트들, 다른 모드의 이동 주소 또는 None)"""
        orig = self.pe.read(addr - self.base, 32)
        for _ in range(2):
            cur = self.mem.read(addr, 32)
            if cur[:16] == orig[:16]:         # 가까운 곳에 다른 후킹이 있을 수 있어 앞부분만 비교
                return orig, None
            if cur[0] != 0xE9 or cur[8:16] != orig[8:16]:
                break
            t = addr + 5 + struct.unpack_from("<i", cur, 1)[0]
            try:
                ours = self.mem.read(t & ~0xFFFF, 8) == MAGIC
            except TrainerError:
                ours = False
            if not ours:
                return cur, t             # 다른 모드의 후킹: 덮지 않고 그 앞에 이어 붙인다
            self.mem.patch_code(addr, self.mem.read(t - 8, 5))     # 후킹 본문 바로 앞에 이전 바이트를 적어 두었다
        raise TrainerError("다른 모드가 이미 이 함수를 수정하고 있어 적용하지 않았습니다.")

    def _trampoline(self, a, addr, orig):
        n = 0
        while n < 5:
            l, rip = insn_len(orig, n)
            ins = orig[n:n + l]
            if rip is None:
                a.b += ins
            else:
                t = addr + n + l + struct.unpack_from("<i", ins, rip)[0]
                a.rip(ins[:rip].hex(), t, ins[rip + 4:].hex())
            n += l
        a.rip("E9", addr + n)

    def _build(self, name, a):
        """조건에 맞으면 값을 바꾸고 'orig'(원래 코드)로 넘어가는 후킹 본문"""
        F = lambda f: self.buf + OFF_FLAGS + FLAGS.index(f)
        KP, PL = self.buf + OFF_KPLAYER, self.buf + OFF_PLAYER
        need = lambda f, l="orig": a.rip("803D", F(f), "00").j(JE, l)
        # rax가 가리키는 객체가 UnitCtrlPlayer가 아니면 label로
        is_player = lambda l: a.raw("48 85C0").j(JE, "orig").raw("48 8B00").rip("48 3B05", KP).j(JNE, l)
        if name == "update":
            a.rip("FF05", self.buf + OFF_FRAME)
            a.rip("833D", self.buf + OFF_STATE, "01").j(JNE, "orig")
            a.raw("51 48 83EC 20")     # rcx 보존 + 스택 정렬
            a.rip("48 8D0D", self.buf + OFF_CALLS).rip("8B15", self.buf + OFF_COUNT).rip("E8", self.buf + OFF_CODE)
            a.rip("C705", self.buf + OFF_STATE, "02000000")
            a.raw("48 83C420 59")
        elif name == "hp":
            a.raw("48 85D2").j(JE, "orig").raw("837A 28 00").j(JGE, "orig")   # 피해(음수)일 때만
            a.raw("48 8B41 10")
            is_player("enemy")
            need("god")
            a.raw("C742 28 00000000").j(JMP, "orig")
            a.L("enemy")
            need("onehit")
            a.raw("48 8B42 10")
            is_player("orig")
            a.raw("8B41 60 F7D8 3B42 28").j(JGE, "orig").raw("8942 28")       # 피해 = -현재 체력
        elif name in ("mp", "sp", "dp"):
            need(name)
            a.raw("85D2").j(JGE, "orig").raw("48 8B41 10")
            is_player("orig")
            a.raw("31D2")
        elif name.startswith("cd_"):
            need("cd")
            if name == "cd_prop":
                a.raw("48 8B41 10")
            else:
                a.raw("48 8B41 10 48 85C0").j(JE, "orig").raw("48 8B40 18")
            is_player("orig")
            a.raw("0F57C0 C3")
        elif name == "item":
            need("item")
            a.raw("48 8B41 10").rip("48 3B05", PL).j(JNE, "orig").raw("C3")
        elif name == "item_use":
            # 아이템 사용(UnitActionPropUse.OnCreate)이 불렀고 주인공의 가방일 때만. 판매·선물·제작에 쓰는 것은 그대로 줄어든다
            need("item")
            a.raw("4C 8B1C24 48B8").raw(struct.pack("<Q", self._method_addr("PropUseRun")).hex())
            a.raw("49 29C3 49 81FB 00180000").j(JAE, "orig")
            a.rip("48 8B05", PL).raw("48 83F8 01").j(JBE, "orig")
            a.raw("48 3B48 %02X" % self.o("WorldUnitBase", "data")).j(JNE, "orig").raw("31C0 C3")
        elif name == "time":
            need("time")
            a.rip("48 3B0D", PL).j(JNE, "orig").raw("31D2")
        elif name == "study":
            need("study")
            a.rip("48 3B0D", PL).j(JNE, "orig").raw("B0 01 C3")
        elif name == "steal":
            need("steal")
            a.rip("48 3B0D", PL).j(JNE, "orig").raw("B8 0000C842 66 0F6EC0 C3")   # 100.0f
        elif name == "steal_found":
            need("steal")
            a.rip("48 3B15", PL).j(JNE, "orig").raw("0F57C0 C3")
        elif name == "upgrade":
            need("upgrade")
            a.rip("48 3B0D", PL).j(JNE, "orig").raw("B8 64000000 C3")
        elif name == "escape":
            need("escape")
            a.raw("C741 30 01000000")               # UnitActionRoleBase.state = 성공
        elif name in ("rel_set", "rel_drill", "rel_talk"):
            need("relation")
            a.raw("49 8B46 60").rip("48 3B05", PL).j(JNE, "orig")   # 요청한 사람이 주인공일 때만
            a.raw("41 C746 30 01000000")
        elif name == "rel_ask":
            need("relation")
            a.raw("48 8B41 60").rip("48 3B05", PL).j(JNE, "orig").raw("C741 30 01000000")
        elif name in ("rel_invite", "rel_trains"):
            need("relation")
            off = self.o("UnitActionRoleInvite", "forceAgree") if name == "rel_invite" else \
                self.o("UnitActionRoleTrains", "isForceTrains")
            a.raw("C681").raw(struct.pack("<I", off).hex()).raw("01")
        elif name == "drop":
            # 전투 장면에서만: 꽝이어도 난수가 입력한 확률 안이면 원래 비중대로 하나를 뽑는다.
            # 원래 확률이 더 높은 보상은 그대로 둔다.
            need("drop")
            ro = self.buf + OFF_ROLL
            # 앞 묶음에서 바꾼 난수가 다음 묶음에 이어지지 않도록 원래 값으로 되돌린다
            a.rip("48 3925", ro).j(JNE, "fresh").rip("44 3B3D", ro + 12).j(JNE, "fresh").rip("44 8B3D", ro + 8)
            a.L("fresh")
            a.raw("31C9").rip("E8", self._method_addr("inBattle")).raw("48 85C0").j(JE, "orig")
            a.raw("48 8B8424 A0000000 48 85C0").j(JE, "orig")           # 비중 구간 목록
            a.raw("48 6348 18 85C9").j(JLE, "orig")
            a.raw("48 8B40 10 4C 8B40 20 48 8B44C8 18")                 # 첫 구간 r8, 마지막 구간 rax
            a.raw("4D 85C0").j(JE, "orig").raw("48 85C0").j(JE, "orig")
            a.raw("45 8B40 18 8B48 1C 44 29C1").j(JLE, "orig")          # ecx = 전체 비중
            a.raw("44 3B78 1C").j(JL, "orig").rip("44 3B3D", self.buf + OFF_DROP).j(JG, "orig")
            a.rip("48 8925", ro).rip("44 893D", ro + 8)
            a.raw("0F31 C1E8 05 31D2 F7F1 46 8D3C02")                   # r15d = 시작 + 난수 % 전체
            a.rip("44 893D", ro + 12)
        elif name == "luck_pool":
            # rdi = 이번 추첨용으로 복사된 후보 목록. 캐릭터 생성 화면이 불렀을 때만 켜 둔 색(빨간색·주황색)의 운명을 남긴다 (NPC 추첨은 그대로).
            # 뽑힐 수 없는 가중치 0은 뺀다. 금색(그룹 50)은 등급 숫자가 적색과 같은 6이라 빨간색과 함께 남는다.
            need("redluck", "orange")
            a.j(JMP, "go").L("orange")
            need("orangeluck")
            a.L("go")
            fo = lambda f: "%02X" % self.o("ConfRoleCreateFeatureItem", f)
            a.raw("48 8B8424 B8000000 48B9").raw(struct.pack("<Q", self._method_addr("RandomProperty")).hex())
            a.raw("48 29C8 48 3D 00080000").j(JAE, "orig")              # 되돌아갈 주소가 RandomProperty 안인가
            a.raw("4C 8B47 10 4D 85C0").j(JE, "orig").raw("44 8B4F 18 31C9 31D2")
            a.L("loop").raw("44 39C9").j(JGE, "done").raw("49 8B44C8 20 48 85C0").j(JE, "next")
            a.raw("8378" + fo("level") + "06").j(JNE, "not6")
            need("redluck", "next")
            a.j(JMP, "color").L("not6").raw("8378" + fo("level") + "05").j(JNE, "next")
            need("orangeluck", "next")
            a.L("color").raw("8378" + fo("weight") + "00").j(JLE, "next").raw("49 8944D0 20 FFC2")
            a.L("next").raw("FFC1").j(JMP, "loop")
            a.L("done").raw("85D2").j(JE, "orig").raw("8957 18")
        elif name in ("luck_pick", "luck_pick2"):
            need("luck9")
            a.raw("8B47 18 83F8 09").rip("E9", self._site(name) + 6)     # 3 대신 9와 비교하고 원래 분기로
        elif name == "luck_check":
            need("luck9")
            a.raw("83FD 03").j(JLE, "orig").raw("BD 03000000")          # 3개를 넘게 골라도 3개로 보고 통과
        elif name == "pill":
            # 부른 곳에 따라 사용하는 사람을 확인한다. 아이템 설명 화면이 부르면 주인공 기준
            need("pill")
            a.raw("4C 8B1C24")                                          # r11 = 되돌아갈 주소
            for i, (m, unit) in enumerate((("PropUseCheck", "48 8B45 10"), ("PropEquipCheck", "48 8B47 10"), ("PillCheck", "48 8B47 18"))):
                a.raw("48B8").raw(struct.pack("<Q", self._method_addr(m)).hex()).raw("4D 89DA 49 29C2 49 81FA 00100000").j(JAE, "n%d" % i)
                a.raw(unit)
                if m == "PillCheck":
                    is_player("orig")
                else:
                    a.rip("48 3B05", PL).j(JNE, "orig")
                a.j(JMP, "yes").L("n%d" % i)
            a.L("yes").raw("B0 01 C3")
        elif name == "equip":
            need("pill")
            site = self._site(name)
            a.raw("48 8B47 10").rip("48 3B05", PL).j(JNE, "orig")
            a.rip("E9", site + 8 + struct.unpack("<i", self.pe.read(site - self.base + 4, 4))[0])      # 통과했을 때 가는 곳
        elif name == "durable":
            need("durable")
            a.raw("85D2").j(JGE, "orig").raw("48 8B41 18")
            is_player("orig")
            a.raw("C3")
        elif name == "view":
            need("view")
            a.rip("8B05", self.buf + OFF_RATES + 8).raw("C3")            # 원래 값 대신 정한 칸 수
        elif name == "bag":
            # 주인공의 가방만. 원래 칸 수가 더 크면 원래대로 둔다 (소지품이 넘치지 않게)
            need("bag")
            a.raw("48 8B41 %02X" % self.o("DataUnit/UnitDataProps", "_unit")).raw("48 85C0").j(JE, "orig").rip("48 3B05", PL).j(JNE, "orig")
            for c, f in (("WorldUnitBase", "data"), ("WorldUnitData", "dynUnitData")):
                a.raw("48 8B40 %02X 48 85C0" % self.o(c, f)).j(JE, "orig")
            a.raw("48 8B80").raw(struct.pack("<I", self.o("WorldUnitDynData", "propGridNum")).hex()).raw("48 85C0").j(JE, "orig")
            a.raw("48 89C1 31D2 48 83EC28").rip("E8", self._method_addr("DynValue")).raw("48 83C428")
            a.rip("8B0D", self.buf + OFF_RATES + 12).raw("39C8 0F4CC1 C3")
        elif name == "luckinf":
            # 좋은 운명(등급 1 이상)만 매달 1씩 줄기 전에 1을 더해 둔다. 해로운 운명은 그대로 끝난다.
            need("luckinf")
            of = lambda c, f: "%02X" % self.o(c, f)
            a.raw("48 8B41" + of("WorldUnitLuckBase", "unit")).rip("48 3B05", PL).j(JNE, "orig")
            a.raw("48 8B41" + of("WorldUnitLuckBase", "luckConf") + "48 85C0").j(JE, "orig")
            a.raw("8378" + of("ConfRoleCreateFeatureItem", "level") + "00").j(JLE, "orig")
            a.raw("48 8B41" + of("WorldUnitLuckBase", "luckData") + "48 85C0").j(JE, "orig")
            a.raw("8378" + of("DataUnit/LuckData", "duration") + "00").j(JLE, "orig").raw("FF40" + of("DataUnit/LuckData", "duration"))
        elif name == "train":
            # rbx = 수련 행동, r8d = 이번에 얻는 숙련도. 게임이 최대치를 넘지 않게 잘라 준다
            a.raw("48 8B43 10").rip("48 3B05", PL).j(JNE, "orig")
            need("trainmax", "ten")
            a.raw("41 B8 FFFFFF3F").j(JMP, "orig")
            a.L("ten")
            need("train10")
            a.raw("45 85C0").j(JLE, "orig").rip("44 0FAF05", self.buf + OFF_RATES).j("0F80", "max")
            a.raw("41 81F8 FFFFFF3F").j(JLE, "orig").L("max").raw("41 B8 FFFFFF3F")      # 넘치지 않게 제한
        elif name == "studyone":
            need("studyone")
            a.raw("48 8B41 10").rip("48 3B05", PL).j(JNE, "orig")
            a.raw("C641 %02X 01" % self.o("UnitActionPropMartialStudy", "isOneStudy"))
        elif name == "study_skip":
            need("studyone")
            a.rip("E9", self._method_addr("LearnEnd"))                  # 시작하는 대신 바로 끝낸다. 화면은 게임이 닫는다
        elif name in ("perfect_lv", "perfect_val"):
            # 참오 화면이 불렀을 때만 (NPC가 스스로 하는 참오는 그대로)
            need("perfect")
            a.raw("4C 8B5C24 68 49BA").raw(struct.pack("<Q", self._method_addr("RealizeClick")).hex())
            a.raw("4D 29D3 49 81FB 00500000").j(JAE, "orig")
            if name == "perfect_lv":
                a.raw("41 B9 FFFFFF7F")                                 # 기대 단계를 최대로: 게임이 무예 단계에 맞춰 자른다
            else:
                a.raw("83C0 63 31D2 B9 64000000 F7F1 6BC0 64 31C9")     # 그 단계에서 가장 높은 값 (100 단위 올림)
        elif name == "heart":
            need("heart")
            a.rip("48 3B15", PL).j(JNE, "orig").raw("45 85C9").j(JLE, "orig")
            a.rip("44 0FAF0D", self.buf + OFF_RATES + 4).j("0F80", "max").raw("41 81F9 FFFFFF3F").j(JLE, "orig")
            a.L("max").raw("41 B9 FFFFFF3F")
        elif name == "contract":
            need("contract")
            a.raw("31C0 C3")
        elif name == "enter":
            need("enter")
            a.raw("31C0").rip("E9", self._site(name) + 14)              # 출입 검사 결과 = 통과
        elif name == "fx_floor":
            need("floorfix")
            a.raw("C3")
        elif name in ("fx_move", "fx_zoom"):
            need("floorfix")
            if name == "fx_zoom":      # "12|999|True" 만 막는다. 다른 이펙트의 카메라 연출은 그대로 둔다
                a.raw("48 85D2").j(JE, "orig").raw("837A 10 0B").j(JNE, "orig")
                a.raw("48 B8 3100 3200 7C00 3900 48 3942 14").j(JNE, "orig")
            a.raw("51 52 48 83EC 28 31C9").rip("E8", self._method_addr("inBattle")).raw("48 83C4 28 5A 59")
            for c, f in (("SceneBattle", "battleMap"), ("BattleMapMgr", "roomNode"), ("BattleRoomNode", "roomBaseItem")):
                a.raw("48 85C0").j(JE, "orig").raw("48 8B40 %02X" % self.o(c, f))
            a.raw("48 85C0").j(JE, "orig").raw("8378 %02X 32" % self.o("ConfDungeonRoomBaseItem", "height")).j(JGE, "orig")      # 높이 50칸 이상인 보스 방은 그대로
            a.raw("C3")
        elif name in ("meet_move", "meet_terr"):
            need("nomeet")
            a.raw("C3")
        elif name == "absorb":
            need("absorb")
            a.raw("B8 65000000 C3")                                     # 1~100 난수보다 항상 크게
        elif name == "godup":
            # 경지가 10단계까지라 그 위로는 올리지 않는다
            need("godup")
            a.raw("8379 %02X 0A" % self.o("DataWorld/World/GodEyeData", "godEyeGrade")).j(JGE, "orig").raw("B0 01 C3")
        elif name == "doorup":
            need("doorup")
            a.rip("E9", self._site(name) + 0x245)                       # 승급 가능(0)을 돌려주는 곳
        elif name == "seed":
            need("seed")
            a.rip("48 3B0D", PL).j(JNE, "orig").raw("BA FFFFFF3F")      # 게임이 상한에 맞춰 자른다
        elif name == "fastreal":
            # 참오 화면이 기다리는 시간만 0.02초로
            need("fastreal")
            a.raw("4C 8B1C24 48B8").raw(struct.pack("<Q", self._method_addr("RealizeClick")).hex())
            a.raw("49 29C3 49 81FB 501A0000").j(JAE, "orig").raw("B8 0AD7A33C 66 0F6ED0")
        elif name == "relicpick":
            # 새 게임의 신기 선택 화면이 물어볼 때만 열린 것으로 답한다 (난이도 선택은 그대로)
            need("relicpick")
            a.raw("4C 8B1C24 48B8").raw(struct.pack("<Q", self._method_addr("RelicList")).hex())
            a.raw("49 29C3 49 81FB 00120000").j(JAE, "orig").raw("B0 01 C3")
        elif name.startswith("lock_"):
            need("lockany")
            self._build_lock(name, a)
        else:
            raise KeyError(name)

    def _build_lock(self, name, a):
        """선천운명 여러 개 고정. 게임의 lockLuckID가 0이면 고정이 하나도 없는 것이고 추가 목록은 무시한다."""
        site, locks = self._site(name), self.buf + OFF_LOCKS
        code = self.pe.read(site - self.base, 0x380)

        def target(i):          # 원본 명령(call 또는 mov r8,[rip+x])이 가리키는 주소
            n = 5 if code[i] == 0xE8 else 7
            if n == 7 and code[i:i + 3] != b"\x4C\x8B\x05":
                raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: " + name)
            return site + i + n + struct.unpack_from("<i", code, i + n - 4)[0]

        def parse(fail):        # r8 = 문자열 -> r10d = 숫자. 모드가 추가한 운명은 ID가 음수일 수 있다
            a.raw("41 8B48 10 4D 8D48 14 45 31D2 45 31C0 66 41 8339 2D").j(JNE, "digit").raw("41 FFC0 49 83C102 FFC9")
            a.L("digit").raw("FFC9").j("0F88", "number").raw("45 0FB719 41 83EB30 41 83FB09").j("0F87", fail)
            a.raw("45 6BD20A 45 01DA 49 83C102").j(JMP, "digit")
            a.L("number").raw("45 85D2").j(JE, fail).raw("45 85C0").j(JE, "plus").raw("41 F7DA").L("plus")

        def scan(tag, test, hit, miss):     # 추가 목록 16칸을 돌며 test 뒤 조건이 맞으면 hit (r9 = 그 칸)
            a.rip("4C 8D0D", locks).raw("BA 10000000").L(tag).raw(test[0]).j(test[1], hit)
            a.raw("49 83C104 FFCA").j(JNE, tag).j(JMP, miss)

        same = ("45 3911", JE)              # cmp [r9], r10d
        if name == "lock_set":
            # rax = 누른 칸, rbp = 속성 화면, sil = 1이면 고정 / 0이면 해제
            a.raw("48 85C0").j(JE, "orig").raw("4C 8D7550 48 89C7 31D2 48 89F9").rip("E8", target(0x98))
            a.raw("49 89C0 48 85C0").j(JE, "fail")
            parse("fail")
            a.raw("40 84F6").j(JE, "unlock").raw("41 833E00").j(JNE, "add")
            a.rip("4C 8D0D", locks).raw("0F57C0 41 0F1101 41 0F114110 41 0F114120 41 0F114130 45 8916").j(JMP, "end")
            a.L("add").raw("45 3916").j(JE, "end")
            scan("s1", same, "end", "new")
            a.L("new")
            scan("s2", ("41 833900", JE), "put", "end")
            a.L("put").raw("45 8911").j(JMP, "end")
            a.L("unlock").raw("45 3916").j(JNE, "other").raw("31C0")
            scan("s3", ("41 8B01 85C0", JNE), "move", "none")       # 남은 고정 하나를 게임 값으로 옮긴다
            a.L("move").raw("41 C70100000000")
            a.L("none").raw("41 8906").j(JMP, "end")
            a.L("other")
            scan("s4", same, "drop", "end")
            a.L("drop").raw("41 C70100000000")
            a.L("end").rip("E9", site + 0x7B)                       # 자물쇠 그림을 다시 그리는 곳
            a.L("fail").raw("48 89F8")
        elif name == "lock_list":
            # rsi = 운명 표, rbx = 추첨에 먼저 넣을 목록
            a.raw("50 55 48 83EC20 31ED").L("loop").rip("4C 8D0D", locks).raw("41 8B14A9 85D2").j(JE, "next")
            a.raw("45 31C0 48 89F1").rip("E8", target(9)).raw("48 85C0").j(JE, "next")
            a.rip("4C 8B05", target(0x17)).raw("48 89C2 48 89D9").rip("E8", target(0x24))
            a.L("next").raw("FFC5 83FD10").j(JL, "loop").raw("48 83C420 5D 58")
        elif name == "lock_make":
            # rcx = 속성 화면, r15 = 만들 운명. 게임은 고정된 운명의 칸이 화면에 남아 있다고 보고 건너뛴다.
            # 트레이너로 지정한 운명은 칸이 없을 수 있으므로, 같은 이름의 칸이 실제로 있을 때만 건너뛴다.
            a.raw("8379 50 00").j(JE, "orig").raw("45 8B5710 44 3B5150").j(JE, "hit")
            scan("s", same, "hit", "orig")
            a.L("hit").raw("48 83EC30 48 894C2420 49 8D4F10 31D2").rip("E8", target(0x103))          # ID를 문자열로
            a.raw("48 89442428 48 8B4C2420 31D2").rip("E8", target(0x26)).raw("48 85C0").j(JE, "make")   # 운명 칸들의 부모
            a.raw("48 89C1 31D2").rip("E8", target(0x39)).raw("48 85C0").j(JE, "make")                 # transform
            a.raw("48 89C1 48 8B542428 45 31C0").rip("E8", target(0x35D))                              # Find(이름)
            a.L("make").raw("48 8B4C2420 48 83C430 48 85C0 0F94C0 84C0").rip("E9", site + 7)          # 있으면 '같다'
        elif name == "lock_keep":
            # rdi = 속성 화면, ebp = 지정 인물 전용 운명(천령검의 등). 게임은 그 인물의 외형을 고르지 않으면 이 칸을 지운다.
            # 고정한 운명이면 지우지 않고 다음 운명으로 넘어간다. 원래 코드가 쓸 rax, rcx는 건드리지 않는다.
            a.raw("837F 50 00").j(JE, "orig").raw("41 89EA 44 3B5750").j(JE, "hit")
            scan("s", same, "hit", "orig")
            a.L("hit").rip("E9", site + 0xCA)
        elif name == "lock_new":
            # 새로 만든 칸의 자물쇠 그림: 추가 목록에 있으면 고정된 것으로 본다
            a.raw("8379 50 00").j(JE, "orig").raw("45 8B5710")
            scan("s", same, "hit", "orig")
            a.L("hit").raw("45 39D2").rip("E9", site + 7)
        else:
            # 고정된 ID 문자열이 "0"이면 고정 없음. 칸 이름이 추가 목록에 있으면 두 문자열을 같은 것으로 만든다
            lock_rbp = name in ("lock_icon", "lock_mark")
            get, put = {"lock_click": ("4C 8BC3", "48 89D8"), "lock_roll": ("4C 8BC3", "48 89D8"), "lock_clear": ("4C 8BC6", "48 89F0"),
                        "lock_anim": ("4D 8BC6", "4C 89F0")}.get(name, ("4C 8BC0", "48 89C5"))
            a.raw("48 8BD5" if lock_rbp else "48 8BD0").raw(get)
            a.raw("48 85D2").j(JE, "orig").raw("4D 85C0").j(JE, "orig").raw("66 837A1430").j(JE, "orig")
            parse("orig")
            scan("s", same, "hit", "orig")
            a.L("hit").raw(put)

    def _hook(self, name):
        if name in self.installed:
            return
        addr = self._method_addr(name) if name == "update" else self._site(name)
        orig, chain = self._clean(addr)

        def make(at):
            a = Asm(at)
            self._build(name, a)
            a.L("orig")
            if chain:
                a.rip("E9", chain)
            else:
                self._trampoline(a, addr, orig)
            return a.done()

        old = self.slots.get(name)      # 전에 켰을 때와 코드가 같으면 그 자리를 다시 쓴다
        if old and old[1:] == (orig[:5], make(old[0])):
            self.mem.patch_code(addr, struct.pack("<Bi", 0xE9, old[0] - addr - 5))
            self.installed[name] = (addr, orig[:5])
            return
        at = self.buf + self.hook_pos + 16
        code = make(at)
        if self.hook_pos + 16 + len(code) > OFF_CALLS:
            self.hook_pos = OFF_HOOKS  # 도달하지 않는 방어 코드
            raise TrainerError("후킹 공간이 부족합니다. 트레이너를 다시 실행하세요.")
        self.mem.write(at - 8, orig[:5])
        self.mem.write(at, code)
        self.hook_pos += 16 + ((len(code) + 15) & ~15)
        self.mem.patch_code(addr, struct.pack("<Bi", 0xE9, at - addr - 5))
        self.installed[name] = (addr, orig[:5])
        self.slots[name] = (at, orig[:5], code)

    def _unhook(self, name):
        addr, orig = self.installed[name]
        # 그 사이 다른 모드가 다시 수정했다면 건드리지 않는다 (우리 플래그는 이미 꺼져 있어 원래대로 동작)
        cur = self.mem.read(addr, 5)
        t = addr + 5 + struct.unpack_from("<i", cur, 1)[0]
        if cur[0] == 0xE9 and self.buf <= t < self.buf + SIZE:
            self.mem.patch_code(addr, orig)
        del self.installed[name]

    def set_flag(self, flag, on):
        """기능 켜기/끄기. 관련 후킹은 필요할 때만 설치된다."""
        with self.lock:
            if not self.mem:
                raise TrainerError("게임이 연결되지 않았습니다.")
            if on:
                self.refresh_player()
                if flag == "lockany" and not self.flags[flag]:
                    self.mem.write(self.buf + OFF_LOCKS, bytes(64))
                self.mem.write(self.buf + OFF_FLAGS + FLAGS.index(flag), b"\1")
                try:
                    for n, h in HOOKS.items():
                        if flag in h[3]:
                            self._hook(n)
                except TrainerError:
                    self.flags[flag] = True
                    self.set_flag(flag, False)
                    raise
            else:
                self.mem.write(self.buf + OFF_FLAGS + FLAGS.index(flag), b"\0")
            self.flags[flag] = on
            if not on:
                for n, h in HOOKS.items():
                    if n in self.installed and not any(self.flags[f] for f in h[3]):
                        self._unhook(n)

    def set_rates(self, train, heart, view=20, bag=0):
        """빠른 수련과 도심 견고의 배수, 탐색 범위(칸), 가방 크기(칸)"""
        with self.lock:
            if self.mem:
                self.mem.write(self.buf + OFF_RATES, struct.pack("<4i", train, heart, view, bag))

    def player_view(self):
        """탐색 범위: (기본값, 운명 등의 효과를 더한 값). 게임이 계산한 값을 읽기만 한다"""
        with self.lock:
            d = self._p(self._p(self._need_player(), "WorldUnitBase", "data"), "WorldUnitData", "dynUnitData")
            v = self._p(d, "WorldUnitDynData", "playerView")
            out = []
            for name in ("DynBase", "DynValue"):
                box, h = self._invoke(name, v, pin=True)
                try:
                    out.append(self.mem.i32(box + 0x10))
                finally:
                    self._free([h])
            return tuple(out)

    def set_drop_rate(self, percent):
        """드랍 확률(0~100%). 100이면 항상"""
        with self.lock:
            if self.mem:
                self.mem.w_i32(self.buf + OFF_DROP, 0x7FFFFFFF if percent >= 100 else int(round(percent * 100)))

    # ---------------- 메인 스레드 호출
    def _run_main(self, calls, timeout=5.0):
        if len(calls) * CALL_SIZE > OFF_BCALLS - OFF_CALLS:
            raise TrainerError("한 번에 처리할 양이 너무 많습니다.")
        self._hook("update")
        at = self.buf + OFF_CALLS
        st = self.buf + OFF_STATE
        if self.mem.i32(st) == 1:
            raise TrainerError("이전 작업이 아직 끝나지 않았습니다. 게임 창을 활성화한 뒤 다시 시도하세요.")
        self.mem.write(at, self._pack(at, calls))
        self.mem.w_i32(self.buf + OFF_COUNT, len(calls))
        self.mem.w_i32(st, 1)
        end = time.time() + timeout
        while self.mem.i32(st) != 2:
            if time.time() > end:
                self.mem.w_i32(st, 0)
                raise TrainerError("게임이 응답하지 않습니다. 게임이 멈춰 있거나 최소화되어 있는지 확인하세요.")
            time.sleep(0.005)
        self.mem.w_i32(st, 0)
        raw = self.mem.read(at, len(calls) * CALL_SIZE)
        return [struct.unpack_from("<Q", raw, i * CALL_SIZE)[0] for i in range(len(calls))]

    def _invoke(self, method, obj, params=(), pin=False):
        """il2cpp_runtime_invoke 사용 (게임 쪽 예외가 나도 게임이 죽지 않음).

        params 항목: ("i",정수) ("f",실수) ("b",참거짓) ("v2",(x,y)) ("o",객체주소)
        pin=True: 결과 객체가 정리되지 않도록 고정하고 (객체, 핸들)을 돌려준다
        """
        if method not in self.minfo:
            raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: " + method)
        X = self.export
        d = self.buf + OFF_DATA + 0x100
        arr, vals, exc = d, d + 0x100, d + 0x200
        self.mem.write(d, b"\0" * 0x300)
        slots = []
        for i, p in enumerate(params):
            v = vals + i * 16
            if p[0] == "i":
                self.mem.w_i32(v, p[1])
            elif p[0] == "f":
                self.mem.write(v, struct.pack("<f", p[1]))
            elif p[0] == "b":
                self.mem.write(v, b"\1" if p[1] else b"\0")
            elif p[0] == "v2":
                self.mem.write(v, struct.pack("<ii", *p[1]))
            elif p[0] == "o":
                v = p[1]
            slots.append(v)
        self.mem.write(arr, struct.pack("<%dQ" % (len(slots) or 1), *(slots or [0])))
        call = (X("il2cpp_runtime_invoke"), self.minfo[method], obj, arr, exc)
        if pin:
            res = self._pin([call])[0]
        else:
            res = self._run_main([call + (0,)])[0]
        e = self.mem.u64(exc)
        if e:
            if pin:
                self._free([res[1]])
            raise TrainerError("게임이 요청을 거부했습니다. (%s)" % self.mem.cstr(self.mem.u64(self.mem.u64(e) + 0x10)))
        return res

    def _pin(self, makes):
        """객체를 돌려주는 호출들을 실행하고 같은 프레임에 고정한다. 반환: [(객체, 핸들)]"""
        at = self.buf + OFF_CALLS
        calls = []
        for i, c in enumerate(makes):
            calls += [tuple(c) + (0,) * (5 - len(c)) + (at + (2 * i + 1) * CALL_SIZE + 8,),
                      (self.export("il2cpp_gchandle_new"), 0, 1, 0, 0, 0)]
        r = self._run_main(calls)
        return [(self.mem.u64(at + (2 * i + 1) * CALL_SIZE + 8), r[2 * i + 1] & 0xFFFFFFFF) for i in range(len(makes))]

    def _free(self, handles):
        if handles:
            self._run_main([(self.export("il2cpp_gchandle_free"), h, 0, 0, 0, 0) for h in handles])

    @contextlib.contextmanager
    def _objs(self, *specs):
        """게임 객체를 만들어 쓰는 동안 고정한다. ("obj", 클래스) 또는 ("str", 문자열)"""
        makes, pos = [], self.buf + OFF_DATA + 0x400
        for kind, v in specs:
            if kind == "str":
                b = v.encode() + b"\0"
                if len(b) > 0x400:
                    raise TrainerError("문자열이 너무 깁니다.")
                self.mem.write(pos, b)
                makes.append((self.export("il2cpp_string_new"), pos))
                pos += len(b)
            else:
                if not self.klass.get(v):
                    raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: " + v)
                makes.append((self.export("il2cpp_object_new"), self.klass[v]))
        r = self._pin(makes)
        try:
            yield [x[0] for x in r]
        finally:
            self._free([x[1] for x in r])

    def _action(self, unit, cname, ctor, params, why=()):
        """게임 행동 객체를 만들어 해당 인물에게 실행한다."""
        with self._objs(("obj", cname)) as (a,):
            self._invoke(ctor, a, params)
            self._check_action(self._invoke("CreateAction", unit, [("o", a), ("b", False)]), why)

    # ---------------- 게임 데이터 접근
    def _game(self):
        st = self.mem.u64(self.klass["g"] + 0xB8)
        return self.mem.u64(st + self.o("g", "game"))

    def _p(self, obj, c, f):
        return self.mem.u64(obj + self.o(c, f)) if obj else 0

    def player(self):
        """세이브를 불러온 상태면 주인공 객체, 아니면 0"""
        try:
            w = self._p(self._game(), "game", "world")
            if not w or not self.mem.u8(w + self.o("WorldMgr", "_isIntoWorld")):
                return 0
            return self._p(w, "WorldMgr", "playerUnit")
        except TrainerError:
            return 0

    def refresh_player(self):
        with self.lock:
            p = self.player() if self.mem else 0
            if self.mem:
                self.mem.w_u64(self.buf + OFF_PLAYER, p or 1)
            return p

    def _need_player(self):
        if not self.mem:
            raise TrainerError("게임이 연결되지 않았습니다.")
        p = self.refresh_player()
        if not p:
            raise TrainerError("세이브를 먼저 불러와 주세요.")
        return p

    def _info(self, p):
        return self._p(self._p(p, "WorldUnitBase", "data"), "WorldUnitData", "unitData")

    def _person(self, uid):
        """uid가 비어 있으면 주인공"""
        p = self._need_player()
        return self._npc(uid) if uid else p

    def read_attrs(self, uid=""):
        with self.lock:
            pr = self._p(self._info(self._person(uid)), "DataUnit/UnitInfoData", "propertyData")
            return {a: self.mem.i32(pr + self.off[("DataUnit/PropertyData", a)])
                    for a, _ in ATTRS if ("DataUnit/PropertyData", a) in self.off}

    def write_attr(self, name, v, uid=""):
        with self.lock:
            pr = self._p(self._info(self._person(uid)), "DataUnit/UnitInfoData", "propertyData")
            self.mem.w_i32(pr + self.off[("DataUnit/PropertyData", name)], v)

    def fill(self, pairs):
        """현재값을 최대값까지 채운다 (줄어든 경우에만)"""
        with self.lock:
            pr = self._p(self._info(self._need_player()), "DataUnit/UnitInfoData", "propertyData")
            for cur, mx in pairs:
                a, b = (self.off[("DataUnit/PropertyData", x)] for x in (cur, mx))
                v = self.mem.i32(pr + b)
                if self.mem.i32(pr + a) < v:
                    self.mem.w_i32(pr + a, v)

    # ---------------- 동작
    def add_item(self, item_id, count, uid=""):
        """uid: 받을 NPC의 고유 ID. 비우면 주인공"""
        with self.lock:
            to = self._person(uid)
            c = self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "itemProps")
            if not any(self.mem.i32(x + self.o("ConfBaseItem", "id")) == item_id for x in self._list(self._p(c, "ConfItemPropsBase", "_allConfList"))):
                raise TrainerError("게임에 없는 아이템 번호입니다: %d" % item_id)      # 게임은 확인하지 않고 깨진 아이템을 넣는다
            # AddProps를 직접 부르면 고유번호 문자열이 없어 게임이 거부하므로, 게임이 보상을 줄 때 쓰는 함수를 쓴다
            self._invoke("RewardProp", self._p(to, "WorldUnitBase", "data"), [("i", item_id), ("i", count), ("b", False)])

    def add_items(self, pairs, uid=""):
        """여러 아이템을 차례로 넣는다. pairs: [(ID, 개수)]. 하나라도 게임에 없으면 아무것도 넣지 않는다"""
        with self.lock:
            to = self._person(uid)
            c = self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "itemProps")
            have = {self.mem.i32(x + self.o("ConfBaseItem", "id")) for x in self._list(self._p(c, "ConfItemPropsBase", "_allConfList")) if x}
            for i, _ in pairs:
                if i not in have:
                    raise TrainerError("게임에 없는 아이템 번호입니다: %d" % i)
            for k, (i, n) in enumerate(pairs):
                try:
                    self._invoke("RewardProp", self._p(to, "WorldUnitBase", "data"), [("i", i), ("i", n), ("b", False)])
                except TrainerError as e:
                    raise TrainerError("%d가지 중 %d가지만 넣고 멈췄습니다. %s" % (len(pairs), k, e))

    def add_money(self, count):
        with self.lock:
            self._invoke("Money", self._p(self._need_player(), "WorldUnitBase", "data"), [("i", count)])

    def _fate_lines(self):
        """역천개명의 계열과 단계: {운명 ID: (계열, 단계 순서)}. 계열이 0이면 단계가 없다. 게임도 표에 적힌 순서로 위아래를 가린다"""
        c = self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "fateFeature")
        g = self.o("ConfFateFeatureItem", "group")
        rows = self._list(self._p(c, "ConfFateFeatureBase", "_allConfList"))
        return {self.mem.i32(x + self.o("ConfBaseItem", "id")): (self.mem.i32(x + g), n) for n, x in enumerate(rows) if x}

    def add_luck(self, luck_id, uid=""):
        """역천개명이면 같은 계열의 하위 단계를 지워 가장 높은 단계만 남긴다. 반환: 지운 운명 ID들

        게임도 상위를 넣을 때 하위를 지우지만 하나만 지우고, 상위가 있는데 하위를 넣는 것은 막지 않는다."""
        with self.lock:
            low, held = [], []
            lines = self._fate_lines()
            group, at = lines.get(luck_id, (0, 0))
            if group:
                held = self.lucks(uid)
                same = [i for i in held if lines.get(i, (0, 0))[0] == group]
                if any(lines[i][1] > at for i in same):
                    raise TrainerError("같은 계열의 상위 역천개명을 이미 가지고 있습니다. 하위 단계로 바꾸려면 상위를 먼저 삭제해 주세요.")
                low = [i for i in same if lines[i][1] < at]
            if not (low and luck_id in held):      # 이미 가진 상위를 다시 넣으면 남아 있던 하위만 정리한다
                self._action(self._person(uid), "UnitActionLuckAdd", "LuckAdd", [("i", luck_id)])
            if low:
                left = self.lucks(uid)
                for i in low:
                    if i in left:
                        self.del_luck(i, uid)
            return low

    def del_luck(self, luck_id, uid=""):
        with self.lock:
            self._action(self._person(uid), "UnitActionLuckDel", "LuckDel", [("i", luck_id)])

    def _check_action(self, boxed, why=()):
        code = self.mem.i32(boxed + 0x10) if boxed else 0
        if code in why:
            raise TrainerError(why[code])
        if code:
            raise TrainerError("게임이 요청을 거부했습니다. (코드 %d, 이미 있거나 조건이 맞지 않음)" % code)

    def open_map(self):
        with self.lock:
            p = self._need_player()
            info = self._info(p)
            data = self._p(self._game(), "game", "data")
            # DataBase`1<T>.data 는 customName 다음(0x18)에 있다
            mp = self.mem.u64(self._p(data, "DataMgr", "dataMap") + 0x18)
            gr = self.mem.u64(self._p(data, "DataMgr", "dataGrid") + 0x18)
            if self.mem.u64(mp) != self.klass["DataMap/Map"] or self.mem.u64(gr) != self.klass["DataGrid/Grid"]:
                raise TrainerError("지도 데이터를 찾지 못했습니다.")
            w = self.mem.i32(gr + self.o("DataGrid/Grid", "mapWidth"))
            h = self.mem.i32(gr + self.o("DataGrid/Grid", "mapHeight"))
            if not (0 < w <= 2000 and 0 < h <= 2000):
                raise TrainerError("지도 크기가 올바르지 않습니다.")
            pt = (w // 2, h // 2)
            self._invoke("OpenMask", mp, [("v2", pt), ("i", max(w, h) // 2 + 1), ("b", False)])

    def get_time_scale(self):
        with self.lock:
            r = self._invoke("getTimeScale", 0)
            return struct.unpack("<f", self.mem.read(r + 0x10, 4))[0]

    def set_time_scale(self, v):
        """게임이 일시정지(0) 중이면 건드리지 않는다"""
        with self.lock:
            cur = self.get_time_scale()
            if cur > 0.001 and abs(cur - v) > 0.001:
                self._invoke("setTimeScale", 0, [("f", v)])

    # ---------------- 무예·이동·관계·종문·호요
    def _bag(self, unit):
        return [x for x in self._list(self._p(self._p(self._info(unit), "DataUnit/UnitInfoData", "propData"), "DataProps", "allProps")) if x]

    def _worn(self, unit):
        """장착한 무예의 고유 ID: (심법을 뺀 나머지, 심법 칸 차례대로). 빈 칸은 빈 글자"""
        i, U, m = self._info(unit), "DataUnit/UnitInfoData", self.mem
        text = lambda v: m.string(v) if v else ""
        arr = self._p(i, U, "abilitys")
        n = min(max(m.i32(arr + 0x18), 0), 32) if arr else 0
        return [text(self._p(i, U, f)) for f in ("skillLeft", "skillRight", "ultimate", "step")], [text(m.u64(arr + 0x20 + 8 * k)) for k in range(n)]

    def add_martial(self, martial_type, base_id, grade, level, uid="", learn=False):
        """비급을 가방에 넣는다. 게임의 보상 생성 함수를 써서 부가 효과도 정상적으로 붙는다. learn: 받은 NPC가 바로 배우고 장착한다.

        반환: 배웠지만 장착하지 못했으면 그 이유, 아니면 빈 글자"""
        with self.lock:
            p = self._person(uid)
            had = set(self._bag(p)) if uid and learn else ()
            with self._objs(("obj", "RandomGetRewardData")) as (r,):
                self._invoke("MartialArg", r, [("i", martial_type), ("i", level), ("i", grade)])
                self.mem.w_i32(r + self.o("RandomGetRewardData", "baseID"), base_id)
                obj, h = self._invoke("GetMartial", 0, [("o", r), ("o", 0)], pin=True)
                try:
                    if not obj:
                        raise TrainerError("게임이 비급을 만들지 못했습니다. 경지나 품질을 바꿔 보세요.")
                    self._invoke("RewardItem", self._p(p, "WorldUnitBase", "data"), [("o", obj), ("b", False)])
                finally:
                    self._free([h])
            if uid and learn:
                new = [x for x in self._bag(p) if x not in had]
                if len(new) != 1:
                    raise TrainerError("비급은 건넸지만 어느 것인지 찾지 못해 배우게 하지 못했습니다.")
                sole = self.mem.string(self._p(new[0], "DataProps/PropsData", "soleID"))
                try:
                    self._invoke("StudyEquip", 0, [("o", p), ("o", new[0])])
                except TrainerError as e:
                    if "응답하지" in str(e):
                        raise
                got = next((v for k, v in self._dict(self._p(self._info(p), "DataUnit/UnitInfoData", "allActionMartial")) if self.mem.string(k) == sole), 0)
                if not got:
                    raise TrainerError("비급은 가방에 넣었지만 배우지 못했습니다. NPC의 경지보다 높은 비급일 수 있습니다.")
                rest, abil = self._worn(p)
                if sole in rest + abil:
                    return ""
                if martial_type != 4:
                    return "게임이 장착을 허락하지 않음"
                if "" not in abil:
                    return "심법 칸이 가득 참"
                # 게임 함수는 같은 종류의 심법이 없으면 첫 칸만 쓰려 해서, 첫 칸이 차 있으면 직접 빈 칸에 장착한다
                try:
                    self._action(p, "UnitActionMartialEquip", "MartialEquip", [("o", got), ("i", abil.index(""))],
                                 {0x3D: "심법 점수가 모자람", 0x3F: "같은 종류의 심법을 이미 장착함", 10: "높은 경지 무예의 장착 한도를 넘음"})
                except TrainerError as e:
                    if "응답하지" in str(e):
                        raise
                    return str(e)
                return "" if sole in self._worn(p)[1] else "게임이 장착을 허락하지 않음"
            return ""

    def position(self):
        with self.lock:
            i = self._info(self._need_player())
            return tuple(self.mem.i32(i + self.o("DataUnit/UnitInfoData", f)) for f in ("pointX", "pointY"))

    def teleport(self, x, y):
        with self.lock:
            p = self._need_player()
            gr = self.mem.u64(self._p(self._p(self._game(), "game", "data"), "DataMgr", "dataGrid") + 0x18)
            w, h = (self.mem.i32(gr + self.o("DataGrid/Grid", f)) for f in ("mapWidth", "mapHeight"))
            if not (0 <= x < w and 0 <= y < h):
                raise TrainerError("지도 밖 좌표입니다. (0~%d, 0~%d)" % (w - 1, h - 1))
            self._action(p, "UnitActionSetPoint", "SetPoint", [("v2", (x, y))])

    def _uid(self, unit):
        return self._p(self._info(unit), "DataUnit/UnitInfoData", "unitID")

    def _npc(self, uid):
        """목록을 읽은 뒤 죽거나 사라졌을 수 있으므로 매번 다시 찾는다."""
        for k, v in self._dict(self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "unit"), "WorldUnitMgr", "allUnit")):
            if self.mem.string(k) == uid:
                return v
        raise TrainerError("해당 NPC를 찾을 수 없습니다. 목록을 새로고침해 주세요.")

    def set_intim(self, uid, value):
        """서로에 대한 친밀도를 지정"""
        with self.lock:
            p, n = self._need_player(), self._npc(uid)
            for a, b in ((n, p), (p, n)):
                self._invoke("SetIntim", self._p(self._info(a), "DataUnit/UnitInfoData", "relationData"),
                             [("o", self._uid(b)), ("f", float(value))])

    def set_relation(self, uid, kind):
        with self.lock:
            p, n = self._need_player(), self._npc(uid)
            go = lambda k: self._action(p, "UnitActionRelationSet", "RelationSet", [("o", n), ("i", k), ("i", 0)], REL_WHY)
            try:
                go(kind)
            except TrainerError as e:
                if kind != 8 or str(e) != REL_WHY[8]:
                    raise
                go(9)      # 게임은 연인만 부부가 될 수 있게 하므로 연인을 먼저 맺는다
                go(8)

    def npc_point(self, uid):
        with self.lock:
            i = self._info(self._npc(uid))
            return tuple(self.mem.i32(i + self.o("DataUnit/UnitInfoData", f)) for f in ("pointX", "pointY"))

    def _school(self):
        s = self._invoke("getSchool", self._p(self._need_player(), "WorldUnitBase", "data"))
        d = self._invoke("getSchoolData", s) if s else 0
        if not d:
            raise TrainerError("소속된 종문이 없습니다.")
        return d, self._p(d, "DataBuildSchool/SchoolData", "propertyData")

    def school(self):
        with self.lock:
            d, pr = self._school()
            r = {f: self.mem.i32(pr + self.o("DataBuildSchool/PropertyData", f)) for f, _ in SCHOOL[1:]}
            r["money"] = struct.unpack("<q", self.mem.read(d + self.o("DataBuildSchool/SchoolData", "money"), 8))[0]
            return r

    def set_school(self, values):
        with self.lock:
            d, pr = self._school()
            for f, v in values.items():
                if f == "money":
                    self.mem.write(d + self.o("DataBuildSchool/SchoolData", "money"), struct.pack("<q", v))
                else:
                    if f == "prosperous":
                        v = min(v, self.mem.i32(pr + self.o("DataBuildSchool/PropertyData", "prosperousMax")))
                    self.mem.w_i32(pr + self.o("DataBuildSchool/PropertyData", f), v)

    def _world_data(self):
        return self.mem.u64(self._p(self._p(self._game(), "game", "data"), "DataMgr", "dataWorld") + 0x18)

    def player_grade(self):
        """주인공 경지 단계 (1=연기 …)"""
        return self.person_grade("")

    def person_grade(self, uid):
        with self.lock:
            pr = self._p(self._info(self._person(uid)), "DataUnit/UnitInfoData", "propertyData")
            return self.grades.get(self.mem.i32(pr + self.o("DataUnit/PropertyData", "gradeID")), (1, ""))[0]

    def add_potmon(self, pid):
        with self.lock:
            self._need_player()
            mg = self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "devilDemonMgr"), "DevilDemonMgr", "potMonMgr")
            if not mg:
                raise TrainerError("이 세이브에서는 아직 호요를 쓸 수 없습니다.")
            if not self._invoke("AddPotMon", mg, [("i", pid), ("i", self.player_grade()), ("b", True)]):
                raise TrainerError("게임이 호요를 추가하지 않았습니다.")

    def _script(self, text):
        """게임 자체 스크립트 명령 실행"""
        with self._objs(("str", text), ("obj", "DramaFunctionData")) as (s, d):
            self._invoke("ScriptData", d)
            self._invoke("Script", 0, [("o", s), ("o", d)])

    def _god_eye_ids(self):
        g = self._p(self._world_data(), "DataWorld/World", "godEyeData")
        l = self._p(g, "DataWorld/World/GodEyeData", "skillsID") if g else 0
        n = self.mem.i32(l + 0x18) if l else 0
        return struct.unpack("<%di" % n, self.mem.read(self.mem.u64(l + 0x10) + 0x20, n * 4)) if 0 < n < 1000 else ()

    def add_god_eye(self, sid):
        with self.lock:
            self._need_player()
            if sid in self._god_eye_ids():
                raise TrainerError("이미 가지고 있는 호천안 기술입니다.")
            self._script("addGodEyeSkill_%d_0" % sid)
            if sid not in self._god_eye_ids():
                raise TrainerError("게임이 호천안 기술을 추가하지 않았습니다. 호천안이 열려 있는지 확인하세요.")

    def add_sprite(self, sid):
        with self.lock:
            self._need_player()
            self._script("getSprite_%d" % sid)

    def fates(self):
        """경지별로 고른 역천개명: [(경지, 운명 ID, 기록 객체)]"""
        with self.lock:
            self._need_player()
            d = self._p(self._p(self._world_data(), "DataWorld/World", "playerLog"), "DataWorld/World/PlayerLogData", "upGrade")
            f = self.o("DataWorld/World/PlayerLogData/GradeData", "luck")
            out = [(k & 0xFFFFFFFF, self.mem.i32(v + f), v) for k, v in self._dict(d)] if d else []
            return sorted(x for x in out if x[1])

    def swap_fate(self, grade, new):
        """해당 경지의 역천개명을 새것으로 바꾼다. 추가에 실패하면 원래 것을 되돌린다."""
        with self.lock:
            cur = next((x for x in self.fates() if x[0] == grade), None)
            if not cur:
                raise TrainerError("해당 경지의 역천개명 기록이 없습니다.")
            held = self.lucks()
            if new in held:
                raise TrainerError("이미 가지고 있는 역천개명입니다.")
            if cur[1] in held:
                self.del_luck(cur[1])
            try:
                self.add_luck(new)
            except TrainerError:
                if cur[1] in held:
                    self.add_luck(cur[1])
                raise
            self.mem.w_i32(cur[2] + self.o("DataWorld/World/PlayerLogData/GradeData", "luck"), new)

    # ---------------- 목록 (메모리 읽기만 사용)
    def _list(self, lst):
        """List<T>: _items=0x10, _size=0x18"""
        n = self.mem.i32(lst + 0x18)
        if not 0 < n < 500000:
            return []
        arr = self.mem.u64(lst + 0x10)
        return list(struct.unpack("<%dQ" % n, self.mem.read(arr + 0x20, n * 8)))

    def _dict(self, d):
        """Dictionary<K,V>: _entries=0x18, _count=0x20, 항목 = hash, next, key, value. 키는 8바이트로 읽는다."""
        ent, cnt = self.mem.u64(d + 0x18), self.mem.i32(d + 0x20)
        if not ent or not 0 < cnt < 2000000:
            return []
        raw = self.mem.read(ent + 0x20, cnt * 24)
        return [(k, v) for h, _, k, v in struct.iter_unpack("<iiQQ", raw) if h >= 0 and v]

    def lucks(self, uid=""):
        with self.lock:
            p = self._person(uid)
            out = []
            for l in self._list(self._p(p, "WorldUnitBase", "allLuck")):
                try:
                    out.append(self.mem.i32(self._p(l, "WorldUnitLuckBase", "luckData") + self.o("DataUnit/LuckData", "id")))
                except TrainerError:
                    pass
            return out

    def _kin(self):
        """주인공과 관계가 있는 인물: {고유 ID: (KIN 순서, 관계 이름)}. 관계가 여럿이면 앞의 것"""
        rel, out, m = self._p(self._info(self._need_player()), "DataUnit/UnitInfoData", "relationData"), {}, self.mem
        for i, (f, name) in enumerate(KIN):
            v = m.u64(rel + self.o("DataUnit/RelationData", f)) if ("DataUnit/RelationData", f) in self.off else 0
            if not v:
                continue
            if f == "married":
                ids = [v]
            elif f == "parent":       # 이것만 목록이 아니라 배열
                n = min(m.i32(v + 0x18), 8)
                ids = struct.unpack("<%dQ" % n, m.read(v + 0x20, 8 * n)) if n > 0 else ()
            else:
                ids = self._list(v)
            for x in ids:
                if x and m.string(x):
                    out.setdefault(m.string(x), (i, name))
        return out

    def people(self):
        """주인공(맨 앞, ID는 빈 글자)과 모든 NPC. npcs()의 값 뒤에 관계 이름을 붙이고 관계 → 친밀도 순으로 정렬"""
        with self.lock:
            kin, far = self._kin(), (len(KIN), "")
            me = [("",) + r[1:7] + (0, "주인공") for r in self.npcs(True)]
            rows = sorted(self.npcs(), key=lambda r: (kin.get(r[0], far)[0], -r[7]))
            return me + [r + (kin.get(r[0], far)[1],) for r in rows]

    def _same_frame(self, *calls):
        """여러 함수를 한 프레임 안에서 차례로 부른다. calls: (함수, 객체, 인자들). 인자는 _invoke와 같고 ("rect",(x,y,w,h)) 추가"""
        d = self.buf + OFF_DATA + 0xA00
        self.mem.write(d, b"\0" * 0x400)
        out = []
        for i, (name, obj, params) in enumerate(calls):
            at = d + 0x10 + i * 0x60
            slots = []
            for j, (k, x) in enumerate(params):
                v = at + 0x20 + j * 0x10
                if k == "i":
                    self.mem.w_i32(v, x)
                elif k == "rect":
                    self.mem.write(v, struct.pack("<4f", *x))
                else:
                    v = x
                slots.append(v)
            self.mem.write(at, struct.pack("<%dQ" % (len(slots) or 1), *(slots or [0])))
            out.append((self.export("il2cpp_runtime_invoke"), self.minfo[name], obj, at, d, 0))
        self._run_main(out)
        if self.mem.u64(d):
            raise TrainerError("그림을 그리지 못했습니다.")

    def face(self, uid="", w=160, h=188, y=-11.8, size=1.8):
        """인물의 얼굴 그림을 게임이 쓰는 방식 그대로 그려서 가져온다. 반환: (가로, 세로, 위에서부터 RGBA)"""
        with self.lock:
            u, X, m, hs = self._person(uid), self.export, self.mem, []
            for k in ("FaceDraw", "goNew", "AddComponent", "Destroy", "texNew", "readPixels", "pixels", "camRender", "rtSetActive"):
                if k not in self.minfo:
                    raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: 얼굴 그림")

            def get(name, obj=0, *a):
                r = self._invoke(name, obj, a, pin=True)
                hs.append(r[1])
                return r[0]
            f2 = lambda a, b: ("v2", struct.unpack("<ii", struct.pack("<ff", a, b)))
            num = lambda name, obj: m.i32(self._invoke(name, obj) + 0x10)
            kind = self._boot_run([(X("il2cpp_class_get_type"), self.klass["RawImage"])])[0]
            kind = self._boot_run([(X("il2cpp_type_get_object"), kind)])[0]
            with self._objs(("obj", "GameObject"), ("str", "TrainerFace"), ("obj", "Texture2D")) as (go, name, tex):
                # 다 쓴 뒤 게임에서 지울 것. 그림(rt)과 카메라는 넣으면 안 된다: 주인(go)이 사라지면 게임의 타이머가 스스로 정리하는데,
                # 먼저 지워 버리면 그 타이머가 오류를 내고 게임의 모든 타이머가 멈춘다
                junk = []
                try:
                    self._invoke("goNew", go, [("o", name)])
                    junk.append(go)
                    img = get("AddComponent", go, ("o", kind))
                    self._invoke("faceSize", get("goTransform", go), [f2(w, h)])
                    get("FaceDraw", 0, ("o", u), ("o", img), f2(0, y), ("f", size), ("b", False), ("o", 0), ("o", 0))
                    rt = get("rawTexture", img)
                    if not rt:
                        raise TrainerError("그림을 그리지 못했습니다.")
                    arr = get("cameras")
                    n = m.i32(arr + 0x18)
                    cam = next((c for c in struct.unpack("<%dQ" % n, m.read(arr + 0x20, 8 * n)) if self._invoke("camTarget", c) == rt), 0)
                    if not cam:
                        raise TrainerError("그림을 그리지 못했습니다.")
                    W, H = num("rtWidth", rt), num("rtHeight", rt)
                    self._invoke("texNew", tex, [("i", W), ("i", H), ("i", 4), ("b", False)])      # 4 = RGBA32
                    junk.append(tex)
                    old = get("rtActive")
                    # 읽을 그림 지정은 프레임이 바뀌면 풀리므로 그리기부터 읽기까지 한 프레임에서 한다
                    self._same_frame(("camRender", cam, ()), ("rtSetActive", 0, [("o", rt)]), ("readPixels", tex, [("rect", (0, 0, W, H)), ("i", 0), ("i", 0)]),
                                     ("rtSetActive", 0, [("o", old)]))
                    if num("pixelBytes", tex) != W * H * 4:
                        raise TrainerError("그림을 읽지 못했습니다.")
                    d = m.read(m.u64(self._invoke("pixels", tex, [("i", 0)]) + 0x10), W * H * 4)
                    return W, H, b"".join(d[i:i + W * 4] for i in range(W * 4 * (H - 1), -1, -W * 4))
                finally:
                    for x in reversed(junk):
                        self._invoke("Destroy", 0, [("o", x)])
                    self._free(hs)

    def _timer_marks(self, tm):
        """매 프레임 도는 반복 타이머가 마지막으로 돈 프레임: {타이머: 프레임}"""
        stop, loop = (self.o("TimerCoroutine", "<%s>k__BackingField" % k) for k in ("isStop", "loop"))
        return {t: self.mem.i32(t + 0x24) for t in self._list(self._p(tm, "TimerMgr", "allFrame"))
                if t and self.mem.u8(t + loop) and not self.mem.u8(t + stop)}

    def timer_marks(self):
        """멈췄는지 지켜볼 때 쓰는 읽기 전용 값. 게임에 아무것도 시키지 않는다"""
        with self.lock:
            tm = self._p(self._game(), "game", "timer")
            return self._timer_marks(tm) if tm and not self.mem.u8(tm + self.o("TimerMgr", "isDestroy")) else {}

    def _due_timers(self, tm):
        """지금 돌 차례인 타이머를 게임이 처리하는 순서대로: [(타이머, 반복 여부, 마지막으로 돈 때)]"""
        m, out = self.mem, []
        stop, loop = (self.o("TimerCoroutine", "<%s>k__BackingField" % k) for k in ("isStop", "loop"))
        for f, call, fmt in (("allTime", "nowTime", "<ff"), ("allUntime", "nowUntime", "<ff"), ("allFrame", "nowFrame", "<ii")):
            now = struct.unpack(fmt[:2], m.read(self._invoke(call, 0) + 0x10, 4))[0]
            for t in self._list(self._p(tm, "TimerMgr", f)):
                if t and not m.u8(t + stop):
                    raw = m.read(t + 0x20, 8)
                    wait, last = struct.unpack(fmt, raw)
                    if now - last >= wait:
                        out.append((t, bool(m.u8(t + loop)), raw[4:]))
        return out

    def _bad_timer(self, tm, due):
        """다시 돌리자마자 또 멈췄을 때 오류를 낸 반복 타이머. 한 번만 도는 타이머가 낸 오류면 게임이 알아서 빼므로 0"""
        m, stop = self.mem, self.o("TimerCoroutine", "<isStop>k__BackingField")
        left = {t for f in ("allTime", "allUntime", "allFrame") for t in self._list(self._p(tm, "TimerMgr", f))}
        for t, loop, last in due:      # 앞에서부터 처리하므로 돌지 못한 첫 타이머가 오류를 낸 것
            if t in left:
                if m.u8(t + stop):
                    return 0
                if loop and m.read(t + 0x24, 4) == last:
                    return t
        return 0

    def _timers_dead(self, tm):
        """반복 타이머가 있는데 몇 프레임이 지나도 하나도 돌지 않으면 멈춘 것"""
        a = self._timer_marks(tm)
        for _ in range(5):
            self._invoke("getTimeScale", 0)      # 한 번 부를 때마다 게임이 적어도 한 프레임 나아간다
        b = self._timer_marks(tm)
        both = [t for t in a if t in b]
        return bool(both) and all(a[t] == b[t] for t in both)

    def heal_timers(self):
        """타이머 하나가 오류를 내면 게임의 모든 타이머가 멈춰 화면 조작이 막힌다. 멈췄으면 고장 난 것을 빼고 다시 돌린다.
        반환: True=되살림, False=정상이라 할 일 없음, None=되살리지 못함 (전투 중에는 시도하지 않는다)"""
        with self.lock:
            m, tm = self.mem, self._p(self._game(), "game", "timer")
            if not tm or m.u8(tm + self.o("TimerMgr", "isDestroy")) or not self._timers_dead(tm):
                return False
            if self._invoke("inBattle", 0):      # 전투 방을 만들다 난 오류면 다시 돌릴 때마다 방을 또 만들어 게임이 꺼진다
                return None
            stop, seen = self.o("TimerCoroutine", "<isStop>k__BackingField"), set()
            for _ in range(8):
                for f in ("allTime", "allUntime", "allFrame"):
                    for t in self._list(self._p(tm, "TimerMgr", f)):
                        if t and self._broken_timer(t):
                            m.write(t + stop, b"\1")
                due = self._due_timers(tm)
                it, h = self._invoke("TimerLoop", tm, pin=True)
                try:
                    self._invoke("StartCoroutine", tm, [("o", it)])
                finally:
                    self._free([h])
                if not self._timers_dead(tm):
                    return True
                bad = self._bad_timer(tm, due)
                if bad in seen:                  # 두 번이나 게임을 멈춘 반복 타이머만 끈다
                    m.write(bad + stop, b"\1")
                elif bad:
                    seen.add(bad)
            return None

    def _broken_timer(self, t):
        """그림이 이미 지워진 그림 정리 타이머인지"""
        m = self.mem
        try:
            call = self._p(t, "TimerCoroutine", "call")
            who = m.u64(call + 0x20) if call else 0      # 대리자의 대상 객체
            if not who or not m.cstr(m.u64(m.u64(who) + 0x10)).startswith("<>c__DisplayClass"):
                return False
            r = m.u64(who + 0x10)
            if not r or m.u64(r) != self.klass["ModelRenderTexture"]:
                return False
            rt = self._p(r, "ModelRenderTexture", "renderTexture")
            return not rt or not m.u64(rt + 0x10)        # 0x10: 유니티 객체가 살아 있는지
        except TrainerError:
            return False

    def npcs(self, me_only=False):
        """월드의 모든 NPC (모드 NPC 포함): [(고유 ID, 이름, 성별, 나이, 경지, x, y, 나에 대한 친밀도)]. me_only: 주인공만"""
        with self.lock:
            m, U, P = self.mem, "DataUnit/UnitInfoData", "DataUnit/PropertyData"
            me = self._need_player()
            ou, od, on = self.o("WorldUnitBase", "data"), self.o("WorldUnitData", "unitData"), self.o(P, "name")
            f = {k: self.o(U, k) for k in ("propertyData", "relationData", "pointX", "pointY")}
            g = {k: self.o(P, k) for k in ("sex", "age", "gradeID")}
            oi = self.o("DataUnit/RelationData", "intimToPlayerUnit")
            s1, s2 = max(f.values()) + 8, max(list(g.values()) + [on]) + 8
            ptr = lambda b, o: struct.unpack_from("<Q", b, o)[0]
            num = lambda b, o: struct.unpack_from("<i", b, o)[0]
            out = []
            for k, u in self._dict(self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "unit"), "WorldUnitMgr", "allUnit")):
                if (u == me) != me_only:
                    continue
                try:
                    i = m.read(m.u64(m.u64(u + ou) + od), s1)
                    p = m.read(ptr(i, f["propertyData"]), s2)
                    na = ptr(p, on)
                    name = "".join(m.string(x) for x in struct.unpack("<2Q", m.read(na + 0x20, 16))) if na and m.i32(na + 0x18) >= 2 else ""
                    rel = ptr(i, f["relationData"])
                    intim = struct.unpack("<f", m.read(rel + oi, 4))[0] if rel else 0.0
                    out.append((m.string(k), name or "(이름 없음)", {1: "남", 2: "여"}.get(num(p, g["sex"]), "-"),
                                num(p, g["age"]) // 12, self.grades.get(num(p, g["gradeID"]), (0, ""))[1],
                                num(i, f["pointX"]), num(i, f["pointY"]), round(intim)))
                except TrainerError:
                    continue      # 읽는 사이 사라진 NPC
            return out

    def places(self):
        """마을과 종문: [(이름, 종류, x, y)]"""
        with self.lock:
            self._need_player()
            m, X, at = self.mem, self.export, self.buf + OFF_CALLS
            kinds = {self.klass.get("MapBuildTown"): "마을", self.klass.get("MapBuildSchool"): "종문"}
            d = self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "build"), "WorldBuildMgr", "allBuildInID")
            bs = [(b, kinds[m.u64(b)]) for _, b in self._dict(d) if m.u64(b) in kinds]
            exc = self.buf + OFF_DATA + 0x300
            out = []
            for s in range(0, len(bs), 60):
                part, calls = bs[s:s + 60], []
                for b, _ in part:      # 가상 메서드라 객체마다 실제 구현을 찾아 호출하고, 결과 문자열을 고정
                    n = len(calls)
                    calls += [(X("il2cpp_object_get_virtual_method"), b, self.minfo["buildName"], 0, 0, at + (n + 1) * CALL_SIZE + 8),
                              (X("il2cpp_runtime_invoke"), 0, b, 0, exc, at + (n + 2) * CALL_SIZE + 8),
                              (X("il2cpp_gchandle_new"), 0, 1, 0, 0, 0)]
                hs = [h & 0xFFFFFFFF for h in self._run_main(calls)[2::3]]
                names = [m.string(m.u64(at + (3 * i + 2) * CALL_SIZE + 8)) for i in range(len(part))]
                self._free(hs)
                for (b, kind), name in zip(part, names):
                    pts = self._p(b, "MapBuildBase", "points")
                    if pts and m.i32(pts + 0x18) > 0:
                        out.append((name or "(이름 없음)", kind) + struct.unpack("<ii", m.read(pts + 0x20, 8)))
            return sorted(out, key=lambda r: (r[1], r[0]))

    # ---------------- 지도·마을·운명·신기
    MAP = {"playerMoveSpeed": 3.0, "maxCameraScale": 1.5}      # 게임 기본값

    def tune_map(self, speed=None, camera=None):
        """지도에서 걷는 속도와 멀리 볼 수 있는 배율. None이면 게임 기본값. 지도가 열려 있지 않으면 False"""
        with self.lock:
            m = self.mem
            for s in self._list(self._p(self._p(self._game(), "game", "scene"), "SceneMgr", "allScene")):
                w = self._p(s, "SceneMap", "world") if s and m.u64(s) == self.klass["SceneMap"] else 0
                if w:
                    for (f, base), v in zip(self.MAP.items(), (speed, camera)):
                        v = struct.pack("<f", v or base)
                        a = w + self.o("MapWorldMgr", f)
                        if m.read(a, 4) != v:
                            m.write(a, v)
                    return True
            return False

    def _subs(self, cls):
        """마을에 딸린 건물 가운데 cls: [(건물, x, y)]"""
        d = self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "build"), "WorldBuildMgr", "allBuildInID")
        out = []
        for _, b in self._dict(d):
            if self.mem.u64(b) != self.klass["MapBuildTown"]:
                continue
            sub, pts = self._p(b, "MapBuildBase", "allBuildSub"), self._p(b, "MapBuildBase", "points")
            for _, x in self._dict(sub) if sub and pts and self.mem.i32(pts + 0x18) > 0 else ():
                if self.mem.u64(x) == self.klass[cls]:
                    out.append((x,) + struct.unpack("<ii", self.mem.read(pts + 0x20, 8)))
        return out

    def refresh_auctions(self):
        """모든 마을 경매장의 물건을 새로 뽑는다. 반환: 경매장 수"""
        with self.lock:
            self._need_player()
            bs = self._subs("MapBuildTownAuction")
            for b, _, _ in bs:
                self._invoke("Auction", b)
            return len(bs)

    def open_storage(self):
        with self.lock:
            self._need_player()
            b = self._invoke("Storage", 0)
            if not b:
                raise TrainerError("창고가 아직 없습니다.")
            self._invoke("OpenStorage", b, [("o", 0)])

    def open_transfer(self):
        """가장 가까운 마을의 전송진을 연다"""
        with self.lock:
            x, y = self.position()
            bs = self._subs("MapBuildTownTransfer")
            if not bs:
                raise TrainerError("전송진이 있는 마을을 찾지 못했습니다.")
            self._invoke("Transfer", min(bs, key=lambda b: max(abs(b[1] - x), abs(b[2] - y)))[0], [("o", 0)])

    def clear_bad_lucks(self):
        """내상·중독 같은 해로운 상태를 없앤다. 반환: 없앤 개수.
        육신 재생성·난관 봉착처럼 게임 진행에 쓰이는 상태(그룹 401이 아닌 것)는 건드리지 않는다."""
        with self.lock:
            I, ids = "ConfRoleCreateFeatureItem", []
            for l in self._list(self._p(self._need_player(), "WorldUnitBase", "allLuck")):
                c = self._p(l, "WorldUnitLuckBase", "luckConf")
                if c and [self.mem.i32(c + self.o(I, f)) for f in ("type", "group")] == [2, 401] and self.mem.i32(c + self.o(I, "level")) < 0:
                    ids.append(self.mem.i32(c + self.o("ConfBaseItem", "id")))
            for i in ids:
                self.del_luck(i)
            return len(ids)

    def set_start_lucks(self, ids):
        """캐릭터 생성 화면에서 지정한 운명을 모두 고정한다. 주사위를 굴리면 나온다. (운명 고정 개수 무제한이 켜져 있어야 함)"""
        with self.lock:
            if not self.mem:
                raise TrainerError("게임이 연결되지 않았습니다.")
            if not self.flags["lockany"]:
                raise TrainerError("'운명 고정 개수 무제한'을 먼저 켜 주세요.")
            ids = list(dict.fromkeys(ids))
            if not 1 <= len(ids) <= 9:
                raise TrainerError("운명은 1개에서 9개까지 지정할 수 있습니다.")
            m, c = self.mem, self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "roleCreateFeature")
            I = "ConfRoleCreateFeatureItem"
            born = {m.i32(x + self.o("ConfBaseItem", "id")) for x in self._list(self._p(c, "ConfRoleCreateFeatureBase", "_allConfList"))
                    if m.i32(x + self.o(I, "type")) == 1}
            bad = [i for i in ids if i not in born]
            if bad:
                raise TrainerError("선천운명이 아닌 번호입니다: " + ", ".join(map(str, bad)))
            p = self._create_property()
            if not p:
                raise TrainerError("캐릭터 생성 화면을 먼저 열어 주세요.")
            m.write(self.buf + OFF_LOCKS, struct.pack("<16i", *(ids[1:] + [0] * (17 - len(ids)))))
            m.w_i32(p + self.o("UICreatePlayerProperty", "lockLuckID"), ids[0])

    def _create_property(self):
        """열려 있는 캐릭터 생성 화면의 능력치·운명 부분. 없으면 0"""
        m = self.mem
        for k, v in self._dict(self._p(self._p(self._game(), "game", "ui"), "UIMgr", "allUI")):
            for u in self._list(v) if m.string(k) == "CreatePlayer" else ():
                p = self._p(u, "UICreatePlayer", "uiProperty") if u and m.u64(u + 0x10) else 0
                if p:
                    return p
        return 0

    def cancel_start_lucks(self):
        """고정한 운명을 모두 푼다 (게임에서 직접 잠근 것 포함). 반환: 풀린 개수. 고정 개수 무제한 기능의 켜짐은 그대로 둔다"""
        with self.lock:
            if not self.mem:
                raise TrainerError("게임이 연결되지 않았습니다.")
            m, n, p = self.mem, 0, self._create_property()
            if p:
                at = p + self.o("UICreatePlayerProperty", "lockLuckID")
                if m.i32(at):
                    n = 1 + sum(1 for x in struct.unpack("<16i", m.read(self.buf + OFF_LOCKS, 64)) if x)
                m.w_i32(at, 0)      # 0이면 추가 목록도 무시되므로 이것부터 지운다
            m.write(self.buf + OFF_LOCKS, bytes(64))
            return n

    def game_level(self, v=None):
        """난이도 1~5. v를 주면 바꾼다"""
        with self.lock:
            self._need_player()
            a = self._world_data() + self.o("DataWorld/World", "gameLevel")
            if v is not None:
                if not 1 <= v <= 5:
                    raise TrainerError("난이도가 올바르지 않습니다.")
                self.mem.w_i32(a, v)
            return self.mem.i32(a)

    def unlock_levels(self):
        """새 게임의 모든 난이도를 연다. 반환: 새로 연 개수"""
        with self.lock:
            if not self.mem:
                raise TrainerError("게임이 연결되지 않았습니다.")
            g = self.mem.u64(self._p(self._p(self._game(), "game", "data"), "DataMgr", "dataGloble") + 0x18)
            l = self._p(self._p(g, "DataGloble/Globle", "gameSetting"), "DataGloble/GameSetting", "unlockGameLevel")
            if not l:
                raise TrainerError("게임 설정을 찾지 못했습니다.")
            n = self.mem.i32(l + 0x18)
            have = struct.unpack("<%di" % n, self.mem.read(self.mem.u64(l + 0x10) + 0x20, n * 4)) if 0 < n < 100 else ()
            self.mem.write(self.buf + OFF_DATA, b"Add\0")
            f = self._boot_run([(self.export("il2cpp_class_get_method_from_name"), self.mem.u64(l), self.buf + OFF_DATA, 1)])[0]
            if not f:
                raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: 난이도 해금")
            self.minfo["ListAdd"] = f
            new = [v for v in range(1, 6) if v not in have]
            for v in new:
                self._invoke("ListAdd", l, [("i", v)])
            return len(new)

    def set_relic(self, kind):
        """가지고 있는 신기를 바꾼다. 1=쌍어패 2=호천안 3=연요호"""
        with self.lock:
            self._need_player()
            l = self._p(self._world_data(), "DataWorld/World", "animaWeapons")
            if not l or self.mem.i32(l + 0x18) < 1:
                raise TrainerError("가지고 있는 신기가 없습니다.")
            self.mem.w_i32(self.mem.u64(l + 0x10) + 0x20, kind)

    def pisces_point(self, v=None):
        """쌍어패 점수(되살아날 때 쓰는 점수). v를 주면 바꾼다"""
        with self.lock:
            self._need_player()
            at = self._world_data() + self.o("DataWorld/World", "resurgeCount")
            if v is not None:
                self.mem.w_i32(at, v)
            return self.mem.i32(at)

    def _task_items(self):
        """진행 중인 임무 자료에 적힌 아이템 번호. 임무마다 구조가 달라 두 단계까지 훑는다 (잘못 걸려도 남기는 쪽이다)"""
        conf, out, seen = self._item_conf(), set(), set()

        def scan(p, depth):
            if p in seen or len(seen) > 5000 or p < 0x10000 or p & 7:
                return
            seen.add(p)
            raw = b""
            for n in (0x200, 0x80, 0x40):                               # 메모리 끝에 걸리면 짧게 다시 읽는다
                try:
                    raw = self.mem.read(p, n)
                    break
                except TrainerError:
                    pass
            out.update(x for x, in struct.iter_unpack("<i", raw) if x >= 100000 and x in conf)
            for k in (0, 1):                                            # 글자로 적힌 번호 (UTF-16)
                out.update(int(x) for x in re.findall(r"\d{6,9}", raw[0x14 + k:len(raw) - k].decode("utf-16-le", "replace")) if int(x) in conf)
            if depth:
                for x, in struct.iter_unpack("<Q", raw[0x10:0x100]):
                    if 0x10000 < x < 0x7FFF00000000:
                        scan(x, depth - 1)

        tasks = self._list(self._p(self._need_player(), "WorldUnitBase", "allTask"))
        tasks += self._list(self._p(self._info(self.player()), "DataUnit/UnitInfoData", "allTask"))
        for t in tasks:
            for f in range(0x18, 0x28, 8):                              # taskData, data
                x = self.mem.u64(t + f)
                if x:
                    scan(x, 2)
        return out

    def _junk(self):
        """지워도 되는 아이템 번호. 허용한 종류만 지우고 모르는 것은 남긴다"""
        I = "ConfItemPropsItem"
        text = {r[0]: (r[1] or "", r[2] or "") for r in self.load_names()["items"]}
        out = {}
        for i, c in self._item_conf().items():
            kind, sub, drop, sale = (self.mem.i32(c + self.o(I, f)) for f in ("type", "className", "drop", "sale"))
            name, desc = text.get(i, ("", ""))
            if drop and sale > 0 and name and sub in JUNK.get(kind, ()) and not QUEST.search(name + " " + desc):
                out[i] = name
        return out

    def _removable(self, props):
        """[(고유 번호 문자열, 이름, 개수)]. 비급·서적·퀘스트 아이템·영석·장착 중인 것·진행 중인 임무에 적힌 것은 뺀다"""
        P, U = "DataProps/PropsData", "DataUnit/UnitInfoData"
        info = self._info(self._need_player())
        worn = set()
        for f in ("equips", "props"):
            a = self._p(info, U, f)
            n = self.mem.i32(a + 0x18) if a else 0
            worn |= {self.mem.string(x) for x in struct.unpack("<%dQ" % n, self.mem.read(a + 0x20, n * 8)) if x} if 0 < n < 100 else set()
        junk, need, out = self._junk(), self._task_items(), []
        for x in self._list(self._p(props, "DataProps", "allProps")):
            v, sole = self._p(x, P, "values"), self._p(x, P, "soleID")
            if not v or not sole or self.mem.i32(v + 0x18) < 3:
                continue
            kind, pid, cnt = struct.unpack("<3i", self.mem.read(v + 0x20, 12))
            if kind == 1 and cnt > 0 and pid in junk and pid not in need and self.mem.string(sole) not in worn:
                out.append((sole, junk[pid], cnt))
        return out

    def _item_conf(self):
        """아이템 번호 -> 설정 객체"""
        if self.item_conf is None:
            l = self._p(self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "itemProps"), "ConfItemPropsBase", "_allConfList")
            self.item_conf = {self.mem.i32(x + self.o("ConfBaseItem", "id")): x for x in self._list(l)}
        return self.item_conf

    def _place(self, where):
        """where: "bag"=가방, "storage"=창고(건목)"""
        self._need_player()
        if where == "bag":
            return self._p(self._info(self.player()), "DataUnit/UnitInfoData", "propData")
        d = self._p(self._invoke("Storage", 0), "MapBuildTownStorage", "data")
        if not d:
            raise TrainerError("창고가 아직 없습니다.")
        return self._p(d, "MapBuildTownStorage/Data", "propData")       # 책을 두는 칸(propDataBook)은 건드리지 않는다

    def junk_list(self, where):
        """비우면 없어질 것: [(이름, 개수)]"""
        with self.lock:
            return [x[1:] for x in self._removable(self._place(where))]

    def clear_junk(self, where):
        """소모품·장비·재료만 없앤다. 반환: 없앤 칸 수"""
        with self.lock:
            props = self._place(where)
            d = self._p(self.player(), "WorldUnitBase", "data")
            rows = self._removable(props)
            for sole, _, cnt in rows:
                if where == "bag":
                    self._invoke("item_use", d, [("o", sole), ("i", cnt), ("b", False)])
                else:
                    self._invoke("DelProps", props, [("o", sole), ("i", cnt)])
            return len(rows)

    def unlock_sword(self):
        """식혼검의 특수 효과를 모두 열고 원혼을 채워 최고 단계까지 올린다. 반환: 새로 연 효과 수"""
        D = "SoulDevourSwordMgr/Data"
        with self.lock:
            p = self._need_player()
            mg = self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "soulDevourSword"), "SoulDevourSwordMgr", "data")
            own = self._p(mg, D, "unitId")
            if not own or self.mem.string(own) != self.mem.string(self._uid(p)):
                raise TrainerError("주인공이 식혼검을 가지고 있지 않습니다.")
            mgr = self._p(self._p(self._game(), "game", "world"), "WorldMgr", "soulDevourSword")
            I = "ConfSoulDevourSwordEffectsItem"
            conf = self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "soulDevourSwordEffects")
            items = [(self.mem.i32(x + self.o(I, "unlockType")), self.mem.i32(x + self.o(I, "process")))
                     for x in self._list(self._p(conf, "ConfSoulDevourSwordEffectsBase", "_allConfList"))]
            count = lambda: self._sword_process(self._p(mg, D, "effectsUnlockProcess"))
            n = 0
            for kind, need in sorted(items):
                have = count().get(kind, 0)
                if have < need:
                    self._invoke("SwordEffect", mgr, [("i", kind), ("i", need - have)])
                    n += 1
                if kind == 5:                                           # 게임의 개발자용 해금과 같이 깨어난 상태로 둔다
                    self.mem.w_i32(mg + self.o(D, "swordWakeUp"), 1)
            state = lambda: tuple(self.mem.i32(mg + self.o(D, f)) for f in ("exp", "level"))
            for _ in range(10):                                         # 한 번에 한 단계씩 오르고, 원혼은 게임이 상한에 맞춰 자른다
                old = state()
                self._invoke("SwordExp", mgr, [("i", 100000)])
                if state() == old:
                    break
            return n

    def _sword_process(self, d):
        """Dictionary<int,int>: 항목 = hash, next, key, value (각 4바이트)"""
        ent, cnt = self.mem.u64(d + 0x18), self.mem.i32(d + 0x20)
        raw = self.mem.read(ent + 0x20, cnt * 16) if ent and 0 < cnt < 10000 else b""
        return {k: v for h, _, k, v in struct.iter_unpack("<4i", raw) if h >= 0}

    def repair_relics(self):
        """손상된 연요호와 호천안을 고친다. 반환: 고친 신기의 이름들

        보통은 repairMonth(수리가 끝나는 달)까지 못 쓰고, 가장 높은 난이도에서는 isDamage가 켜져 영영 못 쓴다.
        연요호는 게임이 DevilDemonMgr에 따로 들고 있는 값을 쓰고 저장할 때 세이브 쪽 사본을 덮어쓰므로 둘 다 고친다."""
        with self.lock:
            self._need_player()
            W, m, out = "DataWorld/World", self.mem, []
            yes = lambda *a: bool((lambda r: r and m.u8(r + 0x10))(self._invoke(*a)))

            def fix(d, c):
                if d:
                    m.write(d + self.o(c, "isDamage"), b"\0")
                    m.w_i32(d + self.o(c, "repairMonth"), 0)
            w = self._world_data()
            eye = self._p(w, W, "godEyeData")
            mg = self._p(self._p(self._p(self._game(), "game", "world"), "WorldMgr", "devilDemonMgr"), "DevilDemonMgr", "devilDemonData") and \
                self._p(self._p(self._game(), "game", "world"), "WorldMgr", "devilDemonMgr")
            if eye and not yes("EyeUsable", eye):
                fix(eye, W + "/GodEyeData")
                out.append(("호천안", yes("EyeUsable", eye)))
            if mg and yes("PotOwned", 0) and not yes("PotUsable", mg):
                fix(self._p(mg, "DevilDemonMgr", "devilDemonData"), "DevilDemonMgr/DevilDemonData")
                fix(self._p(w, W, "devilDemonData"), W + "/DevilDemonData")
                out.append(("연요호", yes("PotUsable", mg)))
            bad = [n for n, ok in out if not ok]
            if bad:
                raise TrainerError("%s: 고쳤지만 게임이 아직 사용할 수 없다고 합니다." % ", ".join(bad))
            return [n for n, _ in out]

    def set_sprite_intimacy(self, v):
        """기령 친밀도. 반환: 바꾼 기령 수"""
        with self.lock:
            d = self._p(self._info(self._need_player()), "DataUnit/UnitInfoData", "artifactSpriteData")
            l = self._p(d, "DataUnit/ArtifactSpriteData", "sprites")
            ss = self._list(l) if l else []
            for s in ss:
                self.mem.w_i32(s + self.o("DataUnit/ArtifactSpriteData/Sprite", "intimacy"), v)
            return len(ss)

    # ---------------- 캐릭터 생성 화면의 외형
    def _look(self):
        """열려 있는 캐릭터 생성 화면: (외형 화면, 성별 1=남 2=여)"""
        if not self.mem:
            raise TrainerError("게임이 연결되지 않았습니다.")
        m = self.mem
        for k, v in self._dict(self._p(self._p(self._game(), "game", "ui"), "UIMgr", "allUI")):
            if m.string(k) != "CreatePlayer":
                continue
            for u in self._list(v):
                f = self._p(u, "UICreatePlayer", "uiFacade") if u and m.u64(u + 0x10) else 0      # 0x10: 유니티 객체가 살아 있는지
                info = self._p(self._p(u, "UICreatePlayer", "playerData"), "WorldUnitData", "unitData") if f else 0
                md = self._p(self._p(info, "DataUnit/UnitInfoData", "propertyData"), "DataUnit/PropertyData", "modelData")
                if md:
                    return f, m.i32(md + self.o("PortraitModelData", "sex"))
        raise TrainerError("캐릭터 생성 화면을 먼저 열어 주세요.")

    def _look_items(self, f, sex):
        """부위별 (선택 정보 객체, [고를 수 있는 외형 ID])"""
        C = "UICreatePlayerFacade/FacadeItemData"
        ls = self._list(self._p(f, "UICreatePlayerFacade", "womanDressItems" if sex == 2 else "manDressItems"))
        if len(ls) != len(LOOKS):
            raise TrainerError("이 게임 버전에서는 지원하지 않는 기능입니다: 외형")
        oid = self.o("ConfBaseItem", "id")
        return [(x, [self.mem.i32(v + oid) for v in self._list(self._p(x, C, "values"))]) for x in ls]

    def read_look(self):
        """생성 화면의 현재 외형. parts: 부위 -> 외형 ID(-1=없음), no: 화면에 보이는 번호, y: 높이 조절값"""
        with self.lock:
            f, sex = self._look()
            C, d = "UICreatePlayerFacade/FacadeItemData", {"sex": sex, "parts": {}, "no": {}, "y": {}}
            for (k, _), (x, ids) in zip(LOOKS, self._look_items(f, sex)):
                i = self.mem.i32(x + self.o(C, "_index"))
                ok = 0 <= i < len(ids)
                d["parts"][k], d["no"][k] = (ids[i], i + 1) if ok else (-1, 0)
                if k in LOOK_Y:
                    d["y"][k] = self.mem.i32(x + self.o(C, "offsetY"))
            return d

    def apply_look(self, d):
        """저장한 외형을 생성 화면에 적용한다. 반환: 지금 게임에 없어서 건너뛴 부위 이름들"""
        with self.lock:
            f, sex = self._look()
            C = "UICreatePlayerFacade/FacadeItemData"
            if d["sex"] != sex:           # 화면에서 성별을 누른 것과 같다
                t = self._invoke("LookWoman" if d["sex"] == 2 else "LookMan", f)
                if not t:
                    raise TrainerError("성별을 바꾸지 못했습니다.")
                self._invoke("setToggle", t, [("b", True)])
            items, lost = dict(zip([k for k, _ in LOOKS], self._look_items(f, d["sex"]))), []
            self._look_sliders(f, d.get("y", {}))
            for k, name in LOOKS:
                x, ids = items[k]
                v = d["parts"].get(k, -1)
                if v in ids or (k == "mark" and v == -1):
                    self._invoke("SetDress", x, [("i", v)])
                else:                     # 외형을 추가한 모드가 없는 경우 등. 없는 번호를 넣으면 화면이 깨지므로 그대로 둔다
                    lost.append(name)
                if k in d.get("y", {}):
                    self.mem.w_i32(x + self.o(C, "offsetY"), d["y"][k])
            self._invoke("LookUpdate", f, [("b", True)])
            self._invoke("LookOffset", f)
            if self._look()[1] != d["sex"]:
                raise TrainerError("성별이 바뀌지 않아 외형을 적용하지 못했습니다. 게임에서 성별을 고른 뒤 다시 시도해 주세요.")
            return lost

    def _look_sliders(self, f, ys):
        """높이 조절 막대를 저장값 위치로 옮긴다. 막대를 못 찾아도 외형 값은 따로 적용되므로 넘어간다"""
        hs = []

        def get(name, obj, *a):
            r = self._invoke(name, obj, a, pin=True)
            hs.append(r[1])
            if not r[0]:
                raise TrainerError("높이 조절 막대를 찾지 못했습니다.")
            return r[0]
        try:
            conf = self._p(self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data"), "ConfMgr/Data", "roleFace")
            top = self.mem.i32(get("LookRange", conf) + 0x10)
            root = get("goTransform", get("LookRoot", f))
            X = self.export
            kind = self._boot_run([(X("il2cpp_class_get_type"), self.klass["Slider"])])[0]
            kind = self._boot_run([(X("il2cpp_type_get_object"), kind)])[0]      # 게임이 끝까지 보관하는 객체라 고정하지 않아도 된다
            with self._objs(("str", "Slider")) as (s,):
                for k, y in ys.items():
                    bar = get("GetComponent", get("FindChild", get("GetChild", root, ("i", LOOK_Y[k])), ("o", s)), ("o", kind))
                    self._invoke("setSlider", bar, [("f", min(1.0, max(0.0, (y + top) / (2.0 * top))) if top > 0 else 0.5)])
        except TrainerError as x:
            self.log("높이 조절 막대: %s" % x)
        finally:
            self._free(hs)

    def set_korean(self, rows, on):
        """한글 문구를 교정본으로 바꾸거나 되돌린다. 문구 표가 아직 준비되지 않았으면 None, 아니면 바뀐 개수.
        rows: [표(1=일반, 2=대사·기록, 3=아이템 이름, 4=아이템 설명), 키 또는 ID, 원래 문구, 교정 문구, (중국어 원문)]
        지금 문구가 원래 문구와 똑같을 때만 바꾸므로 다른 모드나 다른 버전의 문구는 건드리지 않는다."""
        with self.lock:
            m = self.mem
            if not m:
                return None
            want = {1: {}, 2: {}, 3: {}, 4: {}}
            for r in rows:
                want[r[0]].setdefault(r[1], []).append(r)
            cd = self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data")
            t1 = self._p(self._p(cd, "ConfMgr/Data", "localText"), "ConfLocalText", "allText")
            t2 = self._p(self._p(cd, "ConfMgr/Data", "roleLogLocal"), "ConfRoleLogLocal", "allConfList")
            if not t1 or not t2:
                return None
            d1, d2 = self._dict(t1), self._list(t2)
            if len(d1) < 1000 or len(d2) < 1000:
                return None
            found, oid = [], self.o("ConfBaseItem", "id")       # (문구 칸 주소, 후보 행들, 중국어 칸 주소)
            kr, ch = (self.o("ConfLocalTextItem", f) for f in ("kr", "ch"))
            for k, v in d1:
                rs = want[1].get(m.string(k))
                if rs:
                    found.append((v + kr, rs, v + ch))
            kr, ch = (self.o("ConfRoleLogLocalItem", f) for f in ("kr", "ch"))
            for v in d2:
                rs = want[2].get(m.i32(v + oid)) if v else None
                if rs:
                    found.append((v + kr, rs, v + ch))
            if want[3] or want[4]:
                for v in self._list(self._p(self._p(cd, "ConfMgr/Data", "itemProps"), "ConfItemPropsBase", "_allConfList")):
                    i = m.i32(v + oid) if v else None
                    for t, f in ((3, "name"), (4, "desc")):
                        if i in want[t]:
                            found.append((v + self.o("ConfItemPropsItem", f), want[t][i], 0))
            todo, klass = [], 0
            for slot, rs, cs in found:
                p = m.u64(slot)
                klass = klass or (m.u64(p) if p else 0)
                now = m.string(p)
                for r in rs:
                    a, b = (r[2], r[3]) if on else (r[3], r[2])
                    if now == a and (a or not cs or len(r) < 5 or m.string(m.u64(cs)) == r[4]):
                        todo.append((slot, b))
                        break
            if not todo or not klass:
                return 0
            # 문자열은 게임의 메모리 정리 대상이 아닌 별도 영역에 만들고, 게임이 꺼질 때까지 그대로 둔다
            pos, blob = {}, b""
            for _, s in todo:
                if s and s not in pos:
                    u = s.encode("utf-16-le")
                    pos[s] = len(blob)
                    blob += struct.pack("<QQi", klass, 0, len(u) // 2) + u + b"\0\0"
                    blob += b"\0" * (-len(blob) % 16)
            mem = _Alloc(m.h, None, len(blob), 0x3000, 0x04) if blob else 0
            if blob and not mem:
                raise TrainerError("한글 문구를 넣을 메모리를 확보하지 못했습니다.")
            if blob:
                m.write(mem, blob)
            for slot, s in todo:
                m.w_u64(slot, mem + pos[s] if s else 0)
            return len(todo)

    def _item_realms(self, cd):
        """{아이템 ID: 경지}. 이 게임 버전에 없는 표는 건너뛴다"""
        out, oi = {}, self.o("ConfBaseItem", "id")
        for field, (cls, f) in REALMS.items():
            try:
                at = self.o(cls + "Item", f)
                for x in self._list(self._p(self._p(cd, "ConfMgr/Data", field), cls + "Base", "_allConfList")):
                    if x:
                        out[self.mem.i32(x + oi)] = self.mem.i32(x + at)
            except TrainerError as e:
                self.log("경지 자료 일부(%s)를 읽지 못했습니다: %s" % (field, e))
        return out

    def _value_rows(self, cd, field):
        """값 표 하나를 {ID: {필드: 값}}으로 읽는다. 이 게임 버전에 없는 표면 빈 사전"""
        cls, nums, strs = VALUE_TABLES[field]
        try:
            m, oi = self.mem, self.o("ConfBaseItem", "id")
            of = [(f, self.o(cls + "Item", f), f in strs) for f in nums + strs]
            size, seen, out = max([oi] + [x[1] for x in of]) + 8, {}, {}
            for x in self._list(self._p(self._p(cd, "ConfMgr/Data", field), cls + "Base", "_allConfList")):
                if not x:
                    continue
                r, row = m.read(x, size), {}
                for f, at, is_str in of:
                    v = struct.unpack_from("<Q" if is_str else "<i", r, at)[0]
                    if is_str:
                        if v not in seen:      # 같은 글자는 주소도 같아 한 번만 읽는다
                            seen[v] = m.string(v)
                        v = seen[v]
                    row[f] = v
                out[struct.unpack_from("<i", r, oi)[0]] = row
            return out
        except TrainerError as e:
            self.log("수치 자료 일부(%s)를 읽지 못했습니다: %s" % (field, e))
            return {}

    def _effects(self, tables, text, items, lucks):
        """{아이템 ID: "공격력 +4, 방어력 +3"}. 뜻을 확인한 효과만 적고 나머지는 건너뛴다"""
        val, role, battle = self.values, tables["roleEffect"], tables["battleEffect"]
        info = {r[0]: r[4] for r in items}

        def label(k):
            n = EFFECTS.get(k) or text.get("modEffectType1Name_" + k)
            return re.sub(r"\s*\([^()]*\)$", "", n) if n else None

        def amount(k, v, pct=False):
            """부호를 붙인 값. 수명은 달 단위라 함께 풀어 적는다"""
            v = str(v)
            s = ("" if v.startswith("-") else "+") + v + ("%" if pct else "")
            if k == "life" and not pct:
                n = float(v)
                return s + "개월" + ("(%g년)" % round(n / 12, 1) if abs(n) >= 12 else "")
            return s

        def one(e, g, c):
            """효과 글 하나: talent_1_30(+30), atk_0_-10(-10%), atk_4(+4)"""
            p = [val.text(x, g, c) if "&" in x else x for x in e.split("_")] if "&" not in e else None
            if p is None:
                m = re.fullmatch(r"([A-Za-z]+)_([01])_&(.+)&", e)
                v = val.calc(m[3], g, c) if m else None
                if v is None:
                    return None
                p = [m[1], m[2], v]
            num = [bool(re.fullmatch(r"-?\d+(\.\d+)?", x)) for x in p]
            if p[0] == "fixValue" and len(p) == 3 and num[2] and float(p[2]) and label(p[1]):
                return "%s %s" % (label(p[1]), amount("", p[2], p[1] == "gradeGrowSucceed"))
            if p[0] == "randomValue" and len(p) == 4 and num[2] and num[3] and label(p[1]):
                return "%s +%s~%s" % (label(p[1]), p[2], p[3])
            if p[0] == "astrictAttrAdd" and len(p) >= 4 and num[3] and label(p[1]):
                return "%s %s" % (label(p[1]), amount(p[1], p[3], p[2] == "0"))
            if p[0] in ("addFeature", "clearFeature") and len(p) == 3 and num[2]:
                n = lucks.get(int(p[2]))
                return "운명 %s: %s" % ("획득" if p[0] == "addFeature" else "제거", n) if n else None
            n = label(p[0])
            if n and len(p) == 3 and p[1] in "01" and num[2]:
                return "%s %s" % (n, amount(p[0], p[2], p[1] == "0"))
            if n and len(p) == 2 and num[1]:
                return "%s %s" % (n, amount(p[0], p[1]))
            return None

        def roles(s, g, c):
            for x in s.split("|"):
                e = role.get(int(x), {}).get("value", "") if re.fullmatch(r"-?\d+", x) else x
                for y in e.split("|"):
                    yield one(y, g, c)

        def fights(s, g, c):
            """전투에서 쓰는 단약"""
            for k, n in THROWN.get(s, ()):
                v = val.calc("%s_%s" % (s, k), g, c)
                if v not in (None, "0"):
                    yield "%s %s" % (n, v)
            for x in s.split("|"):
                b = battle.get(int(x)) if x.isdigit() else None
                if not b or b["typeID"] != 3001 or not all(a in BATTLE for a in b["value1"].split("|")):
                    continue
                pct, v = b["value2"] == "1", b["value3"]
                v = val.calc(v[1:], g, c) if v.startswith("&") else val._show(float(v) / (100 if pct else 1), "f2")
                t = val.calc(b["duration"][1:], g, c) if b["duration"].startswith("&") else val._show(float(b["duration"]) / 1000, "f2")
                if v is None:
                    continue
                for a in b["value1"].split("|"):
                    yield "%s %s" % (label(BATTLE[a]), amount("", v, pct))
                if t and float(t) >= 1:
                    yield "%s초 지속" % t

        out = {}

        def put(i, parts):
            parts = [x for x in dict.fromkeys(parts) if x]
            if parts:
                out[i] = ", ".join(out.get(i, "").split(", ") * (i in out) + parts)
        for field, key in (("itemPill", "effectValue"), ("itemHorse", "effectValue"), ("ringBase", "effectValue"), ("itemHobby", "effectValue"),
                           ("itemRarityMaterials", "effect")):
            for i, r in tables[field].items():
                if i not in info:
                    continue
                g, c, s = info[i][3], info[i][0], r[key]
                try:
                    if field == "itemPill" and r["effectType"] == 101:
                        put(i, list(fights(s, g, c)) + list(roles(s, g, c)))      # 회복 단약은 전투용이어도 일반 효과 표에 있다
                        if i in out and r["spCost"] > 0:
                            put(i, ["집중력 소모 %d" % r["spCost"]])
                        if i in out and r["applyCD"] >= 1000:
                            put(i, ["재사용 %s초" % val._show(r["applyCD"] / 1000, "f1")])
                    else:
                        if field == "ringBase" and r["capacity"] > 0:
                            put(i, ["용량 %d" % r["capacity"]])
                        put(i, roles(s, g, c))
                except (ValueError, TypeError, AttributeError):      # 모드가 다른 형식으로 적은 효과
                    continue
        for i, r in tables["artifactShape"].items():
            put(i, ["%s %d" % (label(k), v) for k, v in r.items() if v > 0 and label(k)])
        return out

    def _breaks(self, rows, text, items):
        """{경지 표 ID: (돌파 이름, ((아이템 ID, 개수), ...))}. 게임의 돌파 창이 보여 주는 재료 중 등급이 가장 높은 것으로 필요한 수만큼 고른다.
        같은 천재지보는 두 번 넣을 수 없어 서로 다른 것으로 고른다"""
        level = {r[0]: r[4][0] for r in items}
        out, seen = {}, set()

        def best(s, n):
            v = [int(x) for x in re.findall(r"\d+", s) if int(x) in level]
            v = sorted(dict.fromkeys(v), key=lambda i: -level[i])      # 등급이 같으면 게임이 적은 순서
            return v[:n] if n > 0 else v
        for i, r in rows.items():
            ids = best(r["itemShowA"], r["growItemNum"]) + (best(r["itemShowB"], r["materialsNum"]) if r["materialsNum"] > 0 else [])
            if not ids:
                continue
            ids += [x for x in BREAK_MORE.get((r["grade"], r["phase"]), ()) if x in level]
            v = tuple((x, BREAK_COUNT.get(x, 1)) for x in ids)
            if (r["grade"], r["phase"], v) not in seen:      # 등선은 같은 줄이 네 번 적혀 있다
                seen.add((r["grade"], r["phase"], v))
                out[i] = (text.get(r["qualityName"], ""), v)
        return out

    def load_names(self, progress=lambda s: None):
        """게임에 로드된 목록(모드 포함)을 한국어로 읽는다.
        반환: {표: [(id, 이름, 설명, 이름 키, 숫자 필드들)]}. 숫자 필드는 TABLES에 적은 순서이고, 아이템은 맨 뒤에 경지와 효과 글이 붙는다.
        설명의 자리표시는 그대로 두며 self.values.text()로 바꾼다 (경지와 품질에 따라 값이 다르다)"""
        m = self.mem
        if not m:
            raise TrainerError("게임이 연결되지 않았습니다.")
        cd = self._p(self._p(self._game(), "game", "conf"), "ConfMgr", "data")
        oi = self.o("ConfBaseItem", "id")
        raw_t = {}
        progress("게임 데이터를 읽는 중...")
        for t, (field, cls, a, b, nums, _) in TABLES.items():
            rows = {}
            try:
                it = cls + "Item"
                fs = [self.o(it, f) if f else None for f in (a, b)] + [self.o(it, f) for f in nums]
                size = max([oi] + [f for f in fs if f is not None]) + 8
                for x in self._list(self._p(self._p(cd, "ConfMgr/Data", field), cls + "Base", "_allConfList")):
                    if not x:
                        continue
                    r = m.read(x, size)
                    s = [m.string(struct.unpack_from("<Q", r, f)[0]) if f is not None else "" for f in fs[:2]]
                    i = struct.unpack_from("<i", r, oi)[0]
                    rows[i] = (i, s[0], s[1], tuple(m.string(struct.unpack_from("<Q", r, f)[0]) if n == "basType" else struct.unpack_from("<i", r, f)[0]
                                                      for n, f in zip(nums, fs[2:])))   # 같은 ID는 나중(모드) 것이 우선
            except TrainerError as e:
                if t in ("items", "lucks"):
                    raise
                self.log("게임 데이터 일부(%s)를 읽지 못했습니다: %s" % (t, e))
            raw_t[t] = list(rows.values())
        want = {k for rs in raw_t.values() for r in rs for k in r[1:3] if k}
        progress("한국어 이름을 읽는 중...")
        text, addr = {}, {}
        okr, och, oen = (self.o("ConfLocalTextItem", f) for f in ("kr", "ch", "en"))
        sz = max(okr, och, oen) + 8

        def read(key):
            try:
                r = m.read(addr[key], sz)
                for o in (okr, och, oen):
                    s = m.string(struct.unpack_from("<Q", r, o)[0])
                    if s and s != "0":
                        text[key] = s
                        break
            except TrainerError:
                pass
        for k, v in self._dict(self._p(self._p(cd, "ConfMgr/Data", "localText"), "ConfLocalText", "allText")):
            try:
                key = m.string(k)
            except TrainerError:
                continue
            addr[key] = v
            if key in want or key.startswith(("s_", "modEffectType1Name_", "role_grade_grow_", "ability_name_last")):
                read(key)
        # 글 속의 다른 글 {#areaName7}을 그 글로 바꾼다
        ref = re.compile(r"\{#(\w+)\}")
        for key, s in list(text.items()):
            for _ in range(3):
                if "{#" not in s:
                    break
                for x in ref.findall(s):
                    if x not in text and x in addr:
                        read(x)
                s = ref.sub(lambda g: text.get(g[1], "?"), s)
            text[key] = s
        # 글자표에 없는 키(role_feature_postnatal_name146 …)는 이름이 아니므로 보여 주지 않는다. 모드가 직접 적은 이름은 그대로 쓴다
        t = lambda k: text.get(k, "" if k == "0" or re.fullmatch(r"[A-Za-z]+_\w*\d", k) else k)
        out = {n: [(i, t(a) or "(이름 없음)", t(b), a, x) for i, a, b, x in rs] for n, rs in raw_t.items()}
        self.slots = {i: text["ability_name_last%d" % i] for i in range(1, 9) if text.get("ability_name_last%d" % i)}      # 심법 장착 칸의 이름
        self.grades = {i: (x[0], "%s %s" % (a, b)) for i, a, b, _, x in out["grade"]}
        self.grade_names = {}
        for i, a, _, _, x in out["grade"]:
            self.grade_names.setdefault(x[0], a)
        realm = self._item_realms(cd)
        out["items"] = [r[:4] + (r[4] + (realm.get(r[0], 0),),) for r in out["items"]]
        progress("수치를 읽는 중...")
        tables = {f: self._value_rows(cd, f) for f in VALUE_TABLES}
        v = Values()
        v.keys = {r["key"]: (r["colorBind"], [r["value%d" % i] for i in range(1, 11)], r["valueScale"]) for r in tables["battleSkillValue"].values()}
        v.scale = {(r["group"], r["grade"], r["color"]): r["scale"] for r in tables["battleValueScale"].values()}
        v.terms = {k: re.sub(r"</?[A-Za-z#][^<>]{0,60}>", "", x) for k, x in text.items() if k.startswith("s_")}
        self.values = v
        eff = self._effects(tables, text, out["items"], {r[0]: r[1] for r in out["lucks"] if r[1] != "(이름 없음)"})
        out["items"] = [r[:2] + (v.text(r[2], r[4][3], r[4][0]), r[3], r[4] + (eff.get(r[0], ""),)) for r in out["items"]]
        br = self._breaks(tables["roleGrade"], text, out["items"])
        out["grade"] = [r[:4] + (r[4] + br.get(r[0], ("", ())),) for r in out["grade"]]
        # 금색(天) 운명은 등급 숫자가 적색과 같은 6이고 그룹 50으로만 구분된다. 트레이너에서는 7등급으로 둔다
        out["lucks"] = [r[:4] + ((r[4][0], 7 if r[4][0] == 1 and r[4][2] == 50 else r[4][1]),) for r in out["lucks"]]
        lk = {r[0]: r for r in out["lucks"]}
        out["fate"] = [lk[r[0]][:4] + (r[4],) for r in out["fate"] if r[0] in lk]
        return out
