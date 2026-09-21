"""Mide la clasificacion CPC contra el conjunto de evaluacion congelado.

Dos fases:

    recuperacion  solo embeddings locales. Sin red, sin Supabase y sin cuota de
                  Gemini. Es la que se usa para medir cada cambio del dia a dia.
    completa      anade la seleccion de Gemini. Consume una llamada por caso y
                  por variante de texto, asi que nunca se ejecuta por defecto.

Dos particiones:

    desarrollo    los 35 casos con los que se optimiza. Es el valor por defecto.
    apartado      los 15 casos reservados. Se ejecutan una sola vez, al final,
                  para comprobar que la mejora fue real y no ajuste al conjunto.

Uso:
    python exel/run_cpc_eval.py
    python exel/run_cpc_eval.py --idioma en --variante corto
    python exel/run_cpc_eval.py --fase completa --split apartado
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.classification_service import (  # noqa: E402
    GEMINI_CANDIDATE_COUNT,
    ClassificationService,
)
from app.services.embedding_service import encode_query  # noqa: E402

DEFAULT_SET = BACKEND_DIR / "data" / "cpc_eval" / "eval_set.jsonl"
DEFAULT_DETAIL = BACKEND_DIR / "data" / "cpc_eval" / "ultima_corrida.json"

# Muestra base del suelo de ruido. De cada caso se descartan ademas los codigos
# que comparten subclase con sus esperados, para que el suelo sea ruido de verdad.
NOISE_SAMPLE_SIZE = 1000
NOISE_SEED = 20260919
TOP_K_FINAL = 5


@dataclass
class CaseResult:
    pn: str
    seccion: str
    longitud: str
    ventanas: int
    max_score: float
    suelo_ruido: float
    descartados_del_ruido: int
    recall_40: float
    acierto_exacto: bool
    acierto_subclase: bool
    recall_5: float | None = None
    codigos_devueltos: int | None = None


def subclass_of(code: str) -> str:
    return code.replace(" ", "")[:4].upper()


def normalize(code: str) -> str:
    return code.replace(" ", "").upper()


def load_cases(path: Path, split: str) -> list[dict[str, Any]]:
    lineas = path.read_text(encoding="utf-8").splitlines()
    casos = [json.loads(linea) for linea in lineas if linea.strip()]
    if split != "todos":
        casos = [caso for caso in casos if caso["split"] == split]
    if not casos:
        raise SystemExit(f"El conjunto {path} no tiene casos con split={split}")
    return casos


def text_of(caso: dict[str, Any], idioma: str, variante: str) -> str:
    clave = f"texto_{variante}_{idioma}"
    texto = caso.get(clave) or ""
    if not texto:
        raise SystemExit(f"El caso {caso['pn']} no tiene {clave}. ¿Falta traducir el conjunto?")
    return texto


def noise_floor(
    service: ClassificationService,
    scores: np.ndarray,
    noise_indexes: np.ndarray,
    esperados: list[str],
) -> tuple[float, int]:
    """Maximo del coseno contra codigos sin relacion con el caso."""
    catalog, _ = service._load_index()
    subclases = {subclass_of(code) for code in esperados}
    mantenidos = [
        index
        for index in noise_indexes
        if subclass_of(catalog.records[int(index)].code) not in subclases
    ]
    descartados = len(noise_indexes) - len(mantenidos)
    if not mantenidos:
        return 0.0, descartados
    return float(scores[np.asarray(mantenidos)].max()), descartados


def evaluate(
    service: ClassificationService,
    casos: list[dict[str, Any]],
    idioma: str,
    variante: str,
    fase: str,
) -> list[CaseResult]:
    catalog, embeddings = service._load_index()
    rng = np.random.default_rng(NOISE_SEED)
    elegibles = catalog.eligible_indexes
    muestra_ruido = elegibles[rng.choice(elegibles.size, NOISE_SAMPLE_SIZE, replace=False)]

    resultados: list[CaseResult] = []
    for caso in casos:
        texto = text_of(caso, idioma, variante)
        esperados = [normalize(code) for code in caso["cpc_tecnicos"]]
        esperadas_subclases = {subclass_of(code) for code in esperados}

        candidatos = service.retrieve(texto, GEMINI_CANDIDATE_COUNT)
        recuperados = [normalize(c.code) for c in candidatos]
        recall_40 = (
            len(set(recuperados) & set(esperados)) / len(esperados) if esperados else 0.0
        )

        vector = np.asarray(encode_query(texto), dtype=np.float32)
        scores = embeddings @ vector
        suelo, descartados = noise_floor(service, scores, muestra_ruido, esperados)
        maximo = float(scores[elegibles].max())
        ventanas = getattr(service, "ultimo_numero_de_ventanas", 1)

        if fase == "completa":
            respuesta = service.recommend(texto, TOP_K_FINAL)
            if respuesta.local_fallback:
                raise SystemExit(
                    f"El caso {caso['pn']} cayo al fallback local: Gemini no respondio. "
                    "La corrida no es valida como medicion de la fase completa."
                )
            devueltos = [normalize(item.code) for item in respuesta.recommended_codes]
        else:
            devueltos = recuperados[:TOP_K_FINAL]

        acertados = set(devueltos) & set(esperados)
        recall_5 = len(acertados) / min(TOP_K_FINAL, len(esperados)) if esperados else 0.0
        resultados.append(
            CaseResult(
                pn=caso["pn"],
                seccion=caso["seccion"],
                longitud=caso["longitud"],
                ventanas=ventanas,
                max_score=maximo,
                suelo_ruido=suelo,
                descartados_del_ruido=descartados,
                recall_40=recall_40,
                acierto_exacto=bool(acertados),
                acierto_subclase=any(subclass_of(c) in esperadas_subclases for c in devueltos),
                recall_5=recall_5,
                codigos_devueltos=len(devueltos),
            )
        )
    return resultados


def summarize(resultados: list[CaseResult]) -> dict[str, Any]:
    def media(valores: list[float]) -> float:
        return round(statistics.mean(valores), 3) if valores else 0.0

    return {
        "casos": len(resultados),
        "recall@40": media([r.recall_40 for r in resultados]),
        "acierto_exacto@5": media([1.0 if r.acierto_exacto else 0.0 for r in resultados]),
        "acierto_subclase@5": media([1.0 if r.acierto_subclase else 0.0 for r in resultados]),
        "recall@5": media([r.recall_5 or 0.0 for r in resultados]),
        "ventanas_media": media([float(r.ventanas) for r in resultados]),
        "max_medio": media([r.max_score for r in resultados]),
        "suelo_ruido_medio": media([r.suelo_ruido for r in resultados]),
        # Se espera cero o casi: 1000 codigos sobre 259.657. Se informa para que
        # un suelo alto no pueda confundirse con señal del propio caso.
        "descartados_del_ruido": sum(r.descartados_del_ruido for r in resultados),
        "codigos_devueltos_mediana": statistics.median(
            [r.codigos_devueltos or 0 for r in resultados]
        ),
    }


def por_longitud(resultados: list[CaseResult]) -> dict[str, dict[str, Any]]:
    grupos: dict[str, list[CaseResult]] = defaultdict(list)
    for resultado in resultados:
        grupos[resultado.longitud].append(resultado)
    return {nombre: summarize(casos) for nombre, casos in sorted(grupos.items())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conjunto", type=Path, default=DEFAULT_SET)
    parser.add_argument("--fase", choices=("recuperacion", "completa"), default="recuperacion")
    parser.add_argument(
        "--split", choices=("desarrollo", "apartado", "todos"), default="desarrollo"
    )
    parser.add_argument("--idioma", choices=("es", "en"), default="es")
    parser.add_argument("--variante", choices=("corto", "largo"), default="largo")
    parser.add_argument("--detalle", type=Path, default=DEFAULT_DETAIL)
    parser.add_argument("--etiqueta", default="", help="nota para el historico")
    args = parser.parse_args()

    if args.fase == "completa" and args.split == "apartado":
        print(
            "AVISO: fase completa sobre el conjunto apartado. Se ejecuta una sola vez, "
            "al final de la optimizacion.",
            file=sys.stderr,
        )

    casos = load_cases(args.conjunto, args.split)
    service = ClassificationService()
    if args.fase == "completa":
        import os

        from dotenv import load_dotenv

        from app.services.gemini_client import GeminiFallbackClient

        load_dotenv(BACKEND_DIR / ".env")
        service._gemini_client = GeminiFallbackClient(api_key=os.environ["GEMINI_API_KEY"])

    resultados = evaluate(service, casos, args.idioma, args.variante, args.fase)
    resumen = summarize(resultados)
    detalle = {
        "conjunto": str(args.conjunto),
        "sha256_conjunto": hashlib.sha256(args.conjunto.read_bytes()).hexdigest(),
        "fase": args.fase,
        "split": args.split,
        "idioma": args.idioma,
        "variante": args.variante,
        "etiqueta": args.etiqueta,
        "resumen": resumen,
        "por_longitud": por_longitud(resultados),
        "casos": [vars(r) for r in resultados],
    }
    args.detalle.parent.mkdir(parents=True, exist_ok=True)
    args.detalle.write_text(json.dumps(detalle, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[{args.fase}/{args.split}/{args.idioma}/{args.variante}] "
        + " ".join(f"{clave}={valor}" for clave, valor in resumen.items())
    )
    for nombre, valores in detalle["por_longitud"].items():
        print(f"  {nombre:<6} " + " ".join(f"{k}={v}" for k, v in valores.items()))
    print(f"Detalle por caso en {args.detalle}")


if __name__ == "__main__":
    main()
