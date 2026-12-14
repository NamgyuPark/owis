#!/usr/bin/env python3
"""Local workshop screen.

With no adapter, jobs are a preview (Panamera 970 oil reset and scan use the
built-in simulator). When a CANable appears, the server opens it, reads the VIN,
and — once data/<line>.json exists for that car — sends the job through
owis-cli --slcan. The synthetic demo pack is never used on a real bus.
"""
import glob
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import catalog
import slcan

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(ROOT)
STATIC = os.path.join(ROOT, "static")
CLI = os.path.join(REPO, "build", "owis-cli")
DEMO = os.path.join(ROOT, "demo")
DATA = os.path.join(REPO, "data")

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
}

BUS = threading.Lock()
CACHE = {"at": 0.0, "ports": (), "state": None}
PROBE_EVERY = 3.0


def adapter_ports():
    found = []
    for pattern in ("/dev/cu.usbmodem*", "/dev/cu.usbserial*", "/dev/cu.wchusbserial*", "/dev/tty.usbmodem*"):
        found.extend(glob.glob(pattern))
    extra = os.environ.get("OWIS_SLCAN_PORT", "")
    if extra and os.path.exists(extra):
        found.append(extra)
    return tuple(sorted(set(found)))


def pack_file(line_id):
    for name in (line_id + ".json", line_id + "_de.json"):
        path = os.path.join(DATA, name)
        if os.path.isfile(path):
            return path
    return ""


def line_for_type(model):
    if not model:
        return None
    for line in catalog.LINES:
        if model in line["vin"]:
            return line
    return None


def empty_link(ports, note):
    return {
        "adapter": False,
        "ports": list(ports),
        "port": ports[0] if ports else "",
        "cli": os.path.isfile(CLI),
        "mode": "demo",
        "vin": "",
        "model": "",
        "year": 0,
        "vehicleId": "",
        "vehicleTitle": "",
        "pack": False,
        "busy": False,
        "note": note,
    }


def probe(port):
    try:
        vin = slcan.read_vin(port)
    except OSError as err:
        state = empty_link((port,), "포트 %s 를 열 수 없습니다 (%s)." % (port, err.strerror or err))
        state["port"] = port
        return state
    model = slcan.vin_model_type(vin)
    year = slcan.vin_model_year(vin)
    line = line_for_type(model)
    pack = pack_file(line["id"]) if line else ""
    if not vin:
        note = "어댑터 %s 가 500 kbit/s로 열렸습니다. 차대번호 응답이 없습니다. 점화 ON, 엔진 OFF로 두세요." % port
        mode = "adapter"
    elif not line:
        note = "차대번호 %s (차종 %s) 를 읽었습니다. 이 프로젝트에 그 차종 팩이 없습니다." % (vin, model or "?")
        mode = "adapter"
    elif not pack:
        note = "차대번호 %s, %s %s. data/%s.json 이 없어 진단 루틴은 보내지 않습니다. PIWIS 데이터로 팩을 만들면 이 화면이 차량으로 실행합니다." % (
            vin, line["title"], year or "", line["id"])
        mode = "adapter"
    elif line["can"] == 0:
        note = "%s 는 K-line 차종입니다. CANable로는 제어기에 닿지 않습니다." % line["title"]
        mode = "adapter"
    else:
        note = "실차 연결. %s %s, VIN %s. 작업은 %s 로 전송됩니다." % (line["title"], year or "", vin, os.path.basename(pack))
        mode = "live"
    return {
        "adapter": True,
        "ports": [port],
        "port": port,
        "cli": os.path.isfile(CLI),
        "mode": mode,
        "vin": vin,
        "model": model,
        "year": year,
        "vehicleId": line["id"] if line else "",
        "vehicleTitle": line["title"] if line else "",
        "pack": bool(pack) and mode == "live",
        "busy": False,
        "note": note,
    }


