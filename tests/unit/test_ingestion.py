"""Ingesta de SPRSound en bronze con una copia en miniatura de la estructura de la fuente (archivos inventados)."""

import json
import shutil
import subprocess

import pytest

from sprsound_multiscale.core.layers import manifest
from sprsound_multiscale.core.project import policy
from sprsound_multiscale.ingestion import ingest as ing

COMMIT = "0" * 40
CFG = {
    "repo_url": "https://github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound",
    "commit": COMMIT,
    "license": "CC BY 4.0",
    "folders": ["BioCAS2022/train2022_wav", "BioCAS2022/test2022_json"],
    "files": ["LICENSE"],
}
LAYOUT = {
    "BioCAS2022/train2022_wav/65058931_3.4_1_p2_1086.wav": b"RIFF-a",
    "BioCAS2022/train2022_wav/65058931_3.4_1_p1_1087.wav": b"RIFF-b",
    "BioCAS2022/test2022_json/inter_test_json/70000001_1.0_0_p1_1.json": b'{"x": 1}',
    "BioCAS2022/test2022_json/intra_test_json/70000002_2.0_1_p3_2.json": b'{"x": 2}',
    "LICENSE": b"CC BY 4.0",
    "README.md": b"no seleccionado",
}


@pytest.fixture
def source(tmp_path):
    base = tmp_path / "descarga"
    for name, content in LAYOUT.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_bytes(content)
    return base


def tree_for(base):
    return {"truncated": False, "tree": [{"path": name, "type": "blob", "sha": ing.git_blob_sha1(base / name)} for name in LAYOUT]}


def test_git_blob_sha1_matches_git(tmp_path):
    # valor de `printf 'hello\n' | git hash-object --stdin`
    path = tmp_path / "h"
    path.write_bytes(b"hello\n")
    assert ing.git_blob_sha1(path) == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_repeated_ingestion_does_not_change_manifest(sandbox, source):
    first = ing.ingest_sprsound(source, CFG, tree_for(source))
    before = json.dumps(manifest("bronze"), sort_keys=True)
    second = ing.ingest_sprsound(source, CFG, tree_for(source))
    assert json.dumps(manifest("bronze"), sort_keys=True) == before
    assert first == second
    assert first["files"] == 5


def test_manifest_records_real_source_commit_license_and_folder(sandbox, source):
    result = ing.ingest_sprsound(source, CFG, tree_for(source))
    files = manifest("bronze")["files"]
    assert len(files) == 5
    assert all(r["synthetic"] is False and r["license"] == "CC BY 4.0" for r in files.values())
    assert all(CFG["repo_url"] in r["origin"] and COMMIT in r["origin"] for r in files.values())
    assert {r["source"] for r in files.values()} == {
        "sprsound",
        "sprsound/BioCAS2022/train2022_wav",
        "sprsound/BioCAS2022/test2022_json/inter_test_json",
        "sprsound/BioCAS2022/test2022_json/intra_test_json",
    }
    assert result["per_folder"]["BioCAS2022/train2022_wav"] == 2
    # el nombre del archivo no se cambia
    assert any(key.endswith("/65058931_3.4_1_p2_1086.wav") for key in files)


def test_altered_file_never_reaches_bronze(sandbox, source):
    tree = tree_for(source)
    (source / "LICENSE").write_bytes(b"otra cosa")
    with pytest.raises(ing.SourceError, match="difieren 1"):
        ing.ingest_sprsound(source, CFG, tree)
    assert manifest("bronze")["files"] == {}


def test_incomplete_batch_never_reaches_bronze(sandbox, source):
    tree = tree_for(source)
    (source / "BioCAS2022/train2022_wav/65058931_3.4_1_p1_1087.wav").unlink()
    with pytest.raises(ing.SourceError, match="faltan 1"):
        ing.ingest_sprsound(source, CFG, tree)
    assert manifest("bronze")["files"] == {}


def test_missing_folder_is_an_error(sandbox, source):
    cfg = {**CFG, "folders": [*CFG["folders"], "BioCAS2023/test2023_wav"]}
    with pytest.raises(ing.SourceError, match="falta la carpeta"):
        ing.ingest_sprsound(source, cfg)
    assert manifest("bronze")["files"] == {}


def test_truncated_tree_is_rejected():
    with pytest.raises(ing.SourceError, match="truncado"):
        ing.expected_from_tree({"truncated": True, "tree": []}, [], [])


def test_sprsound_mode_requires_local_download(sandbox, monkeypatch):
    path = sandbox / "config" / "sources.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('mode = "demo"', 'mode = "sprsound"'), encoding="utf-8")
    monkeypatch.delenv("SPRSOUND_DIR", raising=False)
    with pytest.raises(ing.SourceError, match="SPRSOUND_DIR"):
        ing.run()


# --- SPR-018: la verificación contra el commit es obligatoria (ADR-002, decisión 3) ---


