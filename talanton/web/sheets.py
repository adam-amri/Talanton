"""The workbook as a grid for the browser: values computed by the spreadsheet engine, with Excel's formats."""

from __future__ import annotations

from openpyxl.utils import get_column_letter

from ..excel.evaluator import SpreadsheetModel, XlError, format_value


def _rgb(color) -> str | None:
    if color is None or color.type != "rgb" or not isinstance(color.rgb, str):
        return None
    v = color.rgb[-6:]
    return None if v.upper() in ("000000",) and color.rgb.startswith("00") else "#" + v


def sheet_grid(wb, model: SpreadsheetModel, name: str, inputs: dict[tuple[str, str], str]) -> dict:
    """One sheet -> {"cols": [...], "rows": n, "cells": [[r, c, text, style, formula, input_key]], "styles": [...]}."""
    ws = wb[name]
    styles: list[dict] = []
    index: dict[tuple, int] = {}
    cells = []
    max_r, max_c = 1, 1
    for row in ws.iter_rows():
        for c in row:
            filled = c.fill is not None and c.fill.fill_type == "solid"
            if c.value is None and not filled:
                continue
            max_r, max_c = max(max_r, c.row), max(max_c, c.column)
            font = c.font
            key = (bool(font.b), bool(font.i), _rgb(font.color) if font.color is not None else None,
                   _rgb(c.fill.start_color) if filled else None, c.alignment.horizontal or "",
                   float(font.sz or 10), bool(c.border is not None and c.border.top is not None and c.border.top.style))
            if key not in index:
                index[key] = len(styles)
                styles.append({"b": key[0], "i": key[1], "color": key[2], "bg": key[3], "align": key[4],
                               "size": key[5], "top": key[6]})
            raw = model.raw(name, c.row, c.column)
            formula = raw if isinstance(raw, str) and raw.startswith("=") else None
            value = model.value(name, c.row, c.column)
            text = format_value(value, c.number_format)
            numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
            entry = [c.row, c.column, text, index[key], formula, inputs.get((name, f"{get_column_letter(c.column)}{c.row}")),
                     1 if numeric else (2 if isinstance(value, XlError) else 0),
                     None if formula or value is None or isinstance(value, XlError) else
                     (value if not isinstance(value, float) else round(value, 10))]
            cells.append(entry)
    cols = []
    for i in range(1, max_c + 1):
        dim = ws.column_dimensions.get(get_column_letter(i))
        width = dim.width if dim is not None and dim.width else 9.0
        cols.append(round(width * 7 + 8))
    return {"name": name, "rows": max_r, "cols": cols, "cells": cells, "styles": styles,
            "freeze": ws.freeze_panes, "tab": _rgb(ws.sheet_properties.tabColor) if ws.sheet_properties.tabColor else None}