def link_status(fresh=False):
    ports = adapter_ports()
    now = time.time()
    with BUS:
        same = CACHE["ports"] == ports and CACHE["state"] is not None
        if same and not fresh and now - CACHE["at"] < PROBE_EVERY:
            state = dict(CACHE["state"])
            state["ports"] = list(ports)
            return state
        if not ports:
            state = empty_link((), "어댑터가 없습니다. 서비스 실행은 미리보기이거나 Panamera 970 시뮬레이터입니다.")
            CACHE.update(at=now, ports=ports, state=state)
            return dict(state)
    # The VIN read holds the bus. Do it outside the cache update so a long probe
    # does not nest, but still exclusive with a job.
    with BUS:
        try:
            state = probe(ports[0])
        except Exception as err:
            state = empty_link(ports, "어댑터 확인 중 오류: %s" % err)
            state["port"] = ports[0]
        state["ports"] = list(ports)
        CACHE.update(at=time.time(), ports=ports, state=state)
        return dict(state)


def run_sim(args):
    if not os.path.isfile(CLI):
        return 127, "owis-cli가 없습니다.\n  c++ -std=c++17 -O2 -Isrc src/cli.cpp -o build/owis-cli\n"
    out = os.path.join(DEMO, "out")
    os.makedirs(out, exist_ok=True)
    cmd = [CLI, "--data", DEMO, "--demo", "--yes", "--out", out] + args
    return _run(cmd, 40)


def run_live(port, args, timeout):
    if not os.path.isfile(CLI):
        return 127, "owis-cli가 없습니다. 실차 전송을 하지 않았습니다.\n"
    out = os.path.join(DATA, "out")
    os.makedirs(out, exist_ok=True)
    cmd = [CLI, "--data", DATA, "--slcan", port, "--yes", "--out", out] + args
    return _run(cmd, timeout)


def _run(cmd, timeout):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "응답이 %d초 안에 끝나지 않았습니다.\n" % timeout
    text = (done.stdout or "") + (("\n" + done.stderr) if done.stderr else "")
    return done.returncode, text


def preview(line, job, inputs):
    names = ", ".join("%s=%s" % (k, v) for k, v in inputs.items()) if inputs else "추가 입력 없음"
    steps = "\n".join("  %d. %s" % (i + 1, s) for i, s in enumerate(job["steps"]))
    return (
        "[미리보기] 어댑터가 없어 차량으로 프레임을 보내지 않았습니다.\n"
        "차종  %s (%s)\n작업  %s\n설명  %s\n입력  %s\n절차\n%s\n주의  %s\n"
        "[미리보기 완료]\n"
        % (line["title"], line["id"], job["ko"], job["desc"], names, steps, job["safety"])
    )


def live_args(job, inputs):
    args = []
    for field in job.get("inputs") or []:
        val = inputs.get(field["id"], "")
        if field["type"] == "select":
            opts = field["options"]
            args.append(str(opts.index(val) if val in opts else 0))
        else:
            args.append("" if val is None else str(val))
    return args


