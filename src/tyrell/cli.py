"""CLI principal de TYRELL."""

import json
from pathlib import Path
from typing import List, Optional
import typer
from yutani.cli import crear_app
import yaml
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from tyrell import __version__
from tyrell.core.models import DatasetSpec, DatasetRule
from tyrell.core.generator_engine import escribir_casos_extra, generate_dataset

# Contrato de línea de comandos del ecosistema (-h/--help, --version/-v, errores de datos como
# mensajes) y textos de Typer en español, desde yutani (N-ECO-14).
app = crear_app(
    "tyrell",
    __version__,
    "Generador sintético y determinista de datasets y casos de prueba (.in/.out)",
    add_completion=True,
    no_args_is_help=False,
)
console = Console()
err_console = Console(stderr=True)


def _cargar_spec(spec_file: Path) -> DatasetSpec:
    if not spec_file.is_file():
        # Antes caía al dataset por defecto con exit 0, y el usuario creía
        # haber generado desde su YAML.
        err_console.print(f"[bold red]No existe el archivo de especificación:[/bold red] {spec_file}")
        raise typer.Exit(code=2)
    try:
        raw_yaml = yaml.safe_load(spec_file.read_text(encoding="utf-8"))
        if not isinstance(raw_yaml, dict):
            raise ValueError("el YAML debe ser un mapa con las claves de la especificación")
        return DatasetSpec(**raw_yaml)
    except (yaml.YAMLError, ValueError, TypeError) as exc:
        err_console.print(f"[bold red]Especificación inválida en {spec_file}:[/bold red]\n{exc}")
        raise typer.Exit(code=2) from exc


@app.command()
def generate(
    ctx: typer.Context,
    spec_file: Optional[Path] = typer.Argument(None, help="Archivo YAML de especificación de dataset"),
    count: int = typer.Option(10, "--count", "-n", help="Cantidad de casos de prueba a generar"),
    seed: int = typer.Option(42, "--seed", "-s", help="Semilla para reproducibilidad"),
    type_name: str = typer.Option("integer", "--type", "-t", help="Tipo de dato si no se pasa YAML (integer, float, string, array)"),
    min_val: int = typer.Option(0, "--min", help="Valor mínimo"),
    max_val: int = typer.Option(100, "--max", help="Valor máximo"),
    output_dir: Path = typer.Option(Path("tests"), "--output", "-o", help="Directorio de destino de los archivos .in/.out"),
    reference_binary: Optional[Path] = typer.Option(None, "--reference", "-r", help="Binario ejecutable de referencia para generar los .out"),
    json_output: bool = typer.Option(False, "--json", help="Emitir salida en formato JSON estructurado"),
    corruptos: int = typer.Option(0, "--corruptos", min=0, help="Sumar N casos con entradas corruptas (truncadas, bytes no imprimibles, letras donde van números)."),
    estres: Optional[int] = typer.Option(None, "--estres", min=1, help="Sumar un caso de estrés con arreglos y cadenas de esta longitud."),
):
    """Genera casos de prueba .in (y .out con binario de referencia) deterministas.

    Con un YAML, la especificación manda: `--count`, `--seed`, `--type`, `--min`
    y `--max` se ignoran (se avisa cuáles). Sin YAML se usan esas opciones.
    """
    if spec_file is not None:
        spec = _cargar_spec(spec_file)

        ignoradas = [
            f"--{nombre}"
            for nombre in ("count", "seed", "type_name", "min_val", "max_val")
            # Se compara por nombre para no depender de importar `click`, que
            # typer trae integrado y no es una dependencia declarada de tyrell.
            if getattr(ctx.get_parameter_source(nombre), "name", "") == "COMMANDLINE"
        ]
        if ignoradas:
            err_console.print(
                f"[yellow]Aviso:[/yellow] con un YAML la especificación tiene precedencia; "
                f"se ignoran {', '.join(ignoradas).replace('type_name', 'type').replace('min_val', 'min').replace('max_val', 'max')}."
            )
    else:
        spec = DatasetSpec(
            name="case",
            count=count,
            seed=seed,
            format_template="{val}\n",
            # model_validate: el tipo llega como texto de la CLI y pydantic lo valida.
            rules=[DatasetRule.model_validate({"name": "val", "type": type_name, "min_val": min_val, "max_val": max_val})]
        )
    if corruptos or estres:
        # También con YAML: son casos que se suman, no cambian la especificación.
        spec = spec.model_copy(update={"corruptos": corruptos or spec.corruptos,
                                       "estres_longitud": estres or spec.estres_longitud})

    try:
        testcases = generate_dataset(spec, output_dir=output_dir, reference_binary=reference_binary)
    except FileNotFoundError as exc:
        err_console.print(f"[bold red]{exc}[/bold red]")
        raise typer.Exit(code=2) from exc
    for tc in testcases:
        if tc.advertencia:
            err_console.print(f"[yellow]Aviso caso {tc.index}:[/yellow] {tc.advertencia}")

    if json_output:
        data = [tc.model_dump() for tc in testcases]
        print(json.dumps({"count": len(testcases), "testcases": data}, indent=2, ensure_ascii=False))
        return

    table = Table(title=f"Casos de Prueba Generados ({len(testcases)} archivos)", show_header=True, header_style="bold green")
    table.add_column("#", style="cyan", width=4)
    table.add_column("Archivo .in", style="yellow")
    table.add_column("Tipo", style="magenta")
    table.add_column("Payload (preview)", style="white")
    table.add_column("Archivo .out", style="blue")

    for tc in testcases:
        preview = repr(tc.input_content[:30])
        out_col = tc.out_filename if tc.out_filename else "[dim]N/A (sin binario)[/dim]"
        table.add_row(str(tc.index), tc.in_filename, tc.tipo, preview, out_col)

    console.print(table)
    console.print(f"\n[bold green]✓ {len(testcases)} casos de prueba guardados exitosamente en:[/bold green] {output_dir}")


