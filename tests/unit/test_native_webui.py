import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "hermes" / "run_native_webui.py"

def test_webui_environment_is_local_and_uses_gateway(tmp_path):
    spec = importlib.util.spec_from_file_location("native_webui", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    env = module.build_webui_env(tmp_path, "gateway-secret", "session-secret")
    assert env["OPENAI_API_BASE_URL"] == "http://127.0.0.1:8643/v1"
    assert env["OPENAI_API_KEY"] == "gateway-secret"
    assert env["WEBUI_SECRET_KEY"] == "session-secret"
    assert env["WEBUI_AUTH"] == "false"
    assert env["CORS_ALLOW_ORIGIN"] == "http://127.0.0.1:3000"
    assert env["ENABLE_PERSISTENT_CONFIG"] == "false"
    assert env["ENABLE_OLLAMA_API"] == "false"
    assert env["EMBEDDING_ENGINE"] == "openai"
    assert env["DATA_DIR"] == str(tmp_path / "data")
