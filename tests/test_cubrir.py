"""Ola 13 (QoL #974, Decisión 6): `tyrell cubrir` genera casos para las ramas que dietrich reporta sin cubrir."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tyrell.cli import app
from tyrell.core.cobertura import restricciones

PROGRAMA = """#include <stdio.h>

int main(void)
{
    int n = 0;
    char op = ' ';
    if (scanf("%d %c", &n, &op) != 2) {
        return 1;
    }
    if (n > 1000) {
        printf("muy grande\\n");
    } else if (n == 37) {
        printf("especial\\n");
    } else if (n < 0 && op == 'q') {
        printf("negativo q\\n");
    } else {
        printf("comun\\n");
    }
    return 0;
}
"""

SPEC = """name: clasif
count: 3
seed: 7
format_template: "{n} {op}\\n"
rules:
  - name: n
    type: integer
    min_val: 0
    max_val: 900
    include_extremes: false
  - name: op
    type: string
    length: 1
    charset: "abc"
    include_extremes: false
"""


def _dietrich_con_por_entrada() -> bool:
    if not (shutil.which("dietrich") and shutil.which("gcc") and shutil.which("gcov")):
        return False
    ayuda = subprocess.run(["dietrich", "lines", "--help"], capture_output=True, text=True).stdout
    return "--por-entrada" in ayuda


necesita_dietrich = pytest.mark.skipif(not _dietrich_con_por_entrada(),
                                       reason="hace falta dietrich con `lines --por-entrada`, gcc y gcov")


def test_restricciones_de_las_decisiones_pendientes(tmp_path):
    fuente = tmp_path / "p.c"
    fuente.write_text("int f(int n, char c)\n{\n    if (n >= 10)\n        return 1;\n"
                      "    switch (c) {\n    case 'x':\n        return 2;\n    }\n    return 0;\n}\n",
                      encoding="utf-8")
    reporte = {"archivos": [{
        "archivo": str(fuente),
        "lineas_sin_ejecutar": [6, 7],
        "ramas_pendientes": [{"linea": 3, "codigo": "if (n >= 10)", "tomadas": 1, "total": 2}],
        "condiciones_pendientes": [],
    }]}
    enteros, caracteres = restricciones(reporte)
    assert enteros[:3] == [9, 10, 11]
    assert caracteres == ["x"]


@necesita_dietrich
def test_cubrir_suma_los_casos_de_las_ramas_que_faltan(tmp_path):
    (tmp_path / "clasif.c").write_text(PROGRAMA, encoding="utf-8")
    (tmp_path / "spec.yaml").write_text(SPEC, encoding="utf-8")
    binario = tmp_path / "clasif"
    subprocess.run(["gcc", str(tmp_path / "clasif.c"), "-o", str(binario)], check=True)
    salida = tmp_path / "tests"

    res = CliRunner().invoke(app, ["cubrir", str(tmp_path / "spec.yaml"), str(tmp_path / "clasif.c"),
                                   "-o", str(salida), "-r", str(binario), "--json"])

    assert res.exit_code == 0, res.output
    datos = json.loads(res.output)
    # Con n entre 0 y 900 la spec sola nunca llega a 37 ni a un negativo; cubrir sí, y sólo con
    # valores que la regla admite (no inventa n > 1000 ni n < 0).
    nuevos = [c.split()[0] for c in datos["casos_nuevos"]]
    assert "37" in nuevos
    assert all(0 <= int(n) <= 900 for n in nuevos)
    assert datos["ramas_despues"] > datos["ramas_antes"]
    assert any("n > 1000" in p["codigo"] for p in datos["pendientes"])  # inalcanzable con esa regla
    casos = sorted(p.name for p in salida.glob("*_cobertura.in"))
    assert len(casos) == len(datos["casos_nuevos"])
    especial = next(p for p in salida.glob("*_cobertura.in") if p.read_text().startswith("37 "))
    assert especial.with_suffix(".out").read_text() == "especial\n"


def test_cubrir_sin_dietrich_avisa(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda nombre: None)
    (tmp_path / "clasif.c").write_text(PROGRAMA, encoding="utf-8")
    (tmp_path / "spec.yaml").write_text(SPEC, encoding="utf-8")
    res = CliRunner().invoke(app, ["cubrir", str(tmp_path / "spec.yaml"), str(tmp_path / "clasif.c"),
                                   "-o", str(tmp_path / "t")])
    assert res.exit_code == 2 and "necesita dietrich" in res.output