@app.command("cubrir")
def cubrir_cmd(
    spec_file: Path = typer.Argument(..., help="Archivo YAML de especificación de dataset (el de tyrell generate)"),
    fuentes: List[Path] = typer.Argument(..., help="Fuentes C del programa cuya cobertura se mide (la solución modelo).", exists=True, dir_okay=False),
    output_dir: Path = typer.Option(Path("tests"), "--output", "-o", help="Directorio de destino de los archivos .in/.out"),
    reference_binary: Optional[Path] = typer.Option(None, "--reference", "-r", help="Binario de referencia para generar los .out"),
    candidatos_por_ronda: int = typer.Option(40, "--candidatos", min=1, help="Candidatos que se miden en cada ronda."),
    rondas: int = typer.Option(2, "--rondas", min=1, help="Rondas de restricciones → candidatos → selección."),
    cflags: str = typer.Option("", "--cflags", help="Banderas extra para compilar las fuentes al medir."),
    json_output: bool = typer.Option(False, "--json", help="Emitir salida en formato JSON estructurado"),
):
    """Genera la suite y le suma casos que ejercitan las ramas que dietrich reporta sin cubrir.

    De las decisiones pendientes saca las constantes con que se comparan (`n > 100` → 99, 100, 101)
    y los caracteres; arma candidatos con las reglas del YAML y se queda con los que suman ramas o
    condiciones. Necesita dietrich instalado (mide con gcc y gcov).
    """
    from tyrell.core.cobertura import ErrorCobertura, cubrir

    spec = _cargar_spec(spec_file)
    base = generate_dataset(spec)
    try:
        reporte = cubrir(spec, fuentes, [c.input_content for c in base], cflags=cflags,
                         candidatos_por_ronda=candidatos_por_ronda, rondas=rondas)
    except ErrorCobertura as exc:
        err_console.print(f"[bold red]Error:[/bold red] {exc}")
        raise typer.Exit(code=2) from exc
    try:
        escritos = generate_dataset(spec, output_dir=output_dir, reference_binary=reference_binary)
    except FileNotFoundError as exc:
        err_console.print(f"[bold red]{exc}[/bold red]")
        raise typer.Exit(code=2) from exc
    escritos += escribir_casos_extra(spec, reporte.casos_nuevos, len(escritos) + 1, "cobertura",
                                     output_dir, reference_binary)

    if json_output:
        print(json.dumps({**reporte.model_dump(), "testcases": [tc.model_dump() for tc in escritos]},
                         indent=2, ensure_ascii=False))
        return

    def pct(v: Optional[float]) -> str:
        return "—" if v is None else f"{v:g} %"

    tabla = Table(title="Cobertura de la suite (dietrich)", header_style="bold green")
    for col in ("", "Líneas", "Ramas", "Condiciones"):
        tabla.add_column(col)
    tabla.add_row("Sólo la especificación", pct(reporte.lineas_antes), pct(reporte.ramas_antes), pct(reporte.condiciones_antes))
    tabla.add_row(f"Con {len(reporte.casos_nuevos)} casos de cobertura", pct(reporte.lineas_despues),
                  pct(reporte.ramas_despues), pct(reporte.condiciones_despues))
    console.print(tabla)
    for tc, aporte in zip(escritos[len(base):], reporte.aportes, strict=True):
        console.print(f"  [cyan]{tc.in_filename}[/cyan] {tc.input_content.strip()[:40]!r}: "
                      f"+{aporte} ramas/condiciones")
    if reporte.descartados_por_falla:
        console.print(f"[yellow]⚠ {reporte.descartados_por_falla} candidatos hicieron caer o colgar al programa: "
                      "no se agregaron (revisá la solución con drake).[/yellow]")
    if reporte.pendientes:
        console.print("\n[bold]Sigue sin cubrir[/bold] (puede hacer falta una regla nueva en el YAML):")
        for p in reporte.pendientes:
            console.print(f"  {p.archivo}:{p.linea} │ {p.codigo}  [dim]({p.detalle})[/dim]")
    console.print(f"\n[bold green]✓ {len(escritos)} casos guardados en:[/bold green] {output_dir}")


