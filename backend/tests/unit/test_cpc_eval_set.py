"""Tests de las funciones puras de los guiones del conjunto de evaluacion CPC.

El conjunto decide si un cambio de la clasificacion mejora o empeora, asi que un
error silencioso aqui se propaga a todas las conclusiones. Se cubren las reglas
que clasifican los codigos esperados, la deduplicacion por familia, el reparto
por longitud y el calculo de las metricas.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from exel import run_cpc_eval
from exel.build_cpc_eval_set import (
    classify_codes,
    is_indexing,
    length_bucket,
    title_key,
)

# --- Reglas de codigos (build_cpc_eval_set) ---------------------------------


def test_indexing_scheme_is_decided_by_the_group_number():
    # La regla de #62 es numerica: serie 2000 en adelante. Nunca por el titulo,
    # porque la mayoria de esos grupos no lleva «index» en el suyo.
    assert is_indexing("H01L2224/48")
    assert is_indexing("F05B2270/331")
    assert is_indexing("H01L2000/00")  # primer grupo de la serie
    assert not is_indexing("H01L1999/00")  # ultimo grupo anterior
    assert not is_indexing("H01L24/48")
    assert not is_indexing("H02S40/32")
    assert not is_indexing("H01L")  # subclase sin grupo


def test_expected_codes_drop_indexing_schemes_and_legacy_uspc_collections():
    tecnicos, transversales = classify_codes(
        "H02S40/32; Y02E10/50; H01L2224/48; Y10S903/00; Y10T29/49; Y04S10/12"
    )
    assert tecnicos == ["H02S40/32"]
    assert transversales == ["Y02E10/50", "Y04S10/12"]


def test_expected_codes_are_normalized_deduplicated_and_order_preserving():
    tecnicos, transversales = classify_codes("H01L 31/05, f03d7/02;H01L31/05")
    assert tecnicos == ["H01L31/05", "F03D7/02"]
    assert transversales == []


def test_missing_cpc_column_yields_no_codes():
    assert classify_codes(None) == ([], [])
    assert classify_codes("   ") == ([], [])


# --- Estratos del conjunto (build_cpc_eval_set) -----------------------------


@pytest.mark.parametrize(
    ("tamano", "esperado"),
    [(0, "corto"), (599, "corto"), (600, "medio"), (1399, "medio"), (1400, "largo")],
)
def test_length_bucket_boundaries(tamano, esperado):
    assert length_bucket("x" * tamano) == esperado


def test_title_key_groups_the_same_invention_published_twice():
    # Una familia partida entre desarrollo y apartado contaminaria la medicion.
    assert title_key("Método de conversión fotovoltaica") == title_key(
        "METODO  DE CONVERSION, FOTOVOLTAICA."
    )
    assert title_key("Módulo fotovoltaico") != title_key("Módulo termosolar")


# --- Metricas (run_cpc_eval) ------------------------------------------------


def fake_index(codes, scores):
    """Catalogo e incrustaciones minimos: la primera dimension lleva la puntuacion."""
    catalog = SimpleNamespace(
        records=[SimpleNamespace(code=code) for code in codes],
        eligible_indexes=np.arange(len(codes), dtype=np.int32),
    )
    embeddings = np.zeros((len(codes), 3), dtype=np.float32)
    embeddings[:, 0] = scores
    return catalog, embeddings


class FakeService:
    """Mismo contrato que ClassificationService para lo que usa evaluate()."""

    def __init__(self, catalog, embeddings, recuperados):
        self._catalog = catalog
        self._embeddings = embeddings
        self._recuperados = recuperados

    def _load_index(self):
        return self._catalog, self._embeddings

    def retrieve(self, _texto, top_k):
        return [SimpleNamespace(code=code) for code in self._recuperados[:top_k]]


def caso(pn, esperados, texto="da igual"):
    return {
        "pn": pn,
        "seccion": esperados[0][0],
        "longitud": "medio",
        "split": "desarrollo",
        "texto_largo_es": texto,
        "cpc_tecnicos": esperados,
    }


def run_evaluate(monkeypatch, recuperados, esperados):
    catalog, embeddings = fake_index(
        ["H02S40/32", "H01L31/05", "F03D7/02", "B60L53/00"], [0.9, 0.8, 0.7, 0.6]
    )
    # El suelo de ruido muestrea 1000 codigos del indice real; aqui hay cuatro.
    monkeypatch.setattr(run_cpc_eval, "NOISE_SAMPLE_SIZE", 2)
    monkeypatch.setattr(run_cpc_eval, "encode_query", lambda _texto: [1.0, 0.0, 0.0])
    service = FakeService(catalog, embeddings, recuperados)
    casos = [caso("US1", esperados)]
    return run_cpc_eval.evaluate(service, casos, "es", "largo", "recuperacion")[0]


def test_recall_counts_only_the_first_five_returned_codes(monkeypatch):
    resultado = run_evaluate(
        monkeypatch,
        recuperados=[
            "G06N3/04",
            "A61B5/00",
            "H02S40/32",
            "B60L53/00",
            "G01R31/00",
            "H01L31/05",  # sexto: entra en recall@40 pero no en recall@5
        ],
        esperados=["H02S40/32", "H01L31/05", "F03D7/02"],
    )
    assert resultado.recall_40 == pytest.approx(2 / 3)
    assert resultado.recall_5 == pytest.approx(1 / 3)
    assert resultado.acierto_exacto
    assert resultado.acierto_subclase


def test_recall_5_is_divided_by_what_five_slots_can_hold(monkeypatch):
    # Con ocho codigos esperados y cinco puestos, acertar los cinco es el maximo
    # alcanzable: se puntua 1.0 y no 5/8, o ningun caso denso podria llegar a 1.
    esperados = [f"H01L31/0{i}" for i in range(8)]
    resultado = run_evaluate(monkeypatch, recuperados=esperados[:5], esperados=esperados)
    assert resultado.recall_5 == pytest.approx(1.0)


def test_right_neighbourhood_wrong_symbol_is_a_subclass_hit_only(monkeypatch):
    resultado = run_evaluate(
        monkeypatch, recuperados=["H01L31/18"], esperados=["H01L31/05"]
    )
    assert resultado.recall_5 == 0.0
    assert not resultado.acierto_exacto
    assert resultado.acierto_subclase


def test_display_codes_with_spaces_still_match_the_expected_ones(monkeypatch):
    # El catalogo devuelve «H01L 31/05» y el conjunto guarda «H01L31/05».
    resultado = run_evaluate(
        monkeypatch, recuperados=["H01L 31/05"], esperados=["H01L31/05"]
    )
    assert resultado.acierto_exacto


def test_noise_floor_ignores_codes_of_the_expected_subclasses():
    # El suelo tiene que ser ruido de verdad: si dejara dentro un vecino del caso
    # mediria señal y no fondo.
    catalog, _ = fake_index(
        ["H02S40/32", "H01L31/05", "F03D7/02", "B60L53/00"], [0.9, 0.8, 0.7, 0.6]
    )
    service = FakeService(catalog, None, [])
    scores = np.array([0.9, 0.8, 0.7, 0.6], dtype=np.float32)

    suelo, descartados = run_cpc_eval.noise_floor(
        service, scores, np.arange(4), ["H02S40/32"]
    )
    assert suelo == pytest.approx(0.8)
    assert descartados == 1


def test_noise_floor_without_any_unrelated_code_is_zero():
    catalog, _ = fake_index(["H02S40/32", "H02S10/00"], [0.9, 0.8])
    service = FakeService(catalog, None, [])
    scores = np.array([0.9, 0.8], dtype=np.float32)

    suelo, descartados = run_cpc_eval.noise_floor(
        service, scores, np.arange(2), ["H02S40/32"]
    )
    assert suelo == 0.0
    assert descartados == 2


# --- Carga del conjunto (run_cpc_eval) --------------------------------------


def test_development_split_never_returns_held_out_cases(tmp_path):
    # El apartado se mira una sola vez, al final. Que se colara en el split de
    # desarrollo lo inutilizaria sin dejar rastro.
    conjunto = tmp_path / "eval_set.jsonl"
    conjunto.write_text(
        '{"pn": "US1", "split": "desarrollo"}\n{"pn": "US2", "split": "apartado"}\n',
        encoding="utf-8",
    )
    assert [c["pn"] for c in run_cpc_eval.load_cases(conjunto, "desarrollo")] == ["US1"]
    assert [c["pn"] for c in run_cpc_eval.load_cases(conjunto, "apartado")] == ["US2"]
    assert len(run_cpc_eval.load_cases(conjunto, "todos")) == 2


def test_untranslated_case_stops_the_run_instead_of_measuring_empty_text():
    with pytest.raises(SystemExit, match="texto_largo_es"):
        run_cpc_eval.text_of({"pn": "US1", "texto_largo_es": ""}, "es", "largo")
