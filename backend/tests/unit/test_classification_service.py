import csv
import json
import logging
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.observability import MetricsRegistry
from app.services.classification_service import (
    ClassificationService,
    CpcIndexError,
)
from app.services.cpc_catalog import file_sha256
from app.services.embedding_service import EMBEDDING_DIM, MODEL_NAME
from app.services.gemini_client import GeminiQuotaExhaustedError, GeminiTimeoutError


def vector(value: float, axis: int = 0) -> np.ndarray:
    result = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    result[axis] = value
    return result


@pytest.fixture
def local_index(tmp_path):
    catalog_path = tmp_path / "titles.csv"
    rows = [
        ["F", "MECHANICAL ENGINEERING", "F", "", "", "", ""],
        ["F02", "COMBUSTION ENGINES", "F", "02", "", "", ""],
        ["F02D", "CONTROLLING COMBUSTION ENGINES", "F", "02", "D", "", ""],
        [
            "F02D41/00",
            "Electrical control of supply",
            "F",
            "02",
            "D",
            "41",
            "00",
        ],
        [
            "F02D41/0002",
            "Controlling intake air",
            "F",
            "02",
            "D",
            "41",
            "0002",
        ],
        [
            "F02D1/00",
            "Fuel injection control",
            "F",
            "02",
            "D",
            "1",
            "00",
        ],
    ]
    with catalog_path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(
            ["code", "title", "section", "class", "subclass", "group", "main_group"]
        )
        writer.writerows(rows)

    embeddings_path = tmp_path / "cpc_embeddings.npy"
    np.save(
        embeddings_path,
        np.asarray(
            [
                vector(0.1),
                vector(0.2),
                vector(1.1),
                vector(0.9),
                vector(1.0),
                vector(0.8),
            ],
            dtype=np.float32,
        ),
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "index_version": 1,
                "source_sha256": file_sha256(catalog_path),
                "row_count": len(rows),
                "model_name": MODEL_NAME,
            }
        ),
        encoding="utf-8",
    )
    return catalog_path, embeddings_path, manifest_path


def query_vector() -> list[float]:
    return vector(1.0).tolist()


def test_retrieve_orders_only_group_codes(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    service = ClassificationService(*local_index)

    candidates = service.retrieve("control electronico", top_k=2)

    assert [candidate.code for candidate in candidates] == [
        "F02D 41/0002",
        "F02D 41/00",
    ]
    assert candidates[0].classification_path[-1].code == "F02D 41/00"
    assert all("/" in candidate.code for candidate in candidates)
    assert isinstance(service._embeddings, np.memmap)


def test_missing_index_has_clear_error_and_safe_signal(tmp_path, caplog):
    metrics = MetricsRegistry()
    service = ClassificationService(
        catalog_path=tmp_path / "missing.csv",
        embeddings_path=tmp_path / "missing.npy",
        manifest_path=tmp_path / "missing.json",
        metrics=metrics,
    )

    with pytest.raises(CpcIndexError, match="Falta el artefacto CPC"):
        service.retrieve("motor")

    assert any(
        item["name"] == "cpc_index_loads_total"
        and item["labels"] == {"status": "unavailable"}
        for item in metrics.snapshot()["counters"]
    )
    assert "missing.csv" not in caplog.text


def test_changed_catalog_is_rejected(local_index):
    catalog_path, embeddings_path, manifest_path = local_index
    with catalog_path.open("a", encoding="utf-8") as target:
        target.write("\n")
    service = ClassificationService(catalog_path, embeddings_path, manifest_path)

    with pytest.raises(CpcIndexError, match="hash"):
        service.retrieve("motor")


def test_gemini_codes_are_limited_to_retrieved_candidates(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    response_text = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D41/0002",
                    "reason": "Usa control electronico.",
                    "confidence": "high",
                },
                {
                    "code": "G06N99/99",
                    "reason": "Codigo inventado.",
                    "confidence": "high",
                },
            ],
            "keywords": ["engine control", "sensor"],
        }
    )
    client = MagicMock()
    client.generate.return_value = response_text
    service = ClassificationService(*local_index, gemini_client=client)

    result = service.recommend("control electronico del motor", top_k=3)

    assert [item.code for item in result.recommended_codes] == ["F02D 41/0002"]
    assert result.recommended_codes[0].level == "subgroup"
    assert result.recommended_codes[0].classification_path[-1].code == "F02D 41/00"
    assert "G06N99/99" not in result.google_patents_query


def test_gemini_prompt_includes_selection_criteria_and_semantic_context(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.return_value = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D 41/0002",
                    "reason": "La descripcion respalda el control de admision.",
                    "confidence": "high",
                }
            ],
            "keywords": ["intake air control"],
        }
    )
    service = ClassificationService(*local_index, gemini_client=client)

    service.recommend("control electronico de admision de aire", top_k=3)

    prompt = client.generate.call_args.args[0]
    assert "Basa la seleccion en evidencia tecnica explicita" in prompt
    assert "Prefiere subgrupos especificos" in prompt
    assert "semantic_context" in prompt
    assert "Specific concept: Controlling intake air." in prompt


