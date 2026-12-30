"""Immagini dei grafici del foglio.

L'API di Google non esporta i grafici: si esporta in PDF la zona di celle che
sta sotto il grafico, poi `pdftoppm` la converte in PNG ritagliando il resto.
"""

import subprocess
from dataclasses import dataclass

from gspread.utils import rowcol_to_a1

CHARTS_TAB = "Grafici"
METADATA_FIELDS = (
    "sheets(properties(sheetId),charts(chartId,position,spec(title,pieChart(legendPosition))),"
    "data(rowMetadata(pixelSize,hiddenByUser,hiddenByFilter),"
    "columnMetadata(pixelSize,hiddenByUser,hiddenByFilter)))"
)
_SHEET_DPI = 96  # pixel per pollice usati da Google Sheets
_IMAGE_DPI = 150


@dataclass(frozen=True)
class Chart:
    id: int
    title: str
    sheet_gid: int
    cells: str  # zona di celle che contiene il grafico, es. "A9:I32"
    area: tuple  # (larghezza, altezza) della zona, in pixel
    box: tuple  # (x, y, larghezza, altezza) del grafico nella zona, in pixel


def _sizes(metadata: list) -> list:
    return [
        0 if item.get("hiddenByUser") or item.get("hiddenByFilter") else item.get("pixelSize", 0)
        for item in metadata
    ]


def _span_end(sizes: list, start: int, length: int) -> int:
    """Indice (escluso) dell'ultima riga o colonna che serve a coprire `length`."""
    end = start
    while end < len(sizes) and length > 0:
        length -= sizes[end]
        end += 1
    return end


def parse_charts(metadata: dict) -> list:
    """Legge i grafici dalla risposta dell'API, dall'alto in basso."""
    sheet = metadata["sheets"][0]
    grid = sheet["data"][0]
    rows, columns = _sizes(grid["rowMetadata"]), _sizes(grid["columnMetadata"])
    found = []
    for item in sheet.get("charts", []):
        position = item["position"].get("overlayPosition")
        if not position:
            continue
        anchor = position.get("anchorCell", {})
        top, left = anchor.get("rowIndex", 0), anchor.get("columnIndex", 0)
        x, y = position.get("offsetXPixels", 0), position.get("offsetYPixels", 0)
        # Google omette le misure quando sono quelle predefinite.
        width, height = position.get("widthPixels", 600), position.get("heightPixels", 371)
        bottom, right = _span_end(rows, top, y + height), _span_end(columns, left, x + width)
        icon = "🥧" if "pieChart" in item["spec"] else "📊"
        chart = Chart(
            id=item["chartId"],
            title=f"{icon} {item['spec'].get('title') or 'Senza titolo'}",
            sheet_gid=sheet["properties"].get("sheetId", 0),
            cells=f"{rowcol_to_a1(top + 1, left + 1)}:{rowcol_to_a1(bottom, right)}",
            area=(sum(columns[left:right]), sum(rows[top:bottom])),
            box=(x, y, width, height),
        )
        found.append(((top, left), chart))
    return [chart for _, chart in sorted(found, key=lambda pair: pair[0])]


def export_params(chart: Chart) -> dict:
    width, height = chart.area
    return {
        "format": "pdf", "gid": chart.sheet_gid, "range": chart.cells,
        # Mezzo pollice in più evita che l'ultima riga finisca a pagina 2.
        "size": f"{width / _SHEET_DPI:.3f}x{height / _SHEET_DPI + 0.5:.3f}",
        "fitw": "true", "gridlines": "false", "printtitle": "false",
        "sheetnames": "false", "pagenum": "UNDEFINED",
        "top_margin": 0, "bottom_margin": 0, "left_margin": 0, "right_margin": 0,
    }


def pdf_to_png(pdf: bytes, chart: Chart) -> bytes:
    x, y, width, height = (str(round(v * _IMAGE_DPI / _SHEET_DPI)) for v in chart.box)
    return subprocess.run(
        ["pdftoppm", "-q", "-png", "-singlefile", "-r", str(_IMAGE_DPI),
         "-x", x, "-y", y, "-W", width, "-H", height, "-"],
        input=pdf, stdout=subprocess.PIPE, check=True, timeout=30,
    ).stdout
