"""Extensiones de core (SPR-017): tipo array en contratos, lectores de bronze, read_metrics y save_figure."""

import json
import wave
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from sprsound_multiscale.core.contracts import ContractError, check
from sprsound_multiscale.core.layers import LayerIO
from sprsound_multiscale.core.lectores import LecturaError, leer_json, leer_wav
from sprsound_multiscale.core.runs import read_metrics, save_figure, write_metrics

PKG = "sprsound_multiscale"


def contract(options=None, **prop):
    senal = {"name": "senal", "logicalType": "array", **prop}
    if options is not None:
        senal["logicalTypeOptions"] = options
    return {"version": "1.0.0", "schema": [{"name": "t", "properties": [senal]}]}


def frame(*values):
    return pd.DataFrame({"senal": pd.Series(list(values), dtype="object")})


def write_wav(path, samples, channels=1, width=2, rate=8000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(np.asarray(samples, dtype=f"<i{width}").tobytes())
    return path


# ---------------------------------------------------------------- contratos: array
def test_array_accepts_lists_and_1d_numeric_arrays():
    df = frame([1, 2, 3], np.array([0.5, -0.5], dtype=np.float32), np.arange(4), [])
    report = check(df, contract())
    assert report.table_errors == []
    assert not report.bad_rows.any()


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        (np.zeros((2, 2)), "no es 1-D"),
        ([[1], [2, 3]], "no es 1-D"),
        (["a", "b"], "no es numérico"),
        ([True, False], "no es numérico"),
        ([1.0, None], "no es numérico"),
        ([1.0, float("nan")], "NaN o infinito"),
        (np.array([1.0, np.inf], dtype=np.float32), "NaN o infinito"),
        ("123", "no es lista"),
        (5, "no es lista"),
    ],
)
def test_array_flags_invalid_values_as_rows(value, reason):
    report = check(frame([1.0, 2.0], value), contract())
    assert report.table_errors == []
    assert report.row_errors[0] == ""
    assert reason in report.row_errors[1]


def test_array_respects_min_and_max_items():
    report = check(frame([], [1], [1, 2, 3], [1, 2, 3, 4]), contract({"minItems": 1, "maxItems": 3}))
    assert report.bad_rows.tolist() == [True, False, False, True]
    assert "menos de 1" in report.row_errors[0]
    assert "más de 3" in report.row_errors[3]


def test_array_nulls_only_fail_when_required():
    assert not check(frame([1], None), contract({"minItems": 1})).bad_rows.any()
    assert check(frame([1], None), contract(required=True)).bad_rows.tolist() == [False, True]


def test_array_column_with_scalar_dtype_invalidates_table():
    report = check(pd.DataFrame({"senal": [1.0, 2.0]}), contract())
    assert any("se esperaba array" in e for e in report.table_errors)


@pytest.mark.parametrize("prop", [{"options": {"minimum": 0}}, {"unique": True}])
def test_array_rejects_unsupported_options(prop):
    with pytest.raises(ContractError, match="no está soportad"):
        check(frame([1]), contract(**prop))


def test_existing_types_keep_rejecting_array_options():
    bad = {
        "version": "1.0.0",
        "schema": [{"name": "t", "properties": [{"name": "x", "logicalType": "integer", "logicalTypeOptions": {"minItems": 1}}]}],
    }
    with pytest.raises(ContractError, match="minItems"):
        check(pd.DataFrame({"x": [1]}), bad)


# ---------------------------------------------------------------- lectores
def test_leer_wav_returns_raw_float32_samples(tmp_path):
    samples = [-32768, -16384, 0, 1, 1000, 16384, 32767]  # media distinta de 0
    df = leer_wav(write_wav(tmp_path / "41186340_6.6_0_p3_3038.wav", samples))
    assert df.shape[0] == 1
    row = df.iloc[0]
    assert row["id_grabacion"] == "41186340_6.6_0_p3_3038"
    assert row["fs"] == 8000
    assert row["n_muestras"] == len(samples)
    assert row["senal"].dtype == np.float32
    np.testing.assert_array_equal(row["senal"], np.array(samples, dtype=np.float32) / 32768)
    assert row["senal"].min() == -1.0 and row["senal"].max() < 1.0
    assert row["senal"].mean() != 0  # sin centrar


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [({"channels": 2}, "se espera"), ({"width": 4}, "se espera"), ({"rate": 16000}, "se espera")],
)
def test_leer_wav_rejects_other_formats(tmp_path, kwargs, match):
    path = write_wav(tmp_path / "x.wav", [0, 1, 2, 3], **kwargs)
    with pytest.raises(LecturaError, match=match):
        leer_wav(path)


def test_leer_wav_rejects_git_lfs_pointer_and_garbage(tmp_path):
    pointer = tmp_path / "lfs.wav"
    pointer.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 12\n", encoding="utf-8")
    with pytest.raises(LecturaError, match="Git LFS"):
        leer_wav(pointer)
    garbage = tmp_path / "basura.wav"
    garbage.write_bytes(b"no es un wav")
    with pytest.raises(LecturaError, match="WAV legible"):
        leer_wav(garbage)


