# Changelog

Todos los cambios notables de este proyecto se documentan en este archivo.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/);
versiones según [SemVer](https://semver.org/lang/es/).

## [2027-A.0] - 2026-12-02

### Agregado

- **cubrir**: tyrell cubrir, casos guiados por las ramas que dietrich reporta sin cubrir (Ola 13, QoL #974, Decisión 6) (`bd7f059`)
- **generacion**: bordes sistemáticos, arreglos casi ordenados, casos corruptos y de estrés (QoL #969, #973–#977) (`f87f539`)

### Cambiado

- **cli**: tomar el contrato de línea de comandos y los textos en español de yutani (N-ECO-14) (`2578448`)

### Corregido

- **mensajes**: unificar términos con el apunte (lazo, tiempo límite, falla) (`4d89518`)

### Documentación

- **readme**: actualizar información de contacto (`aab456c`)
- **readme**: códigos de salida y salida JSON en la referencia generada (N-ECO-09) (`268e6a9`)
- **manual**: instalar desde git y no desde la ruta local del docente (N-ECO-21) (`510dccd`)
- **readme**: referencia generada de requisitos por sistema y comandos (N-ECO-09) (`8dfe042`)

### Mantenimiento

- **workflows**: actualizar actions a versiones con Node.js 24 (`b2dca33`)
- **deps**: actualizar pin de yutani a 6e42d7ab (`3252699`)
- **deps**: apuntar yutani a INGCOM-UNRN (`4636ebb`)
- **mypy**: tipos del paquete sin errores y exigidos en el CI (`9a7c12b`)
- **ruff**: reglas B (bugbear, sin B008) corregidas y exigidas en el CI (`7b84a71`)
- **deps**: sube yutani a cf49348 (problemas de YAML en español) y alinea fijaciones (`5e585cb`)
- **deps**: subir yutani a 31f79c9 (taxonomía común de hallazgos) (`d9260e9`)
- **deps**: subir yutani a 4b99a42 (N-ECO-14) (`279170c`)

## [0.2.0] - 2026-09-28

Primera versión con registro de cambios; lo anterior está en el historial de git.

### Agregado

- **cli**: cumplir el contrato de línea de comandos de LINEAMIENTOS §3.2 (N-ECO-04) (`a29c37f`)

### Documentación

- agregar el texto de la licencia GPL-3.0-or-later que declara pyproject (N-ECO-06) (`fd495e0`)
- incorporar manual de uso integral y referencia tecnica (tyrell) (`13d997f`)

### Mantenimiento

- **calidad**: verificar errores de Python y dependencias vulnerables (N-ECO-08, N-ECO-13) (`493233a`)
- **deps**: mover las dependencias de desarrollo a dependency-groups (N-ECO-07) (`41ecef7`)