def configure_sprsound(sandbox):
    """sources.toml de la carpeta temporal en mode sprsound, con las carpetas y el commit de la copia en miniatura."""
    folders = ", ".join(f'"{f}"' for f in CFG["folders"])
    files = ", ".join(f'"{f}"' for f in CFG["files"])
    (sandbox / "config" / "sources.toml").write_text(
        f"""[ingestion]
mode = "sprsound"

[sprsound]
repo_url = "{CFG["repo_url"]}"
commit = "{COMMIT}"
license = "{CFG["license"]}"
local_dir_env = "SPRSOUND_DIR"
tree_listing_env = "SPRSOUND_TREE_JSON"
folders = [{folders}]
files = [{files}]
""",
        encoding="utf-8",
    )


def bronze_snapshot(sandbox):
    """Manifiesto de bronze y bytes de cada archivo de bronze de la carpeta temporal, para comparar antes y después."""
    base = sandbox / policy()["paths"]["bronze"]
    files = {p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()} if base.exists() else {}
    return json.dumps(manifest("bronze"), sort_keys=True), files


def write_tree(sandbox, source):
    path = sandbox / "arbol.json"
    path.write_text(json.dumps(tree_for(source)), encoding="utf-8")
    return path


def test_run_ingests_when_tree_listing_is_given(sandbox, source, monkeypatch):
    configure_sprsound(sandbox)
    monkeypatch.setenv("SPRSOUND_DIR", str(source))
    monkeypatch.setenv("SPRSOUND_TREE_JSON", str(write_tree(sandbox, source)))
    result = ing.run()
    assert result["files"] == 5 and result["verified_against_tree"] is True
    assert len(manifest("bronze")["files"]) == 5


def test_run_without_tree_listing_leaves_bronze_unchanged(sandbox, source, monkeypatch):
    # bronze con un lote previo verificado; luego la descarga cambia y se intenta reingerir sin listado del árbol
    configure_sprsound(sandbox)
    ing.ingest_sprsound(source, CFG, tree_for(source))
    before = bronze_snapshot(sandbox)
    assert len(manifest("bronze")["files"]) == 5 and len(before[1]) == 5
    (source / "LICENSE").write_bytes(b"contenido de otro commit")
    monkeypatch.setenv("SPRSOUND_DIR", str(source))
    monkeypatch.delenv("SPRSOUND_TREE_JSON", raising=False)
    with pytest.raises(ing.SourceError, match="SPRSOUND_TREE_JSON"):
        ing.run()
    assert bronze_snapshot(sandbox) == before


def test_run_with_missing_tree_file_leaves_bronze_unchanged(sandbox, source, monkeypatch):
    configure_sprsound(sandbox)
    before = bronze_snapshot(sandbox)
    monkeypatch.setenv("SPRSOUND_DIR", str(source))
    monkeypatch.setenv("SPRSOUND_TREE_JSON", str(sandbox / "no_existe.json"))
    with pytest.raises(ing.SourceError, match="no existe el listado"):
        ing.run()
    assert bronze_snapshot(sandbox) == before
    assert manifest("bronze")["files"] == {}


def test_run_with_malformed_tree_file_is_an_error(sandbox, source, monkeypatch):
    configure_sprsound(sandbox)
    bad = sandbox / "arbol.json"
    bad.write_text('{"sha": "x"}', encoding="utf-8")
    monkeypatch.setenv("SPRSOUND_DIR", str(source))
    monkeypatch.setenv("SPRSOUND_TREE_JSON", str(bad))
    with pytest.raises(ing.SourceError, match="forma de git/trees"):
        ing.run()
    assert manifest("bronze")["files"] == {}


def test_ingest_sprsound_without_tree_listing_is_an_error(sandbox, source):
    with pytest.raises(ing.SourceError, match="obligatoria"):
        ing.ingest_sprsound(source, CFG)
    assert manifest("bronze")["files"] == {}


def git_commit_all(folder):
    """Convierte la copia en miniatura en un repositorio git con un commit; devuelve su HEAD."""
    quiet = {"capture_output": True, "text": True, "check": True}
    identity = ["-c", "user.name=prueba", "-c", "user.email=prueba@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q", str(folder)], **quiet)
    subprocess.run(["git", "-C", str(folder), "add", "-A"], **quiet)
    subprocess.run(["git", "-C", str(folder), *identity, "commit", "-q", "-m", "miniatura"], **quiet)
    return subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], **quiet).stdout.strip()


@pytest.mark.skipif(shutil.which("git") is None, reason="git no está instalado")
def test_download_at_another_commit_never_reaches_bronze(sandbox, source):
    head = git_commit_all(source)
    assert head != COMMIT
    with pytest.raises(ing.SourceError, match="no en el configurado"):
        ing.ingest_sprsound(source, CFG, tree_for(source))
    assert manifest("bronze")["files"] == {}
    # con el commit correcto la misma descarga sí entra
    assert ing.ingest_sprsound(source, {**CFG, "commit": head}, tree_for(source))["files"] == 5