def perform(body):
    line = catalog.BY_LINE.get(body.get("line") or "")
    job_id = body.get("job") or ""
    inputs = body.get("inputs") or {}
    if not isinstance(inputs, dict):
        inputs = {}
    if line is None:
        return {"ok": False, "mode": "preview", "log": "차종을 고르세요.\n"}
    link = link_status(False)
    if link["adapter"]:
        return perform_live(link, line, job_id, inputs)
    if job_id == "scan" and line["id"] == "G1":
        code, text = run_sim(["scan"])
        return {"ok": code == 0, "mode": "simulator", "log":
                "[시뮬레이터] 내장 Panamera 970이 응답했습니다. 실차에는 아무것도 보내지 않았습니다.\n" + text}
    if job_id == "scan":
        return {"ok": True, "mode": "preview", "log":
                "[미리보기] %s 스캔은 데이터 팩이 있어야 제어기 %d개의 고장 기억을 읽습니다. 요청을 보내지 않았습니다.\n"
                % (line["title"], line["ecu"])}
    job = catalog.BY_JOB.get(job_id)
    if job is None:
        return {"ok": False, "mode": "preview", "log": "없는 작업입니다.\n"}
    if line["id"] not in job["lines"]:
        return {"ok": False, "mode": "preview", "log": "%s에는 '%s' 작업이 없습니다.\n" % (line["title"], job["ko"])}
    if line["id"] == "G1" and job_id == "oil_service_reset":
        code, text = run_sim(["--vehicle", "G1", "job", "oil_service_reset"])
        return {"ok": code == 0, "mode": "simulator", "log":
                "[시뮬레이터] Panamera 970 계기판이 오일 리셋에 응답했습니다. 실차에는 전송하지 않았습니다.\n" + text}
    log = preview(line, job, {k: v for k, v in inputs.items() if v not in ("", None)})
    if line.get("note"):
        log += line["note"] + "\n"
    return {"ok": True, "mode": "preview", "log": log}


def perform_live(link, line, job_id, inputs):
    if not link["vin"]:
        return {"ok": False, "mode": "adapter", "log":
                "[실차 대기] 어댑터는 열려 있습니다. 차량이 차대번호에 응답하지 않아 작업을 보내지 않았습니다.\n" + link["note"] + "\n"}
    if link["vehicleId"] != line["id"]:
        who = link["vehicleTitle"] or link["model"] or "알 수 없는 차종"
        return {"ok": False, "mode": "adapter", "log":
                "[전송 안 함] 연결된 차는 %s (VIN %s)입니다. 화면은 %s 입니다. 다른 차의 작업을 이 차로 보내지 않았습니다.\n"
                % (who, link["vin"], line["title"])}
    if not link["pack"]:
        return {"ok": False, "mode": "adapter", "log":
                "[전송 안 함] VIN %s 는 읽었습니다. data/%s.json 이 없어 루틴은 보내지 않았습니다.\n%s\n"
                % (link["vin"], line["id"], link["note"])}
    if line["can"] == 0:
        return {"ok": False, "mode": "adapter", "log": "[전송 안 함] %s\n" % link["note"]}
    head = "[실차] %s VIN %s → %s\n" % (link["port"], link["vin"], link["vehicleTitle"])
    with BUS:
        if job_id == "scan":
            code, text = run_live(link["port"], ["--vehicle", line["id"], "scan"], 180)
        else:
            job = catalog.BY_JOB.get(job_id)
            if job is None:
                return {"ok": False, "mode": "live", "log": head + "없는 작업입니다.\n"}
            if line["id"] not in job["lines"]:
                return {"ok": False, "mode": "live", "log": head + "이 차종에 없는 작업입니다.\n"}
            code, text = run_live(link["port"], ["--vehicle", line["id"], "job", job_id] + live_args(job, inputs), 90)
        CACHE["at"] = 0.0
    return {"ok": code == 0, "mode": "live", "log": head + text}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[web] " + (fmt % args))

    def send_json(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/catalog":
            self.send_json(200, {"lines": catalog.LINES, "jobs": catalog.JOBS})
            return
        if parsed.path == "/api/link":
            fresh = "fresh" in parse_qs(parsed.query)
            self.send_json(200, link_status(fresh))
            return
        path = "/index.html" if parsed.path == "/" else parsed.path
        file_path = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not file_path.startswith(STATIC) or not os.path.isfile(file_path):
            self.send_error(404)
            return
        ext = os.path.splitext(file_path)[1]
        data = open(file_path, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if urlparse(self.path).path != "/api/run":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self.send_json(400, {"ok": False, "mode": "preview", "log": "요청 형식이 잘못되었습니다.\n"})
            return
        self.send_json(200, perform(body))


def main():
    port = int(os.environ.get("OWIS_WEB_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("OWIS workshop UI  http://127.0.0.1:%d/" % port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