def test_fallback_when_gemini_quota_is_exhausted(local_index, monkeypatch, caplog):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.side_effect = GeminiQuotaExhaustedError("unavailable")
    metrics = MetricsRegistry()
    service = ClassificationService(
        *local_index,
        gemini_client=client,
        metrics=metrics,
    )

    result = service.recommend("control electronico e inyeccion", top_k=2)

    assert len(result.recommended_codes) == 2
    assert result.recommended_codes[0].code == "F02D 41/0002"
    assert "respaldo" in result.notes
    assert result.local_fallback is True
    assert "classification_fallback" in caplog.text
    assert "control electronico" not in caplog.text
    assert any(
        item["name"] == "provider_fallbacks_total"
        for item in metrics.snapshot()["counters"]
    )


def test_fallback_when_gemini_times_out(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.side_effect = GeminiTimeoutError("slow")
    service = ClassificationService(*local_index, gemini_client=client)

    result = service.recommend("control electronico", top_k=2)

    assert len(result.recommended_codes) == 2
    assert result.local_fallback is True


def test_fallback_when_gemini_returns_invalid_json(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.return_value = "not-json"
    service = ClassificationService(*local_index, gemini_client=client)

    result = service.recommend("control electronico", top_k=2)

    assert result.local_fallback is True


def test_unexpected_exception_is_not_hidden_by_fallback(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.side_effect = TypeError("internal bug")
    service = ClassificationService(*local_index, gemini_client=client)

    with pytest.raises(TypeError, match="internal bug"):
        service.recommend("control electronico", top_k=2)


def test_google_patents_query_template():
    query = ClassificationService.build_google_patents_query(
        ["F02D 41/00", "F02D 1/00"],
        ["engine control", "fuel injection"],
    )

    assert query == (
        '(F02D41/00 OR F02D1/00) '
        '("engine control" OR "fuel injection")'
    )


def test_gemini_prompt_asks_for_a_range_of_codes(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.return_value = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D 41/0002",
                    "reason": "Controla la admision de aire.",
                    "confidence": "high",
                }
            ],
            "keywords": ["intake air control"],
        }
    )
    service = ClassificationService(*local_index, gemini_client=client)

    service.recommend("control electronico de admision de aire", top_k=8)

    prompt = client.generate.call_args.args[0]
    assert "selecciona entre 5 y 8 codigos" in prompt
    assert "ordenados de mas a menos defendible" in prompt
    # Las reglas que empujaban a devolver 2-3 codigos no deben volver.
    assert "es mejor devolver pocos codigos precisos" not in prompt
    assert "usalo con moderacion" not in prompt


def test_prompt_minimum_never_exceeds_requested_top_k(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.return_value = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D 41/0002",
                    "reason": "Controla la admision de aire.",
                    "confidence": "high",
                }
            ],
            "keywords": ["intake air control"],
        }
    )
    service = ClassificationService(*local_index, gemini_client=client)

    service.recommend("control electronico", top_k=2)

    prompt = client.generate.call_args.args[0]
    assert "selecciona entre 2 y 2 codigos" in prompt


def test_prompt_forbids_padding_the_range_with_vague_codes(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.return_value = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D 41/0002",
                    "reason": "Controla la admision de aire.",
                    "confidence": "high",
                }
            ],
            "keywords": ["intake air control"],
        }
    )
    service = ClassificationService(*local_index, gemini_client=client)

    service.recommend("control electronico", top_k=8)

    prompt = client.generate.call_args.args[0]
    assert "Nunca rellenes el rango" in prompt
    assert "Solo puedes devolver codigos presentes en CANDIDATOS." in prompt
    assert "No inventes ni completes codigos fuera de la lista." in prompt


def test_recommendations_keep_the_order_returned_by_gemini(local_index, monkeypatch):
    """El orden es informacion: indica por donde cortar la lista."""
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    # Gemini devuelve el de menor retrieval_score primero, a proposito.
    client = MagicMock()
    client.generate.return_value = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D 1/00",
                    "reason": "Inyeccion de combustible.",
                    "confidence": "high",
                },
                {
                    "code": "F02D 41/0002",
                    "reason": "Admision de aire.",
                    "confidence": "medium",
                },
                {
                    "code": "F02D 41/00",
                    "reason": "Control electrico del suministro.",
                    "confidence": "low",
                },
            ],
            "keywords": ["fuel injection"],
        }
    )
    service = ClassificationService(*local_index, gemini_client=client)

    result = service.recommend("control del motor", top_k=8)

    assert [item.code for item in result.recommended_codes] == [
        "F02D 1/00",
        "F02D 41/0002",
        "F02D 41/00",
    ]
    assert [item.confidence for item in result.recommended_codes] == [
        "high",
        "medium",
        "low",
    ]


