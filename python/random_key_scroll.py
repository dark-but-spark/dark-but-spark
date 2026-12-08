# -*- coding: utf-8 -*-
"""
快速随机按键 + 不断向下滚轮

默认每 5 毫秒随机按一下键盘（**只按字母 a-z**），同时按固定节奏不断向下滚动鼠标滚轮。
不发送 Ctrl / Alt / Shift / Win 等修饰键，因此不会触发任何组合快捷键。

用法:
    python random_key_scroll.py                     # 3 秒倒计时后开始，5ms 一个键
    python random_key_scroll.py --with-digits --with-functional  # 字母 + 数字 + 空格/回车等
    python random_key_scroll.py --delay 5           # 5 秒后开始，方便切换窗口
    python random_key_scroll.py --dry-run           # 只统计不真按键（安全测试）
    python random_key_scroll.py --count 2000        # 只做 2000 个动作就停

停止:
    F12    —— 全局生效，切到别的窗口也能停
    Ctrl+C —— 在控制台里按

只依赖 Windows 自带 DLL（ctypes），不需要装 pyautogui/pynput。
为了让 5ms 的 sleep 真的准，脚本会把系统定时器精度切到 1ms（timeBeginPeriod）。
"""

from __future__ import annotations

import argparse
import ctypes
import random
import sys
import time
from ctypes import wintypes

if sys.platform != "win32":
    sys.exit("这个脚本只支持 Windows（调用 user32.dll 的 SendInput）。")

user32 = ctypes.WinDLL("user32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")

# ---- SendInput 常量 ----
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120

VK_F12 = 0x7B

ULONG_PTR = wintypes.WPARAM


class MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    )


class KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    )


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = (
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    )


class _INPUTUNION(ctypes.Union):
    _fields_ = (("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT))


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = (("type", wintypes.DWORD), ("u", _INPUTUNION))


def _send(*inputs: INPUT) -> None:
    """把若干个输入事件一次性发给系统。"""
    array = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise ctypes.WinError(ctypes.get_last_error())


def press_key(vk: int, extended: bool = False) -> None:
    """按一下（按下 + 抬起）某个虚拟键。"""
    flags = KEYEVENTF_EXTENDEDKEY if extended else 0
    _send(
        INPUT(
            type=INPUT_KEYBOARD,
            ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0),
        ),
        INPUT(
            type=INPUT_KEYBOARD,
            ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0),
        ),
    )


def scroll_down(clicks: int = 1) -> None:
    """向下滚动滚轮 clicks 格（mouseData 为负数是向下）。"""
    delta = (-WHEEL_DELTA * clicks) & 0xFFFFFFFF
    _send(
        INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(dx=0, dy=0, mouseData=delta, dwFlags=MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=0),
        )
    )


def stop_requested() -> bool:
    """F12 是否被按下（最高位为 1 表示当前处于按下状态）。"""
    return bool(user32.GetAsyncKeyState(VK_F12) & 0x8000)


def build_key_pool(*, digits: bool = False, functional: bool = False, nav: bool = False) -> list[tuple[int, bool, str]]:
    """随机按键的候选池：(虚拟键码, 是否扩展键, 显示名)。

    默认只有 26 个字母（小写 a-z），绝不发送 Ctrl / Alt / Shift / Win 等修饰键，
    所以不会触发任何组合快捷键。其余键类别需要显式开启。
    """
    pool: list[tuple[int, bool, str]] = [(ord(ch.upper()), False, ch) for ch in "abcdefghijklmnopqrstuvwxyz"]
    if digits:
        pool += [(ord(str(d)), False, str(d)) for d in range(10)]
    if functional:
        pool += [
            (0x20, False, "Space"),
            (0x0D, False, "Enter"),
            (0x09, False, "Tab"),
            (0x08, False, "Backspace"),
        ]
    if nav:
        pool += [
            (0x25, True, "Left"),
            (0x26, True, "Up"),
            (0x27, True, "Right"),
            (0x28, True, "Down"),
            (0x21, True, "PageUp"),
            (0x22, True, "PageDown"),
            (0x24, True, "Home"),
            (0x23, True, "End"),
            (0x2D, True, "Insert"),
            (0x2E, True, "Delete"),
        ]
    return pool


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="快速随机按键 + 不断向下滚轮")
    ap.add_argument("--key-interval", type=float, default=0.005, help="按键间隔秒数，默认 0.005（5ms）")
    ap.add_argument("--key-jitter", type=float, default=0.001, help="按键间隔的随机抖动幅度秒数，默认 0.001")
    ap.add_argument("--scroll-interval", type=float, default=0.30, help="滚轮间隔秒数，默认 0.30")
    ap.add_argument("--scroll-jitter", type=float, default=0.10, help="滚轮间隔的随机抖动幅度秒数，默认 0.10")
    ap.add_argument("--scroll-min", type=int, default=1, help="每次滚动的最少格数（默认 1）")
    ap.add_argument("--scroll-max", type=int, default=5, help="每次滚动的最多格数（默认 5）")
    ap.add_argument("--with-digits", action="store_true", help="按键池额外加入 0-9（默认只用字母）")
    ap.add_argument(
        "--with-functional",
        action="store_true",
        help="按键池额外加入 Space/Enter/Tab/Backspace（默认不加，这几个键容易触发页面行为）",
    )
    ap.add_argument(
        "--with-nav",
        action="store_true",
        help="按键池额外加入方向键/PgUp/PgDn/Home/End/Ins/Del（默认不加）",
    )
    ap.add_argument("--delay", type=float, default=3.0, help="开始前的倒计时秒数（默认 3）")
    ap.add_argument("--count", type=int, default=0, help="总共执行多少个动作后停止，0 表示一直跑（默认 0）")
    ap.add_argument("--dry-run", action="store_true", help="只统计不发送键鼠事件，用来测速")
    return ap.parse_args()


