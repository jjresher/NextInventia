"""Construye el conjunto de evaluacion congelado de la clasificacion CPC.

Selecciona casos de la tabla `patentes` de forma deliberada y reproducible:
estratifica por seccion CPC, longitud de abstract y presencia de etiqueta
transversal, y reparte cada estrato entre desarrollo y apartado.

El conjunto resultante se versiona en el repositorio y no se vuelve a generar:
si cambia, los numeros del historico dejan de ser comparables. Este guion existe
para documentar como se construyo y para poder crear una version futura.

Uso:
    python exel/build_cpc_eval_set.py --salida data/cpc_eval/eval_set.jsonl
    python exel/build_cpc_eval_set.py --traducir   # rellena los textos en espanol
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_OUTPUT = BACKEND_DIR / "data" / "cpc_eval" / "eval_set.jsonl"
SEED = 20260919

# Cupos por seccion, decididos a partir de lo que hay en la tabla: H 910, F 805,
# G 670, B 651, C 307, E 48, A 30, D 3 casos utilizables. D queda fuera porque con
# tres casos no se puede estratificar. A y E entran de forma simbolica: el README
# advierte que el conjunto no dice nada sobre esos dominios.
QUOTAS: dict[str, dict[str, int]] = {
    "H": {"desarrollo": 8, "apartado": 4},
    "F": {"desarrollo": 8, "apartado": 3},
    "G": {"desarrollo": 6, "apartado": 3},
    "B": {"desarrollo": 6, "apartado": 3},
    "C": {"desarrollo": 4, "apartado": 2},
    "E": {"desarrollo": 2, "apartado": 0},
    "A": {"desarrollo": 1, "apartado": 0},
}

# Objetivo de longitud sobre el total. Se fuerzan mas extremos que en la
# distribucion natural (464 cortos, 2650 medios, 493 largos) porque la longitud
# del texto es justo una de las variables que el conjunto tiene que medir.
LENGTH_TARGETS = {"corto": 12, "medio": 26, "largo": 12}
LENGTH_BOUNDS = {"corto": (0, 600), "medio": (600, 1400), "largo": (1400, 10**9)}

# Reparto objetivo de etiquetas transversales, para que el umbral de la pasada Y
# pueda calibrarse con ejemplos negativos reales y no solo con positivos.
TARGET_WITH_Y = 25

INDEXING_GROUP = re.compile(r"^[A-Z]\d\d[A-Z](\d+)/")
PUBLICATION_PREFIX = re.compile(r"^\(\s*[A-Z0-9/]+\s*\)\s*")


@dataclass
class EvalCase:
    id: str
    pn: str
    dominio: str
    seccion: str
    split: str
    longitud: str
    titulo_en: str
    texto_corto_en: str
    texto_largo_en: str
    titulo_es: str = ""
    texto_corto_es: str = ""
    texto_largo_es: str = ""
    cpc_tecnicos: list[str] = field(default_factory=list)
    cpc_transversales: list[str] = field(default_factory=list)


def split_codes(raw: str | None) -> list[str]:
    if not raw:
        return []
    partes = re.split(r"[;,]", raw)
    return [parte.strip().upper().replace(" ", "") for parte in partes if parte.strip()]


def is_indexing(code: str) -> bool:
    """Serie 2000 de la CPC: informacion adicional, nunca clasificacion (#62)."""
    match = INDEXING_GROUP.match(code)
    return bool(match) and int(match.group(1)) >= 2000


def classify_codes(raw: str | None) -> tuple[list[str], list[str]]:
    """Devuelve (tecnicos, transversales) ya limpios de esquemas de indexacion."""
    tecnicos: list[str] = []
    transversales: list[str] = []
    for code in dict.fromkeys(split_codes(raw)):
        if code.startswith(("Y02", "Y04")):
            transversales.append(code)
        elif code.startswith("Y"):
            continue  # Y10S / Y10T: colecciones USPC heredadas
        elif not is_indexing(code):
            tecnicos.append(code)
    return tecnicos, transversales


def clean_abstract(value: str) -> str:
    sin_prefijo = PUBLICATION_PREFIX.sub("", value.strip())
    return re.sub(r"\s+", " ", sin_prefijo).strip()


def clean_title(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def title_key(value: str) -> str:
    """Clave para detectar familias: la misma invencion publicada varias veces."""
    normalizado = unicodedata.normalize("NFKD", value.upper())
    sin_acentos = "".join(c for c in normalizado if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]+", " ", sin_acentos).strip()


def length_bucket(text: str) -> str:
    size = len(text)
    for nombre, (minimo, maximo) in LENGTH_BOUNDS.items():
        if minimo <= size < maximo:
            return nombre
    return "largo"


def fetch_rows() -> list[dict[str, Any]]:
    from dotenv import load_dotenv
    from supabase import create_client

    load_dotenv(BACKEND_DIR / ".env")
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_ANON_KEY")
    if not url or not key:
        raise SystemExit("Faltan SUPABASE_URL o SUPABASE_ANON_KEY en backend/.env")

    client = create_client(url, key)
    filas: list[dict[str, Any]] = []
    paso = 1000
    offset = 0
    while True:
        lote = (
            client.table("patentes")
            .select("pn,ti,ab,cpc,ww")
            .range(offset, offset + paso - 1)
            .execute()
        )
        filas.extend(lote.data)
        if len(lote.data) < paso:
            break
        offset += paso
    return filas


def build_candidates(filas: list[dict[str, Any]]) -> list[EvalCase]:
    """Filtra, deduplica por familia y arma los casos candidatos."""
    vistos: set[str] = set()
    candidatos: list[EvalCase] = []
    for fila in sorted(filas, key=lambda f: str(f.get("pn") or "")):
        titulo_bruto = fila.get("ti")
        abstract_bruto = fila.get("ab")
        if not titulo_bruto or not abstract_bruto:
            continue
        titulo = clean_title(titulo_bruto)
        abstract = clean_abstract(abstract_bruto)
        if not titulo or not abstract:
            continue

        clave = title_key(titulo)
        if clave in vistos:
            continue  # familia ya representada

        tecnicos, transversales = classify_codes(fila.get("cpc"))
        if not tecnicos:
            continue

        vistos.add(clave)
        candidatos.append(
            EvalCase(
                id=str(fila.get("pn") or "").strip(),
                pn=str(fila.get("pn") or "").strip(),
                dominio=(fila.get("ww") or "sin categoria").split(";")[0].strip(),
                seccion=tecnicos[0][0],
                split="",
                longitud=length_bucket(abstract),
                titulo_en=titulo,
                texto_corto_en=titulo,
                texto_largo_en=f"{titulo}. {abstract}",
                cpc_tecnicos=tecnicos,
                cpc_transversales=transversales,
            )
        )
    return candidatos


def select_cases(candidatos: list[EvalCase]) -> list[EvalCase]:
    """Selecciona respetando cupo por seccion y acercandose a los objetivos
    de longitud y de etiqueta transversal. Determinista: misma semilla,
    mismo conjunto."""
    rng = random.Random(SEED)
    por_seccion: dict[str, list[EvalCase]] = {}
    for caso in candidatos:
        por_seccion.setdefault(caso.seccion, []).append(caso)
    for casos in por_seccion.values():
        rng.shuffle(casos)

    longitud_restante = Counter(LENGTH_TARGETS)
    con_y_restante = TARGET_WITH_Y
    total_restante = sum(sum(c.values()) for c in QUOTAS.values())
    seleccionados: list[EvalCase] = []

    # Las secciones con menos candidatos eligen primero: tienen menos margen.
    orden = sorted(QUOTAS, key=lambda s: len(por_seccion.get(s, [])))
    for seccion in orden:
        disponibles = por_seccion.get(seccion, [])
        cupos = QUOTAS[seccion]
        faltan = cupos["desarrollo"] + cupos["apartado"]
        if len(disponibles) < faltan:
            raise SystemExit(
                f"La seccion {seccion} solo tiene {len(disponibles)} candidatos "
                f"y el cupo pide {faltan}"
            )

        elegidos: list[EvalCase] = []
        for _ in range(faltan):
            sin_y_restante = total_restante - con_y_restante

            def prioridad(caso: EvalCase) -> tuple[int, int]:
                # Gana el candidato que cubre el estrato con mas hueco pendiente.
                tiene_y = bool(caso.cpc_transversales)
                deuda_y = con_y_restante if tiene_y else sin_y_restante  # noqa: B023
                return (longitud_restante[caso.longitud], deuda_y)  # noqa: B023

            mejor = max(disponibles, key=prioridad)
            disponibles.remove(mejor)
            elegidos.append(mejor)
            longitud_restante[mejor.longitud] -= 1
            total_restante -= 1
            if mejor.cpc_transversales:
                con_y_restante -= 1

        # El apartado se reparte dentro de la seccion conservando los estratos:
        # se ordena por longitud y presencia de Y, y se toman posiciones
        # equiespaciadas de esa lista, de modo que el apartado reciba casos de
        # todos los estratos y no solo de los extremos.
        elegidos.sort(key=lambda c: (c.longitud, bool(c.cpc_transversales), c.pn))
        for caso in elegidos:
            caso.split = "desarrollo"
        reservados = cupos["apartado"]
        if reservados:
            paso = len(elegidos) / reservados
            for i in range(reservados):
                elegidos[int((i + 0.5) * paso)].split = "apartado"
        seleccionados.extend(elegidos)

    seleccionados.sort(key=lambda c: (c.seccion, c.split, c.pn))
    return seleccionados


def translate(casos: list[EvalCase]) -> None:
    """Rellena los campos en espanol con una llamada a Gemini por caso."""
    from app.services.gemini_client import GeminiFallbackClient

    load_key = os.environ.get("GEMINI_API_KEY")
    if not load_key:
        from dotenv import load_dotenv

        load_dotenv(BACKEND_DIR / ".env")
    client = GeminiFallbackClient(api_key=os.environ["GEMINI_API_KEY"])

    pendientes = [caso for caso in casos if not caso.texto_largo_es]
    print(f"Traduciendo {len(pendientes)} casos (1 llamada por caso)...")
    for numero, caso in enumerate(pendientes, 1):
        prompt = (
            "Traduce al espanol tecnico de patentes el siguiente titulo y resumen.\n"
            "No resumas, no expliques y no anadas nada: devuelve solo JSON valido\n"
            'con las claves "titulo" y "resumen".\n\n'
            f"TITULO:\n{caso.titulo_en}\n\nRESUMEN:\n{caso.texto_largo_en}"
        )
        texto = client.generate(prompt)
        datos = json.loads(texto[texto.index("{") : texto.rindex("}") + 1])
        caso.titulo_es = clean_title(str(datos["titulo"]))
        caso.texto_corto_es = caso.titulo_es
        caso.texto_largo_es = re.sub(r"\s+", " ", str(datos["resumen"])).strip()
        print(f"  [{numero}/{len(pendientes)}] {caso.pn}")


def write_jsonl(casos: list[EvalCase], salida: Path) -> None:
    salida.parent.mkdir(parents=True, exist_ok=True)
    with salida.open("w", encoding="utf-8") as destino:
        for caso in casos:
            destino.write(json.dumps(asdict(caso), ensure_ascii=False) + "\n")


def read_jsonl(ruta: Path) -> list[EvalCase]:
    with ruta.open(encoding="utf-8") as origen:
        return [EvalCase(**json.loads(linea)) for linea in origen if linea.strip()]


def describe(casos: list[EvalCase]) -> str:
    secciones = Counter(c.seccion for c in casos)
    longitudes = Counter(c.longitud for c in casos)
    splits = Counter(c.split for c in casos)
    con_y = sum(1 for c in casos if c.cpc_transversales)
    return (
        f"casos={len(casos)} | splits={dict(splits)} | secciones={dict(sorted(secciones.items()))} "
        f"| longitud={dict(longitudes)} | con etiqueta Y={con_y}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salida", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--traducir",
        action="store_true",
        help="rellena los textos en espanol del conjunto ya generado",
    )
    args = parser.parse_args()

    if args.traducir:
        casos = read_jsonl(args.salida)
        translate(casos)
    else:
        filas = fetch_rows()
        candidatos = build_candidates(filas)
        print(f"Filas leidas: {len(filas)} | candidatos tras deduplicar: {len(candidatos)}")
        casos = select_cases(candidatos)

    write_jsonl(casos, args.salida)
    print(describe(casos))
    print(f"Escrito en {args.salida}")


if __name__ == "__main__":
    main()