def test_leer_wav_rejects_truncated_file(tmp_path):
    path = write_wav(tmp_path / "t.wav", list(range(100)))
    path.write_bytes(path.read_bytes()[:-10])
    with pytest.raises(LecturaError, match="declara 100 muestras"):
        leer_wav(path)


def test_leer_json_returns_one_row(tmp_path):
    path = tmp_path / "a_1_0_p1_2.json"
    eventos = [{"start": "410", "end": "1594", "type": "Normal"}]
    path.write_text(json.dumps({"record_annotation": "Normal", "event_annotation": eventos}), encoding="utf-8")
    row = leer_json(path).iloc[0]
    assert (row["id_grabacion"], row["anotacion_grabacion"], row["anotacion_eventos"]) == ("a_1_0_p1_2", "Normal", eventos)


def test_leer_json_alternative_key_and_errors(tmp_path):
    alt = tmp_path / "alt.json"
    alt.write_text(json.dumps({"recording_annotation": "CAS", "event_annotation": []}), encoding="utf-8")
    assert leer_json(alt).iloc[0]["anotacion_grabacion"] == "CAS"
    missing = tmp_path / "sin.json"
    missing.write_text("{}", encoding="utf-8")
    assert leer_json(missing).iloc[0]["anotacion_grabacion"] is None
    for name, text, match in [
        ("roto.json", "{", "JSON legible"),
        ("lista.json", "[]", "objeto JSON"),
        ("ev.json", '{"event_annotation": 3}', "no es una lista"),
        ("dos.json", '{"record_annotation": "CAS", "recording_annotation": "DAS"}', "no coinciden"),
    ]:
        (tmp_path / name).write_text(text, encoding="utf-8")
        with pytest.raises(LecturaError, match=match):
            leer_json(tmp_path / name)


def test_readers_work_with_read_raw(sandbox):
    wav = write_wav(sandbox / "g1.wav", [0, 100, -100])
    ingest = LayerIO(f"{PKG}.ingestion.x")
    ingest.ingest(wav, source="audio", origin="prueba", license="CC0", synthetic=True)
    jsn = sandbox / "g1.json"
    jsn.write_text('{"record_annotation": "Normal", "event_annotation": []}', encoding="utf-8")
    ingest.ingest(jsn, source="anotaciones", origin="prueba", license="CC0", synthetic=True)
    io = LayerIO(f"{PKG}.transformations.x")
    audio = io.read_raw("audio", reader=leer_wav)
    notas = io.read_raw("anotaciones", reader=leer_json)
    assert audio["id_grabacion"].tolist() == notas["id_grabacion"].tolist() == ["g1"]
    assert audio.iloc[0]["n_muestras"] == 3 and audio["_source_file"].str.endswith("g1.wav").all()
    assert not check(audio[["senal"]], contract({"minItems": 1})).bad_rows.any()


# ---------------------------------------------------------------- runs
def test_read_metrics_round_trip(sandbox):
    written = write_metrics("cv", {"f1_macro": 0.5})
    record = read_metrics("cv")
    assert record["metrics"] == {"f1_macro": 0.5}
    assert record["run"] == written["run"]


def test_read_metrics_errors(sandbox):
    with pytest.raises(FileNotFoundError, match="no existe"):
        read_metrics("inexistente")
    with pytest.raises(ValueError, match="nombre inválido"):
        read_metrics("../project")
    path = sandbox / "reports" / "metrics" / "ajeno.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"metrics": {}}', encoding="utf-8")
    with pytest.raises(ValueError, match="write_metrics"):
        read_metrics("ajeno")


class FakeFigure:
    def __init__(self):
        self.calls = []

    def savefig(self, path, format=None):
        self.calls.append(format)
        path.write_bytes(b"\x89PNG\r\n\x1a\nfalso")


def test_save_figure_writes_png_with_provenance(sandbox):
    fig = FakeFigure()
    path = save_figure("principal_cv", fig)
    assert path == sandbox / "reports" / "figures" / "principal_cv.png"
    assert path.is_file() and fig.calls == ["png"]
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    assert len(meta["sha256"]) == 64 and {"commit", "seed", "synthetic_demo"} <= meta["run"].keys()


def test_save_figure_errors(sandbox):
    with pytest.raises(TypeError, match="savefig"):
        save_figure("x", object())
    with pytest.raises(ValueError, match="nombre inválido"):
        save_figure("sub/x", FakeFigure())
    lazy = FakeFigure()
    lazy.savefig = lambda path, format=None: None
    with pytest.raises(OSError, match="no creó"):
        save_figure("vacia", lazy)


def test_save_figure_does_not_import_matplotlib():
    import sprsound_multiscale.core.runs as runs

    assert "matplotlib" not in runs.__dict__
    assert "import matplotlib" not in Path(runs.__file__).read_text(encoding="utf-8")
