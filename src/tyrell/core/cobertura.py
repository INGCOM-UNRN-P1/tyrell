"""Generación de casos guiada por cobertura de ramas (`tyrell cubrir`, Ola 13, QoL #974).

dietrich mide; tyrell genera. Con la suite de la especificación como punto de partida:

1. `dietrich lines --por-entrada` dice qué ramas y condiciones quedan sin cubrir y qué ejecuta
   cada caso.
2. De las decisiones pendientes se sacan las restricciones: las constantes enteras y los
   caracteres con que se comparan (`if (n > 100)` → 99, 100 y 101; `c == 'q'` → una cadena con
   'q'). Con ellas, y con algunos casos al azar, se arman candidatos según las reglas de la
   especificación.
3. Se mide cada candidato y se eligen, de a uno, los que más ramas y condiciones nuevas suman;
   con lo que sigue pendiente se repite (hasta `rondas` veces).

dietrich se usa por línea de comandos (hace falta la versión con `--por-entrada`): así tyrell no
depende de él para generar casos comunes.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, Field

from tyrell.core.generator_engine import _contenido, generate_value
from tyrell.core.models import DatasetRule, DatasetSpec

_RE_ENTERO = re.compile(r"(?<![\w.'])-?\d+(?![\w.])")
_RE_CARACTER = re.compile(r"'(\\.|[^'\\])'")
_RE_DECISION = re.compile(r"\b(?:if|while|for|switch|case)\b|\?")
_ESCAPES = {"\\n": "\n", "\\t": "\t", "\\0": "\0", "\\\\": "\\", "\\'": "'"}


class ErrorCobertura(Exception):
    """No se pudo medir la cobertura: falta dietrich, o el programa no compila."""


class Pendiente(BaseModel):
    archivo: str
    linea: int
    codigo: str
    detalle: str


class ReporteCubrir(BaseModel):
    schema_version: str = "1.0.0"
    herramienta: str = "tyrell"
    comando: str = "cubrir"
    ramas_antes: Optional[float] = None
    ramas_despues: Optional[float] = None
    condiciones_antes: Optional[float] = None
    condiciones_despues: Optional[float] = None
    lineas_antes: float = 0.0
    lineas_despues: float = 0.0
    restricciones: List[str] = Field(default_factory=list)  # valores sacados de las decisiones pendientes
    candidatos_medidos: int = 0
    casos_nuevos: List[str] = Field(default_factory=list)  # contenido de cada caso agregado, en orden
    aportes: List[int] = Field(default_factory=list)  # ramas y condiciones nuevas de cada caso agregado
    descartados_por_falla: int = 0  # candidatos con los que el programa se cae o no termina
    pendientes: List[Pendiente] = Field(default_factory=list)


def _dietrich() -> str:
    ruta = shutil.which("dietrich")
    if not ruta:
        raise ErrorCobertura("tyrell cubrir necesita dietrich (uv tool install git+https://github.com/"
                             "INGCOM-UNRN-P1/dietrich) para medir la cobertura.")
    return ruta


def medir(fuentes: Sequence[Path], contenidos: Sequence[str], directorio: Path, cflags: str = "",
          timeout: float = 2.0) -> Dict[str, Any]:
    """El reporte de `dietrich lines --por-entrada --json` con una entrada por contenido."""
    directorio.mkdir(parents=True, exist_ok=True)
    for viejo in directorio.glob("c_*.in"):
        viejo.unlink()
    comando = [_dietrich(), "lines", *map(str, fuentes), "--por-entrada", "--json", "--timeout", str(timeout)]
    if cflags:
        comando += ["--cflags", cflags]
    for i, contenido in enumerate(contenidos):
        entrada = directorio / f"c_{i:04d}.in"
        entrada.write_text(contenido, encoding="utf-8")
        comando += ["-i", str(entrada)]
    res = subprocess.run(comando, capture_output=True, text=True)
    try:
        datos = json.loads(res.stdout)
    except json.JSONDecodeError:
        raise ErrorCobertura(f"dietrich no pudo medir la cobertura:\n{(res.stderr or res.stdout).strip()}") from None
    if datos.get("huellas") is None:
        raise ErrorCobertura("el dietrich instalado no tiene `lines --por-entrada`: actualizalo.")
    return datos


def _huella(h: Dict[str, Any]) -> Set[str]:
    return set(h.get("ramas", [])) | set(h.get("condiciones", []))


def _falla(h: Dict[str, Any]) -> bool:
    ejecucion = h.get("ejecucion") or {}
    return bool(ejecucion.get("senal") or ejecucion.get("agoto_tiempo"))


def pendientes(reporte: Dict[str, Any]) -> List[Pendiente]:
    lista: List[Pendiente] = []
    for archivo in reporte.get("archivos", []):
        nombre = Path(archivo["archivo"]).name
        for r in archivo.get("ramas_pendientes", []):
            lista.append(Pendiente(archivo=nombre, linea=r["linea"], codigo=r["codigo"],
                                   detalle=f"tomó {r['tomadas']} de sus {r['total']} ramas"))
        for c in archivo.get("condiciones_pendientes", []):
            lista.append(Pendiente(archivo=nombre, linea=c["linea"], codigo=c["codigo"],
                                   detalle=f"«{c['condicion']}» nunca fue {c['nunca_fue']}"))
    return lista


def _decision_sobre(codigo: List[str], linea: int) -> Optional[str]:
    """La decisión que controla una línea sin ejecutar: ella misma (un `case`) o la de hasta tres líneas antes."""
    for n in range(linea, max(0, linea - 4), -1):
        if 0 < n <= len(codigo) and _RE_DECISION.search(codigo[n - 1]):
            return codigo[n - 1]
    return None


def restricciones(reporte: Dict[str, Any]) -> Tuple[List[int], List[str]]:
    """Las constantes enteras y los caracteres que aparecen en las decisiones sin cubrir."""
    textos = [p.codigo for p in pendientes(reporte)]
    for archivo in reporte.get("archivos", []):
        try:
            codigo = Path(archivo["archivo"]).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for n in archivo.get("lineas_sin_ejecutar", []):
            decision = _decision_sobre(codigo, n)
            if decision:
                textos.append(decision)
    enteros: List[int] = []
    caracteres: List[str] = []
    for texto in textos:
        sin_cadenas = re.sub(r'"(?:\\.|[^"\\])*"', " ", texto)
        for m in _RE_CARACTER.finditer(sin_cadenas):
            caracter = _ESCAPES.get(m[1], m[1][-1])
            if caracter not in caracteres:
                caracteres.append(caracter)
        for m in _RE_ENTERO.finditer(_RE_CARACTER.sub(" ", sin_cadenas)):
            valor = int(m[0])
            for v in (valor - 1, valor, valor + 1):
                if v not in enteros:
                    enteros.append(v)
    return enteros, caracteres


def _acotar(regla: DatasetRule, valor: int) -> Optional[int]:
    if regla.min_val is not None and valor < regla.min_val:
        return None
    if regla.max_val is not None and valor > regla.max_val:
        return None
    return valor


def candidatos(spec: DatasetSpec, enteros: Iterable[int], caracteres: Iterable[str], rng: random.Random,
               aleatorios: int) -> List[str]:
    """Casos según las reglas de `spec`, con cada restricción puesta en cada regla en la que cabe."""
    reglas = spec.rules
    enteros, caracteres = list(enteros), list(caracteres)
    vistos: List[str] = []

    def caso(fijos: Dict[str, Any]) -> None:
        valores = {r.name: fijos[r.name] if r.name in fijos else generate_value(r, rng) for r in reglas}
        contenido = _contenido(spec, valores)
        if contenido not in vistos:
            vistos.append(contenido)

    for regla in reglas:
        if regla.type in ("integer", "float"):
            for v in enteros:
                acotado = _acotar(regla, v)
                if acotado is not None:
                    caso({regla.name: float(acotado) if regla.type == "float" else acotado})
        elif regla.type == "array":
            for v in enteros:
                base = generate_value(regla, rng)
                if _acotar(regla, v) is not None:
                    con_valor = list(base)
                    con_valor.insert(rng.randrange(len(con_valor) + 1), v)
                    caso({regla.name: con_valor})
                if 0 <= v <= 64:  # la constante como cantidad de elementos
                    caso({regla.name: generate_value(regla, rng, largo=v) if v else []})
        elif regla.type == "string":
            for c in caracteres:
                base = generate_value(regla, rng)
                i = rng.randrange(len(base) + 1)
                caso({regla.name: base[:i] + c + base[i:]})
                caso({regla.name: c})
    for _ in range(aleatorios):
        caso({})
    return vistos


def cubrir(spec: DatasetSpec, fuentes: Sequence[Path], base: Sequence[str], cflags: str = "",
           candidatos_por_ronda: int = 40, rondas: int = 2, timeout: float = 2.0) -> ReporteCubrir:
    """Los casos que hay que sumar a `base` para cubrir las ramas que le faltan, y cuánto cubren."""
    rng = random.Random(spec.seed + 1)
    suite = list(base)
    reporte = ReporteCubrir()
    with tempfile.TemporaryDirectory(prefix="tyrell-cubrir-") as tmp:
        directorio = Path(tmp)
        actual = medir(fuentes, suite, directorio, cflags, timeout)
        reporte.ramas_antes = actual.get("porcentaje_ramas")
        reporte.condiciones_antes = actual.get("porcentaje_condiciones")
        reporte.lineas_antes = actual.get("porcentaje_lineas", 0.0)
        cubierto: Set[str] = set()
        for h in actual["huellas"]:
            cubierto |= _huella(h)

        for _ronda in range(rondas):
            if not pendientes(actual) and not any(a.get("lineas_sin_ejecutar") for a in actual.get("archivos", [])):
                break
            enteros, caracteres = restricciones(actual)
            reporte.restricciones += [str(v) for v in enteros if str(v) not in reporte.restricciones]
            reporte.restricciones += [repr(c) for c in caracteres if repr(c) not in reporte.restricciones]
            pool = [c for c in candidatos(spec, enteros, caracteres, rng, aleatorios=candidatos_por_ronda // 4)
                    if c not in suite][:candidatos_por_ronda]
            if not pool:
                break
            medicion = medir(fuentes, pool, directorio, cflags, timeout)
            reporte.candidatos_medidos += len(pool)
            huellas = []
            for contenido, h in zip(pool, medicion["huellas"], strict=True):
                if _falla(h):
                    reporte.descartados_por_falla += 1
                else:
                    huellas.append((contenido, _huella(h)))
            agrego = False
            while huellas:
                contenido, huella = max(huellas, key=lambda par: len(par[1] - cubierto))
                nuevas = len(huella - cubierto)
                if not nuevas:
                    break
                suite.append(contenido)
                reporte.casos_nuevos.append(contenido)
                reporte.aportes.append(nuevas)
                cubierto |= huella
                huellas.remove((contenido, huella))
                agrego = True
            if not agrego:
                break
            actual = medir(fuentes, suite, directorio, cflags, timeout)

        reporte.ramas_despues = actual.get("porcentaje_ramas")
        reporte.condiciones_despues = actual.get("porcentaje_condiciones")
        reporte.lineas_despues = actual.get("porcentaje_lineas", 0.0)
        reporte.pendientes = pendientes(actual)
    return reporte
