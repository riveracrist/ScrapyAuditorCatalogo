[Español](README.md) | [English](README.en.md)

# Scrapy Catalog Auditor

[![CI](https://github.com/riveracrist/ScrapyAuditorCatalogo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/riveracrist/ScrapyAuditorCatalogo/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB)](https://www.python.org/)
[![Scrapy >=2.13,<3](https://img.shields.io/badge/Scrapy-%3E%3D2.13%2C%3C3-60A839)](https://scrapy.org/)

Herramienta de línea de comandos para adquirir el catálogo de demostración de [Books to Scrape](https://books.toscrape.com/), guardar sus páginas y analizarlas de forma reproducible. El proyecto separa la navegación web, la extracción sin conexión y la auditoría de calidad para que los datos y cada decisión puedan rastrearse hasta el documento HTML de origen.

## Web scraping y arquitectura

El web scraping automatiza la recopilación de información disponible en sitios web. En el ámbito empresarial puede apoyar estudios de mercado, el seguimiento de precios y disponibilidad, la consolidación de catálogos y el análisis de tendencias. Automatizar la captura reduce trabajo manual y permite disponer de datos más frecuentes para los procesos de análisis y toma de decisiones.

Este proyecto separa la adquisición —el trabajo del spider— del parsing. El spider navega el sitio y conserva el HTML de las páginas como evidencia; el parser trabaja después, sin conexión, sobre esos archivos. Si cambian los selectores o las reglas de extracción, se pueden volver a procesar los mismos documentos sin ejecutar otra vez el spider. Así se ahorra tráfico y tiempo, se evita depender de que el sitio siga igual y se pueden comparar los resultados de forma reproducible y trazable.

Para la adquisición, el proyecto utiliza [Scrapy](https://scrapy.org/), un framework de Python diseñado para rastrear sitios y extraer datos de forma eficiente. Su motor coordina solicitudes y respuestas; el planificador, las descargas concurrentes configurables, los selectores CSS y XPath, y los middlewares extensibles permiten construir crawlers controlados que se adapten a distintos flujos de navegación. Este proyecto aplica esas capacidades al catálogo de práctica de Books to Scrape y guarda las páginas para que el parsing y la auditoría puedan repetirse independientemente de la red.

```mermaid
flowchart LR
    Spider["Spider (Scrapy)"] --> Saved["HTML y manifiesto"]
    Saved --> Parser["Parser sin red"]
    Parser --> Raw["Registros JSONL"]
    Raw --> Audit["Auditoría"]
    Audit --> Reports["Reportes HTML y Markdown"]
    Audit --> SQLite["SQLite opcional"]
```

> Books to Scrape es un sitio de práctica. Sus precios y valoraciones son datos de demostración, no información comercial real.

## Tabla de contenido

- [Web scraping y arquitectura](#web-scraping-y-arquitectura)
- [Inicio rápido](#inicio-rápido)
- [Características](#características)
- [Tecnologías](#tecnologías)
- [Requisitos previos](#requisitos-previos)
- [Instalación y configuración](#instalación-y-configuración)
- [Ejecución](#ejecución)
- [Ejemplos de uso](#ejemplos-de-uso)
- [Archivos generados](#archivos-generados)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Demostración](#demostración)
- [Pruebas y calidad](#pruebas-y-calidad)
- [Contribuciones](#contribuciones)
- [Contexto académico](#contexto-académico)

## Inicio rápido

Después de instalar [uv](https://docs.astral.sh/uv/getting-started/installation/), configura el entorno y ejecuta la demostración sintética:

```sh
uv python install 3.12
uv sync --locked --dev
uv run --locked python scripts/offline_demo.py --data-dir data/demo --reports-dir reports/demo
```

La demostración procesa fixtures locales y bloquea las conexiones de red. Genera reportes de ejemplo bajo `reports/demo/`.

![Vista previa del reporte sintético en español](examples/report-preview.es.png)

[Abrir el reporte HTML en español](examples/report-preview.es.html) · [Ver la evidencia de la muestra](examples/README.md)

## Características

- **Adquisición con Scrapy:** navega desde la portada a categorías, páginas paginadas y productos; restringe las solicitudes a Books to Scrape y registra páginas, manifiesto, diario de navegación y errores.
- **Recuperación de ejecuciones:** permite inspeccionar pendientes y documentos huérfanos y continuar URLs conocidas en una nueva adquisición vinculada a la anterior.
- **Parsing sin red:** extrae título, UPC, categoría, descripción, precios e impuestos, disponibilidad, valoración, reseñas y datos de imagen desde HTML guardado. Puede repetirse con otro selector para el nombre, sin volver a rastrear el sitio.
- **Auditoría reproducible:** normaliza y valida campos, detecta problemas y duplicados, conserva los registros aceptados y rechazados y calcula métricas con valores válidos.
- **Reportes bilingües:** genera reportes HTML en inglés y español, además de resúmenes Markdown. El HTML incluye búsqueda y paginación de categorías, estadísticas de precio generales y por categoría, y enlaces a los libros extremos.
- **Persistencia opcional:** importa los resultados de una auditoría a una base SQLite local en una transacción idempotente.
- **Trazabilidad e integridad:** usa identificadores por etapa, hashes de entrada y salida y metadatos de estado para relacionar cada registro con su adquisición y documento original.
- **Flujo de demostración desconectado:** ejecuta fixtures sintéticos y bloquea sockets y resolución DNS durante la demostración protegida.

## Tecnologías

| Tecnología | Uso |
| --- | --- |
| Python 3.12 o superior | Lenguaje y versión mínima del proyecto |
| [Scrapy](https://scrapy.org/) (`>=2.13,<3`) | Adquisición y reconstrucción de respuestas HTML |
| SQLite (biblioteca estándar) | Spool temporal de auditoría y persistencia local opcional |
| JSON / JSONL / CSV | Artefactos de adquisición, parsing, auditoría y exportación |
| HTML, CSS y JavaScript integrados | Reportes autocontenidos con búsqueda y paginación |
| [uv](https://docs.astral.sh/uv/) | Entorno, resolución e instalación reproducible desde `uv.lock` |
| pytest y Ruff | Pruebas, lint y formato del código |
| GitHub Actions | CI en Linux, Windows y macOS con Python 3.12, 3.13 y 3.14 |

La versión de Scrapy resuelta en el lockfile es 2.20.0. El proyecto no requiere servidor de base de datos, Pandas, navegador ni cuenta externa.

## Requisitos previos

- Python **3.12 o superior**. `.python-version` selecciona 3.12 como referencia.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) para crear el entorno e instalar dependencias.
- Acceso a Internet para instalar paquetes y para ejecutar una adquisición nueva. El parsing, auditoría, reportes, persistencia y demostración sintética funcionan con los artefactos locales.

## Instalación y configuración

Desde la raíz del repositorio:

```sh
uv python install 3.12
uv sync --locked --dev
uv run --locked catalog-auditor --help
```

`uv.lock` está versionado para fijar las dependencias resueltas. `uv sync --locked --dev` instala el proyecto y sus herramientas de desarrollo sin modificar el lockfile. No hace falta ejecutar `scripts/ensure_lock.py` en una clonación normal: ese script valida el lockfile existente y solo lo crea si falta.

En Windows, los ejemplos con `python3` se pueden ejecutar con `python`; los comandos `uv run` no requieren ese cambio.

## Ejecución

La CLI separa el flujo en etapas. Los comandos imprimen un objeto JSON con el identificador y estado generados; usa esos identificadores en la etapa siguiente.

### Adquirir páginas

```sh
uv run --locked catalog-auditor crawl --max-products 10
uv run --locked catalog-auditor crawl
```

La primera forma limita la cantidad de URLs únicas de producto programadas. La segunda inicia una adquisición sin límite configurado. Las adquisiciones nuevas necesitan conexión al sitio. La opción `--max-products` requiere un entero positivo.

### Inspeccionar o recuperar una adquisición

```sh
uv run --locked catalog-auditor inspect --run-id RUN_ID
uv run --locked catalog-auditor recover --run-id RUN_ID --max-products 10
```

`inspect` informa pendientes, errores e inconsistencias. `recover` crea una adquisición nueva vinculada al `RUN_ID` y sigue URLs conocidas que quedaron pendientes. No modifica la ejecución original.

También se puede usar `crawl --recover RUN_ID` como alias de recuperación.

### Parsear HTML guardado

```sh
uv run --locked catalog-auditor parse --run-id RUN_ID
uv run --locked catalog-auditor parse --run-id RUN_ID --name-selector '.product_main h1'
```

El parsing es local y no inicia solicitudes. El selector predeterminado para el nombre es `.product_main h1`.

### Auditar y generar reportes

```sh
uv run --locked catalog-auditor audit --parse-id PARSE_ID
uv run --locked catalog-auditor report --audit-id AUDIT_ID
```

El reporte se genera en `reports/AUDIT_ID/`, con archivos `report.html`, `report.es.html`, `report.md` y `report.es.md`. Los HTML son autocontenidos; pueden abrirse directamente en un navegador.

La auditoría puede limitar la antigüedad aceptada e importar los resultados a SQLite:

```sh
uv run --locked catalog-auditor audit --parse-id PARSE_ID --max-age-days 30 --sqlite
```

### Persistir resultados en SQLite

```sh
uv run --locked catalog-auditor persist --audit-id AUDIT_ID --sqlite catalog.sqlite3
```

SQLite es opcional. La ruta debe permanecer dentro de `--data-dir`. Para que la auditoría importe automáticamente al terminar, usa `audit --sqlite`.

### Directorios de trabajo

Por defecto, los datos se guardan bajo `data/` y los reportes bajo `reports/`. Las opciones `--data-dir` y `--reports-dir` se pueden colocar antes o después del subcomando:

```sh
uv run --locked catalog-auditor --data-dir workspace/data crawl --max-products 10
uv run --locked catalog-auditor parse --run-id RUN_ID --data-dir workspace/data
uv run --locked catalog-auditor report --audit-id AUDIT_ID --data-dir workspace/data --reports-dir workspace/reports
```

Sustituye `RUN_ID`, `PARSE_ID` y `AUDIT_ID` por los valores devueltos por los comandos anteriores. Los identificadores y rutas se validan; SQLite no puede escribirse fuera de la raíz de datos configurada.

## Ejemplos de uso

### Pipeline completo

```sh
# Adquisición (requiere red)
uv run --locked catalog-auditor crawl

# Copia RUN_ID de la salida anterior
uv run --locked catalog-auditor parse --run-id RUN_ID

# Copia PARSE_ID de la salida anterior
uv run --locked catalog-auditor audit --parse-id PARSE_ID --sqlite

# Copia AUDIT_ID de la salida anterior
uv run --locked catalog-auditor report --audit-id AUDIT_ID
```

### Pipeline sintético sin red

```sh
uv run --locked python scripts/offline_demo.py --data-dir data/demo --reports-dir reports/demo
```

La demostración protegida bloquea conexiones de sockets y DNS en el proceso, crea documentos HTML sintéticos, ejecuta parsing y auditorías con selectores distintos, exporta resultados, verifica una importación SQLite repetida y genera reportes. No rastrea Books to Scrape.

Para mostrar la ayuda de una etapa:

```sh
uv run --locked catalog-auditor crawl --help
uv run --locked catalog-auditor parse --help
uv run --locked catalog-auditor audit --help
```

Los códigos de salida son `0` para una etapa completa, `1` para resultados parciales, adquisición limitada o fallos operativos, y `2` para argumentos, identificadores o rutas inválidos. Un crawl limitado devuelve `1` por diseño; inspecciona el JSON de salida y los metadatos para conocer el estado real.

## Archivos generados

Las carpetas `data/`, `reports/` y las bases SQLite locales están ignoradas por Git. Se generan al ejecutar el proyecto y no son necesarias para instalarlo desde una clonación limpia.

```text
data/
├── runs/RUN_ID/       # HTML, manifiesto, diario, errores y metadatos de adquisición
├── parses/PARSE_ID/   # raw.jsonl, errores y metadatos del parsing
├── audits/AUDIT_ID/   # registros, aceptados/rechazados, issues, métricas y metadatos
└── catalog.sqlite3    # opcional

reports/AUDIT_ID/
├── report.html
├── report.es.html
├── report.md
├── report.es.md
└── report.json        # recibo de generación y hashes
```

Los precios se conservan como cadenas decimales exactas en JSONL; SQLite almacena el precio normalizado en peniques. La exportación CSV neutraliza valores que podrían interpretarse como fórmulas.

## Estructura del proyecto

```text
.
├── .github/workflows/ci.yml    # matriz de CI para 3 sistemas y 3 versiones de Python
├── docs/                       # arquitectura, contratos, reglas y verificación
├── examples/                   # informe de muestra y evidencia de origen sintético
├── scripts/                    # comprobación del lock y demo sin red
├── src/catalog_auditor/        # CLI, adquisición, parsing, auditoría y reportes
│   └── fixtures/               # HTML sintético para la demostración y pruebas
├── tests/                      # pruebas unitarias e integración sin red
├── pyproject.toml              # metadatos, dependencias y configuración de herramientas
├── uv.lock                     # dependencias resueltas
└── .gitignore                  # entornos, artefactos y salidas locales excluidos
```

Módulos principales: `spider.py` adquiere páginas; `acquisition.py` persiste el estado y permite inspeccionarlo; `parser.py` extrae los campos del HTML guardado; `normalize.py` define normalización y reglas; `audit.py` produce clasificaciones y métricas; `database.py` importa a SQLite; `report.py` genera reportes; `cli.py` conecta las etapas.

## Demostración

El repositorio incluye un [reporte HTML de muestra](examples/report-preview.html) y la [evidencia de su procedencia](examples/README.md). El ejemplo usa cuatro registros sintéticos escritos para la prueba; no es resultado de un crawl ni de ejecutar el parser sobre páginas del sitio.

La CI ejecuta las pruebas y la demostración completa en Ubuntu con Python 3.12. La matriz está configurada para Linux, Windows y macOS con Python 3.12, 3.13 y 3.14. Los resultados de verificación local documentados están en [docs/verification.md](docs/verification.md); esa documentación indica que la matriz remota requiere ejecutar GitHub Actions en un repositorio remoto.

## Pruebas y calidad

Instala las dependencias de desarrollo con `uv sync --locked --dev` y ejecuta:

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

Las pruebas bloquean sockets y DNS. Cubren navegación, límites, integridad y recuperación, parsing de HTML y codificaciones, selectores, normalización, reglas de calidad, exportación, seguridad de HTML/CSV y persistencia SQLite.

La CI definida en `.github/workflows/ci.yml` corre esos chequeos en nueve combinaciones de sistema operativo y Python. Ejecuta la demostración sintética una vez en Ubuntu/Python 3.12 y conserva resultados como artefactos.

## Contribuciones

1. Crea una rama para el cambio.
2. Mantén las pruebas sin acceso a la red; usa fixtures sintéticos para los casos nuevos.
3. Ejecuta Ruff y pytest con los comandos de [Pruebas y calidad](#pruebas-y-calidad).
4. Describe el comportamiento observado y cualquier cambio al contrato de artefactos o a las reglas.
5. Abre un pull request con el propósito del cambio y los resultados de verificación.

## Contexto académico

Este proyecto es un ejercicio académico.
