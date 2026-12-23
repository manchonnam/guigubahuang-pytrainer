# -*- coding: utf-8 -*-
"""오류 진단 기록: trainer.log에 계속 남기고, 사용자가 누르면 한 파일로 모아 저장한다.

이메일·계정 이름·컴퓨터 이름·Steam 번호는 저장할 때 지운다. 어디로도 보내지 않는다.
"""
import faulthandler
import os
import platform
import re
import sys
import threading
import time
import traceback

LIMIT = 512 * 1024          # 이보다 커지면 trainer.old.log로 넘기고 새로 쓴다
GAME_LOGS = os.path.join("guigugame", "guigubahuang")


def scrub(text):
    """개인정보 지우기"""
    home = os.path.expanduser("~")
    for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if len(h) > 3:
            text = re.sub(re.escape(h), "<사용자 폴더>", text, flags=re.I)
    for name, to in ((os.environ.get("USERNAME"), "<사용자>"), (os.path.basename(home), "<사용자>"), (os.environ.get("COMPUTERNAME"), "<컴퓨터>")):
        if name and len(name) > 1:
            text = re.sub(r"(?<![A-Za-z0-9가-힣])%s(?![A-Za-z0-9가-힣])" % re.escape(name), to, text, flags=re.I)
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "<이메일>", text)
    return re.sub(r"\b7656119\d{10}\b", "<Steam 번호>", text)


def tail(path, size):
    """파일 끝부분. 없으면 None"""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - size))
            return ("… (앞부분 생략)\n" if n > size else "") + f.read().decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError:
        return None


class Diary:
    def __init__(self, folder):
        self.path = os.path.join(folder, "trainer.log")
        self.old = os.path.join(folder, "trainer.old.log")
        self.crash = os.path.join(folder, "trainer.crash.log")
        self.lock = threading.Lock()
        self.last, self.same = None, 0
        self.crash_file = None

    def write(self, text):
        """한 줄 남긴다. 기록이 실패해도 트레이너는 계속 쓸 수 있어야 하므로 오류는 무시한다"""
        with self.lock:
            if text == self.last:
                self.same += 1
                return
            rows = (["(같은 내용 %d번 더)" % self.same] if self.same else []) + [text]
            self.last, self.same = text, 0
            try:
                if os.path.exists(self.path) and os.path.getsize(self.path) > LIMIT:
                    os.replace(self.path, self.old)
                with open(self.path, "a", encoding="utf-8") as f:
                    for r in rows:
                        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + r.replace("\n", "\n    ") + "\n")
            except OSError:
                pass

    def error(self, where, e):
        self.write("[오류] %s\n%s" % (where, "".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip()))

    def catch(self, root):
        """놓친 오류도 모두 기록한다. 화면 오류, 스레드 오류, 파이썬 자체가 꺼지는 오류"""
        root.report_callback_exception = lambda t, v, tb: self.error("화면", v)
        sys.excepthook = lambda t, v, tb: self.error("프로그램", v)
        threading.excepthook = lambda a: self.error("스레드", a.exc_value) if a.exc_value else None
        try:
            self.crash_file = open(self.crash, "a", encoding="utf-8")
            faulthandler.enable(self.crash_file)
        except OSError:
            pass

    def close(self):
        if self.crash_file:
            faulthandler.disable()
            self.crash_file.close()
            self.crash_file = None

    def save(self, path, info):
        """진단 파일 만들기. info: [(제목, 내용)]"""
        local = os.path.join(os.path.expanduser("~"), "AppData", "LocalLow", GAME_LOGS)
        parts = [("환경", "저장 시각: %s\nWindows: %s\n파이썬: %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), platform.platform(), sys.version))]
        parts += info
        parts += [("트레이너가 갑자기 꺼진 기록", tail(self.crash, 40000) or "없음"), ("트레이너 기록 (이전)", tail(self.old, 100000) or "없음"),
                  ("트레이너 기록", tail(self.path, 400000) or "없음"),
                  ("게임 기록 (이번 실행)", tail(os.path.join(local, "Player.log"), 150000) or "없음"),
                  ("게임 기록 (이전 실행)", tail(os.path.join(local, "Player-prev.log"), 150000) or "없음")]
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(scrub("\n\n".join("===== %s =====\n%s" % x for x in parts)) + "\n")
