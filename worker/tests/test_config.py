from pathlib import Path

from guitarra_worker.config import Settings


def test_lee_el_env(tmp_path, monkeypatch):
    for var in ("GUITAR_API_URL", "GUITAR_WORKER_TOKEN", "GUITAR_CACHE_DIR"):
        monkeypatch.delenv(var, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "GUITAR_API_URL=http://x:1\nGUITAR_WORKER_TOKEN=t0k\nGUITAR_CACHE_DIR="
        f"{tmp_path / 'c' / 'cache'}\nPOSTGRES_USER=ignorado\n",
        encoding="utf-8",
    )
    s = Settings(_env_file=env)
    assert (s.api_url, s.worker_token) == ("http://x:1", "t0k")
    assert s.cache_dir == tmp_path / "c" / "cache"
    assert s.logs_dir == tmp_path / "c" / "logs"


def test_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv("GUITAR_CACHE_DIR", raising=False)
    monkeypatch.delenv("GUITAR_WORKER_ID", raising=False)
    s = Settings(_env_file=tmp_path / "no-existe.env")
    assert s.cache_dir == Path.home() / "GuitarApp" / "cache"
    assert s.worker_id


def test_hf_home_por_defecto_bajo_los_modelos_del_worker(monkeypatch, tmp_path):
    monkeypatch.delenv("HF_HOME", raising=False)
    s = Settings(_env_file=None, cache_dir=tmp_path / "cache")
    assert s.hf_home_path == tmp_path / "models" / "huggingface"


def test_hf_home_se_puede_fijar_por_variable_de_entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    assert Settings(_env_file=None).hf_home_path == tmp_path / "hf"