@app.command()
def version():
    """Muestra la versión de TYRELL."""
    from tyrell import __version__
    console.print(f"[bold cyan]TYRELL[/bold cyan] versión [green]{__version__}[/green]")


@app.command("doctor")
def doctor_cmd(
    json_output: bool = typer.Option(False, "--json", help="Emitir diagnóstico en formato JSON estructurado."),
) -> None:
    """Verifica el estado del entorno de TYRELL (Python, GCC opcional)."""
    import shutil
    import sys
    diagnostico = []

    py_ok = sys.version_info >= (3, 10)
    diagnostico.append({
        "componente": "Python Runtime",
        "estado": "OK" if py_ok else "ERROR",
        "requerido": True,
        "detalle": f"Python {sys.version.split()[0]}",
    })

    gcc_path = shutil.which("gcc")
    diagnostico.append({
        "componente": "Compilador GCC",
        "estado": "OK" if gcc_path else "ADVERTENCIA",
        "requerido": False,
        "detalle": gcc_path or "No encontrado (opcional, para compilar binarios de referencia)",
    })

    todo_ok = py_ok

    if json_output:
        payload = {
            "schema_version": "1.0.0",
            "herramienta": "tyrell",
            "ok": todo_ok,
            "componentes": diagnostico,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        raise typer.Exit(code=0 if todo_ok else 1)

    tabla = Table(title="🏥 Diagnóstico del Entorno TYRELL (doctor)", border_style="cyan")
    tabla.add_column("Componente", style="bold white")
    tabla.add_column("Estado", justify="center")
    tabla.add_column("Detalle")

    for c in diagnostico:
        color = "bold green" if c["estado"] == "OK" else ("bold yellow" if c["estado"] == "ADVERTENCIA" else "bold red")
        simbolo = "✓" if c["estado"] == "OK" else ("⚠️" if c["estado"] == "ADVERTENCIA" else "✗")
        tabla.add_row(str(c["componente"]), f"[{color}]{simbolo} {c['estado']}[/{color}]", str(c["detalle"]))

    console.print(tabla)
    if not todo_ok:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