def test_low_confidence_codes_are_kept(local_index, monkeypatch):
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.return_value = json.dumps(
        {
            "recommended_codes": [
                {
                    "code": "F02D 41/0002",
                    "reason": "Admision de aire.",
                    "confidence": "low"
                },
                {
                    "code": "F02D 1/00",
                    "reason": "Inyeccion de combustible.",
                    "confidence": "low",
                },
            ],
            "keywords": ["engine control"],
        }
    )
    service = ClassificationService(*local_index, gemini_client=client)

    result = service.recommend("control del motor", top_k=8)

    assert len(result.recommended_codes) == 2
    assert all(item.confidence == "low" for item in result.recommended_codes)


def test_fallback_size_matches_the_target_minimum(monkeypatch, tmp_path):
    """El respaldo local no debe entregar una lista mas corta que el objetivo."""
    from app.services.classification_service import TARGET_MIN_CODES

    header = ["code", "title", "section", "class", "subclass", "group", "main_group"]
    rows = [
        ["F", "MECHANICAL ENGINEERING", "F", "", "", "", ""],
        ["F02", "COMBUSTION ENGINES", "F", "02", "", "", ""],
        ["F02D", "CONTROLLING COMBUSTION ENGINES", "F", "02", "D", "", ""],
    ]
    scores = [0.1, 0.1, 0.1]
    for position in range(8):
        rows.append(
            [
                f"F02D41/{position:04d}",
                f"Engine control variant {position}",
                "F",
                "02",
                "D",
                "41",
                f"{position:04d}",
            ]
        )
        scores.append(0.9 - position * 0.01)

    catalog_path = tmp_path / "titles.csv"
    with catalog_path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(header)
        writer.writerows(rows)
    embeddings_path = tmp_path / "cpc_embeddings.npy"
    np.save(
        embeddings_path,
        np.asarray([vector(score) for score in scores], dtype=np.float32),
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "index_version": 1,
                "source_sha256": file_sha256(catalog_path),
                "row_count": len(rows),
                "model_name": MODEL_NAME,
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    client = MagicMock()
    client.generate.side_effect = GeminiTimeoutError("sin respuesta")
    service = ClassificationService(
        catalog_path, embeddings_path, manifest_path, gemini_client=client
    )

    result = service.recommend("control del motor", top_k=8)

    assert result.local_fallback is True
    assert len(result.recommended_codes) == TARGET_MIN_CODES


# --- Esquemas de indexacion (#62) -------------------------------------------


def write_index(tmp_path, rows, vectors):
    catalog_path = tmp_path / "titles.csv"
    with catalog_path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(
            ["code", "title", "section", "class", "subclass", "group", "main_group"]
        )
        writer.writerows(rows)

    embeddings_path = tmp_path / "cpc_embeddings.npy"
    np.save(embeddings_path, np.asarray(vectors, dtype=np.float32))

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "index_version": 1,
                "source_sha256": file_sha256(catalog_path),
                "row_count": len(rows),
                "model_name": MODEL_NAME,
            }
        ),
        encoding="utf-8",
    )
    return catalog_path, embeddings_path, manifest_path


def test_retrieve_skips_indexing_schemes_even_when_they_score_highest(
    tmp_path, monkeypatch
):
    # El caso real: un esquema de indexacion de otra subclase gana por coseno a
    # los codigos que si son destinos de clasificacion.
    index = write_index(
        tmp_path,
        [
            ["E05Y2400/628", "Solar cells", "E", "05", "Y", "2400", "628"],
            ["H01L2224/48", "Wire connectors", "H", "01", "L", "2224", "48"],
            ["H02S40/32", "Electrical circuit arrangements", "H", "02", "S", "40", "32"],
            ["H01L31/05", "Photovoltaic modules", "H", "01", "L", "31", "05"],
        ],
        [vector(1.0), vector(0.95), vector(0.6), vector(0.5)],
    )
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    service = ClassificationService(*index)

    candidates = service.retrieve("modulo fotovoltaico", top_k=40)

    assert [candidate.code for candidate in candidates] == ["H02S 40/32", "H01L 31/05"]


def test_retrieve_is_empty_when_every_code_is_an_indexing_scheme(tmp_path, monkeypatch):
    index = write_index(
        tmp_path,
        [
            ["E05Y2400/628", "Solar cells", "E", "05", "Y", "2400", "628"],
            ["H01L2224/48", "Wire connectors", "H", "01", "L", "2224", "48"],
        ],
        [vector(1.0), vector(0.9)],
    )
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    service = ClassificationService(*index)

    assert service.retrieve("cualquier cosa", top_k=40) == []


def test_index_load_log_reports_how_many_codes_are_recommendable(
    local_index, monkeypatch, caplog
):
    # El recuento hace visible el filtro: si se ensancha por error, se nota aqui.
    monkeypatch.setattr(
        "app.services.classification_service.encode_query",
        lambda _: query_vector(),
    )
    service = ClassificationService(*local_index)

    with caplog.at_level(logging.INFO):
        service.retrieve("motor")

    evento = json.loads(
        next(line for line in caplog.messages if "cpc_index_load" in line)
    )
    assert evento["record_count"] == 6
    assert evento["eligible_count"] == 3