def main() -> None:
    args = parse_args()

    if args.key_interval <= 0:
        sys.exit("--key-interval 必须大于 0")
    if args.scroll_interval <= 0:
        sys.exit("--scroll-interval 必须大于 0")
    if args.key_jitter < 0 or args.scroll_jitter < 0:
        sys.exit("抖动幅度不能为负")
    if args.scroll_min < 1 or args.scroll_max < args.scroll_min:
        sys.exit("滚轮格数不合法：需要 1 <= scroll-min <= scroll-max")

    keys = build_key_pool(digits=args.with_digits, functional=args.with_functional, nav=args.with_nav)
    pool_desc = "字母 a-z"
    if args.with_digits:
        pool_desc += " + 数字 0-9"
    if args.with_functional:
        pool_desc += " + Space/Enter/Tab/Backspace"
    if args.with_nav:
        pool_desc += " + 方向键等导航键"
    key_lo = max(args.key_interval - args.key_jitter, 0.0005)
    key_hi = args.key_interval + args.key_jitter
    scr_lo = max(args.scroll_interval - args.scroll_jitter, 0.001)
    scr_hi = args.scroll_interval + args.scroll_jitter

    print("=" * 52)
    print("  快速随机按键 + 不断向下滚轮")
    print(f"  按键     : 约每 {args.key_interval * 1000:.1f} ms 一个（≈{1 / args.key_interval:.0f} 次/秒）")
    print(f"  滚轮     : 约每 {args.scroll_interval * 1000:.0f} ms 一次，每次 {args.scroll_min}~{args.scroll_max} 格")
    print(f"  按键池   : {pool_desc}（{len(keys)} 个键，不发任何修饰键）")
    print(f"  动作上限 : {'不限' if args.count == 0 else args.count}")
    if args.dry_run:
        print("  *** DRY-RUN：不会真的发送键鼠事件 ***")
    print("  停止方法 : F12（全局） 或 控制台 Ctrl+C")
    print("=" * 52)

    if args.delay > 0:
        print(f"{args.delay:g} 秒后开始，请切换到目标窗口……")
        for left in range(int(args.delay), 0, -1):
            print(f"  {left} ...", flush=True)
            time.sleep(1)

    # 把系统定时器精度提到 1ms，否则 Windows 下 sleep(0.005) 会被拉长到 ~15ms
    if winmm.timeBeginPeriod(1) != 0:
        print("警告：timeBeginPeriod(1) 失败，实际间隔可能偏大。")

    print("开始！按 F12 停止。\n")

    key_count = 0
    scroll_count = 0
    t0 = time.perf_counter()
    next_key = t0
    next_scroll = t0 + random.uniform(scr_lo, scr_hi)
    next_report = t0 + 1.0
    last_report_actions = 0
    last_report_time = t0

    try:
        while True:
            now = time.perf_counter()

            if now >= next_key:
                vk, extended, _name = random.choice(keys)
                if not args.dry_run:
                    press_key(vk, extended)
                key_count += 1
                # 用累加而不是 now + 间隔，避免节奏被拖慢（漂移）
                next_key = max(next_key + random.uniform(key_lo, key_hi), now)

            if now >= next_scroll:
                clicks = random.randint(args.scroll_min, args.scroll_max)
                if not args.dry_run:
                    scroll_down(clicks)
                scroll_count += 1
                next_scroll = max(now + random.uniform(scr_lo, scr_hi), next_scroll)

            total = key_count + scroll_count

            if now >= next_report:
                dt = now - last_report_time
                rate = (total - last_report_actions) / dt if dt > 0 else 0
                print(
                    f"按键 {key_count:>7}  滚轮 {scroll_count:>5}  "
                    f"当前速率 {rate:>6.0f} 动作/秒  已运行 {now - t0:>5.1f}s",
                    flush=True,
                )
                last_report_actions = total
                last_report_time = now
                next_report = now + 1.0

            if stop_requested():
                print("\n检测到 F12，停止。")
                break
            if args.count and total >= args.count:
                print(f"\n已完成 {args.count} 个动作，结束。")
                break

            sleep_for = min(next_key, next_scroll) - time.perf_counter()
            if sleep_for > 0:
                time.sleep(sleep_for)
            # sleep 若被拉长就直接补跑，不额外空转
    except KeyboardInterrupt:
        print("\n收到 Ctrl+C，停止。")
    finally:
        winmm.timeEndPeriod(1)

    elapsed = time.perf_counter() - t0
    total = key_count + scroll_count
    print(
        f"共发送 {total} 个动作（按键 {key_count} / 滚轮 {scroll_count}），"
        f"耗时 {elapsed:.1f}s，平均 {total / elapsed if elapsed > 0 else 0:.0f} 动作/秒。"
    )


if __name__ == "__main__":
    main()
