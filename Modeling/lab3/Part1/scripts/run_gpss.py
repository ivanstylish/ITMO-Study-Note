"""Run prepared cases with GPSS World Student 5.2.2 on Windows."""

import argparse
import ctypes as ct
import hashlib
import json
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes as win
from pathlib import Path

from prepare import ROOT

ENGINE_SHA256 = 'caaa232b24ef895b8590b2bb7cbe07813635d4b2bdb59dafdfa2af91a9b7efbb'


def report_text(blob):
    marker = b'GPSS World Simulation Report'
    start = blob.index(marker, blob.index(b'{\\rtf'))
    raw = blob[start:].decode('ascii')
    raw = raw.rsplit('}', 1)[0]
    return (re.sub(r'\\[a-z]+-?\d* ?', '', raw.replace('\\par', '\n').replace('\\tab', '\t'))
            .replace('\r', '').replace('\\{', '{').replace('\\}', '}'))


def model_object(header, source):
    body = (source.decode('ascii').replace('\\', '\\\\').replace('{', '\\{').replace('}', '\\}')
            .replace('\r\n', '\n').replace('\n', '\\par\r\n'))
    return header + ('{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Courier New;}}\r\n'
                     '\\pard\\f0\\fs20 ' + body + '\\par\r\n}\r\n\0').encode('ascii')


def windows_for(pid):
    handles = []

    @ct.WINFUNCTYPE(win.BOOL, win.HWND, win.LPARAM)
    def enum(hwnd, _):
        process_id = win.DWORD()
        USER.GetWindowThreadProcessId(hwnd, ct.byref(process_id))
        if process_id.value == pid:
            handles.append(hwnd)
        return True

    USER.EnumWindows(enum, 0)
    return handles


def title(hwnd):
    buffer = ct.create_unicode_buffer(500)
    USER.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def diagnostics(pid):
    parts = []

    @ct.WINFUNCTYPE(win.BOOL, win.HWND, win.LPARAM)
    def read(hwnd, _):
        name, content = ct.create_unicode_buffer(80), ct.create_unicode_buffer(17000)
        USER.GetClassNameW(hwnd, name, len(name))
        if name.value.startswith(('RichEdit', 'Static', 'msctls_statusbar')):
            result = ct.c_size_t()
            USER.SendMessageTimeoutW(hwnd, 0xD, len(content), ct.addressof(content), 2, 300, ct.byref(result))
            if content.value:
                parts.append(content.value)
        return True

    for hwnd in windows_for(pid):
        parts.append(title(hwnd))
        USER.EnumChildWindows(hwnd, read, 0)
    return '\n\n'.join(parts)


def execute(engine, header, root, run, timeout):
    name = run['run']
    source_path = root/'runs'/name/(name+'.txt')
    source = source_path.read_bytes()
    if hashlib.sha256(source).hexdigest() != run['model_sha256']:
        raise ValueError(f'{name}: source does not match manifest')
    exports = root/'reports'/name
    if all((exports/f'n{n}.txt').is_file() for n in run['sizes']):
        return len(run['sizes'])
    native = source_path.parent/'native'
    native.mkdir(exist_ok=True)
    previous = set(native.glob('*.gpr'))
    model = native/(name+'.gps')
    model.write_bytes(model_object(header, source + b'EXIT 1\r\n'))
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    p = subprocess.Popen([str(engine), str(model)], cwd=native, startupinfo=startup)
    end_time = time.monotonic() + timeout
    try:
        while time.monotonic() < end_time:
            main = next((h for h in windows_for(p.pid) if title(h).startswith('GPSS World - ')), None)
            if main:
                USER.PostMessageW(main, 0x111, 32877, 0)  # Command > Create Simulation in 5.2.2.
                break
            time.sleep(0.05)
        while time.monotonic() < end_time:
            candidates = sorted(set(native.glob('*.gpr'))-previous, key=lambda x: int(x.name.split('.')[-2]))
            if len(candidates) == len(run['sizes']):
                try:
                    raw_reports = [f.read_bytes() for f in candidates]
                    texts = [report_text(b) for b in raw_reports if b.endswith(b'\0')]
                    if len(texts) == len(candidates):
                        break
                except (OSError, ValueError):
                    pass
            time.sleep(0.07)
        else:
            (native/'diagnostics.txt').write_text(diagnostics(p.pid), encoding='utf-8')
            raise RuntimeError(f'{name}: GPSS reports incomplete, exit={p.poll()}. See {native / "diagnostics.txt"}')
        exports.mkdir(parents=True, exist_ok=True)
        for n, file, text in zip(run['sizes'], candidates, texts):
            (exports/f'n{n}.txt').write_text(text, encoding='utf-8')
            shutil.copy2(file, exports/f'n{n}.gpr')
        return len(texts)
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=5)


def main():
    global USER
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('engine', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--timeout', type=float, default=40)
    args = parser.parse_args()
    engine = args.engine.resolve()
    if hashlib.sha256(engine.read_bytes()).hexdigest() != ENGINE_SHA256:
        parser.error('Expected GPSS World Student 5.2.2 executable')
    USER = ct.WinDLL('user32')
    USER.SendMessageTimeoutW.argtypes = [win.HWND, win.UINT, win.WPARAM, win.LPARAM,
                                        win.UINT, win.UINT, ct.POINTER(ct.c_size_t)]
    payload = json.loads(args.manifest.read_bytes())
    root = args.manifest.resolve().parent.parent
    header = (ROOT.parent/'smo GGKE.gps').read_bytes().split(b'{\\rtf', 1)[0]
    runs = payload['runs'][:args.limit]
    count = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for index, n in enumerate(pool.map(lambda run: execute(engine, header, root, run, args.timeout), runs), 1):
            count += n
            if index == len(runs) or index % 20 == 0:
                print(f'{index}/{len(runs)} cases, {count} GPSS Standard Reports', flush=True)


if __name__ == '__main__':
    main()
