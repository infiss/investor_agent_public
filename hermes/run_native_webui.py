"""Single-user Windows demo: Open WebUI + Hermes + reports, without Docker."""
from __future__ import annotations
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".webui-local"
PROFILE = Path(os.environ["LOCALAPPDATA"]) / "hermes" / "profiles" / "kquantpub"

def build_webui_env(local: Path, gateway_key: str, session_secret: str) -> dict:
    env = dict(os.environ)
    env.update({
        "DATA_DIR": str(local / "data"),
        "HF_HOME": str(local / "hf-cache"),
        "XDG_CACHE_HOME": str(local / "cache"),
        "OPENAI_API_BASE_URL": "http://127.0.0.1:8643/v1",
        "OPENAI_API_KEY": gateway_key,
        "WEBUI_SECRET_KEY": session_secret,
        "WEBUI_AUTH": "false",
        "CORS_ALLOW_ORIGIN": "http://127.0.0.1:3000",
        "ENABLE_PERSISTENT_CONFIG": "false",
        "ENABLE_OLLAMA_API": "false",
        # Chat-only demo: the local model downloader is unnecessary.
        # File/RAG embeddings are not configured against the Hermes chat gateway.
        "EMBEDDING_ENGINE": "openai",
        "ENABLE_TITLE_GENERATION": "false",
        "ENABLE_TAGS_GENERATION": "false",
        "ENABLE_FOLLOW_UP_GENERATION": "false",
        "ENABLE_AUTOCOMPLETE_GENERATION": "false",
        "ENABLE_EVALUATION_ARENA_MODELS": "false",
        "ENABLE_WEB_SEARCH": "false",
        "ENABLE_CODE_EXECUTION": "false",
        "ENABLE_CODE_INTERPRETER": "false",
        "DO_NOT_TRACK": "true",
        "ANONYMIZED_TELEMETRY": "false",
        "WEBUI_BANNERS": json.dumps([{
            "id": "kquant-disclaimer", "type": "warning", "title": "",
            "content": "본 정보는 과거 데이터에 기반한 분석 자료이며 투자 권유가 아닙니다. 매매 판단과 그 결과의 책임은 이용자에게 있습니다. 이 에이전트는 종목을 추천하지 않습니다.",
            "dismissible": False, "timestamp": 1794528000,
        }], ensure_ascii=False),
    })
    return env

def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0

def get(url: str, key: str | None = None):
    headers = {"Authorization": "Bearer " + key} if key else {}
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=5) as response:
        return json.load(response)

def wait_for(label, check, processes, seconds=180):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for name, proc in processes:
            if proc.poll() is not None:
                raise RuntimeError(f"{name} 종료됨 (code {proc.returncode}). 로그: {LOCAL / (name + '.log')}")
        try:
            if check():
                print(f"{label} 준비 완료", flush=True)
                return
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(2)
    raise RuntimeError(f"{label} 시작 시간 초과. 로그: {LOCAL}")

def main():
    LOCAL.mkdir(exist_ok=True)
    (LOCAL / "data").mkdir(exist_ok=True)
    values = dotenv_values(PROFILE / ".env")
    key = values.get("API_SERVER_KEY")
    if not key or not values.get("OPENAI_API_KEY"):
        raise RuntimeError("kquantpub 프로필의 OpenAI 또는 게이트웨이 키가 없습니다.")
    executable = LOCAL / "venv" / "Scripts" / "open-webui.exe"
    if not executable.exists():
        raise RuntimeError("Open WebUI 설치를 찾을 수 없습니다: " + str(executable))
    hermes = shutil.which("hermes")
    if not hermes:
        candidate = Path(os.environ["LOCALAPPDATA"]) / "hermes" / "hermes-agent" / ".hermes" / "bin" / "hermes.exe"
        hermes = str(candidate) if candidate.exists() else None
    if not hermes:
        raise RuntimeError("hermes 실행 파일을 찾을 수 없습니다.")
    secret_file = LOCAL / "webui-session-secret"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    session_secret = secret_file.read_text(encoding="utf-8").strip()
    children = []
    handles = []
    def start(name, args, env=None, cwd=None):
        log = (LOCAL / (name + ".log")).open("a", encoding="utf-8")
        handles.append(log)
        proc = subprocess.Popen(args, cwd=cwd or ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        children.append((name, proc))
    try:
        if not port_open(8643):
            start("gateway", [hermes, "-p", "kquantpub", "gateway", "run"])
        wait_for("Hermes", lambda: any(x.get("id") == "kquantpub" for x in get("http://127.0.0.1:8643/v1/models", key).get("data", [])), children)
        if not port_open(8650):
            reports = ROOT / "dataset" / "reports"
            reports.mkdir(parents=True, exist_ok=True)
            start("reports", [sys.executable, "-m", "http.server", "8650", "--bind", "127.0.0.1", "--directory", str(reports)])
        wait_for("리포트 서버", lambda: port_open(8650), children)
        if port_open(3000):
            raise RuntimeError("포트 3000이 이미 사용 중입니다. 기존 서비스를 확인하세요.")
        start("webui", [str(executable), "serve", "--host", "127.0.0.1", "--port", "3000"], build_webui_env(LOCAL, key, session_secret), LOCAL)
        wait_for("Open WebUI", lambda: get("http://127.0.0.1:3000/health").get("status") is True, children, 300)
        print("\nhttp://127.0.0.1:3000  — 모델 kquantpub 선택", flush=True)
        print("로컬 1인용, 외부에 공개하지 마세요. 종료하려면 이 창에서 Ctrl+C", flush=True)
        webbrowser.open("http://127.0.0.1:3000")
        while True:
            for name, proc in children:
                if proc.poll() is not None:
                    raise RuntimeError(f"{name} 종료됨 (code {proc.returncode})")
            time.sleep(2)
    finally:
        for name, proc in reversed(children):
            if proc.poll() is None:
                proc.terminate()
        for name, proc in reversed(children):
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired: proc.kill()
        for handle in handles: handle.close()

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: print("종료했습니다.")
    except Exception as exc:
        print(f"실행 실패: {exc}", file=sys.stderr)
        sys.exit(1)
