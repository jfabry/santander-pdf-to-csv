"""
Santander bank statement PDF to CSV converter (Spanish statements, Chile).

Uses word-level bounding boxes to align each word to its correct column,
deriving column boundaries from the transaction table header row.
Handles centered column headers (e.g. DESCRIPCION) automatically.
"""

import argparse
import csv
import re
import sys
from pathlib import Path
from typing import Optional

import pdfplumber


DATE_RE = re.compile(r"^\d{2}/\d{2}$")
YEAR_RE = re.compile(r"\d{2}/\d{2}/(\d{4})")

# Keywords that identify each column header, in left-to-right order.
COLUMN_ANCHORS = ["fecha", "sucursal", "descripcion", "dcto", "cargos", "abonos", "saldo"]

# When left_gap and right_gap around a column header are both above this and
# roughly equal, the header is assumed centered in its column.
CENTERED_GAP_MIN = 60       # pts — both gaps must exceed this
CENTERED_RATIO_MAX = 0.12   # max fractional difference between left_gap and right_gap
CENTERED_BUFFER = 5         # pts to add right of previous column's right edge

CSV_HEADERS = [
    "Fecha",
    "Sucursal",
    "Descripcion",
    "N° DCTO",
    "Cheques y Otros Cargos",
    "Depositos y Otros Abonos",
    "Saldo",
]


def extract_year(page_text: str) -> str:
    match = YEAR_RE.search(page_text)
    return match.group(1) if match else ""


def clean_number(value: str) -> str:
    """Remove inter-digit spaces produced by PDF rendering (e.g. '1 8 0.757' → '180.757')."""
    return re.sub(r"(?<=\d) (?=\d)", "", value)


def find_column_boundaries(words: list, header_y: float) -> Optional[list]:
    """
    Identify the x-coordinate boundaries between the 7 columns by examining
    the header row words, then computing smart midpoints.

    For a normally left-aligned column header the boundary is the midpoint
    between the right edge of the left column's header and the left edge of
    the right column's header.

    For a centered column header (left_gap ≈ right_gap, both > CENTERED_GAP_MIN)
    the boundary is placed just after the previous column's right edge, because
    the actual column data starts well to the left of the header text.

    Returns a list of 8 values: [0, b01, b12, b23, b34, b45, b56, +inf].
    """
    header_words = [w for w in words if abs(w["top"] - header_y) <= 10]

    col_x0: dict[int, float] = {}
    col_x1: dict[int, float] = {}

    for w in header_words:
        text_lower = w["text"].lower()
        for idx, anchor in enumerate(COLUMN_ANCHORS):
            if anchor in text_lower and idx not in col_x0:
                col_x0[idx] = w["x0"]
                col_x1[idx] = w["x1"]

    if len(col_x0) < 7:
        return None

    boundaries: list[float] = [0.0]

    for i in range(6):  # boundary between col[i] and col[i+1]
        left_x1 = col_x1[i]
        right_x0 = col_x0[i + 1]
        right_x1 = col_x1[i + 1]

        # Standard boundary: midpoint between right edge of left header
        # and left edge of right header.
        standard = (left_x1 + right_x0) / 2

        # Detect whether col[i+1] has a centered header.
        if i + 2 <= 6:
            next_x0 = col_x0[i + 2]
            left_gap = right_x0 - left_x1
            right_gap = next_x0 - right_x1

            if (left_gap > CENTERED_GAP_MIN and right_gap > CENTERED_GAP_MIN and
                    abs(left_gap - right_gap) / max(left_gap, right_gap) < CENTERED_RATIO_MAX):
                # Centered header: the column actually starts right after the
                # previous column, not near the header text.
                boundaries.append(left_x1 + CENTERED_BUFFER)
                continue

        boundaries.append(standard)

    boundaries.append(float("inf"))
    return boundaries


def assign_column(x_mid: float, boundaries: list) -> int:
    for i in range(len(boundaries) - 1):
        if boundaries[i] <= x_mid < boundaries[i + 1]:
            return i
    return len(boundaries) - 2


def extract_transactions(pdf_path: Path) -> list:
    transactions = []

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            year = extract_year(text)
            words = page.extract_words()

            # Locate the transaction table header by finding "FECHA".
            header_y = None
            for w in words:
                if w["text"].upper() == "FECHA":
                    header_y = w["top"]
                    break
            if header_y is None:
                continue

            boundaries = find_column_boundaries(words, header_y)
            if not boundaries:
                continue

            # Group words below the header row by (rounded y, column).
            rows: dict[int, dict[int, list]] = {}
            for w in words:
                if w["top"] <= header_y + 5:
                    continue
                x_mid = (w["x0"] + w["x1"]) / 2
                col = assign_column(x_mid, boundaries)
                y_key = round(w["top"])
                rows.setdefault(y_key, {}).setdefault(col, []).append(w["text"])

            # A row is a transaction when column 0 contains a dd/mm date.
            for y_key in sorted(rows):
                cols = rows[y_key]
                fecha_raw = " ".join(cols.get(0, [])).strip()
                if not DATE_RE.match(fecha_raw):
                    continue

                fecha = f"{fecha_raw}/{year}" if year else fecha_raw
                sucursal = " ".join(cols.get(1, [])).strip()
                descripcion = " ".join(cols.get(2, [])).strip()
                no_dcto = " ".join(cols.get(3, [])).strip()
                cargos = clean_number(" ".join(cols.get(4, [])).strip())
                abonos = clean_number(" ".join(cols.get(5, [])).strip())
                saldo = clean_number(" ".join(cols.get(6, [])).strip())

                transactions.append({
                    "Fecha": fecha,
                    "Sucursal": sucursal,
                    "Descripcion": descripcion,
                    "N° DCTO": no_dcto,
                    "Cheques y Otros Cargos": cargos,
                    "Depositos y Otros Abonos": abonos,
                    "Saldo": saldo,
                })

    return transactions


def write_csv(transactions: list, output_path: Path) -> None:
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        writer.writeheader()
        writer.writerows(transactions)


def convert(pdf_path: Path, output_path: Optional[Path] = None) -> Path:
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF no encontrado: {pdf_path}")
    if output_path is None:
        output_path = pdf_path.with_suffix(".csv")

    print(f"Leyendo: {pdf_path}")
    transactions = extract_transactions(pdf_path)

    if not transactions:
        print("Advertencia: no se encontraron transacciones. El formato del PDF puede no ser compatible.")
    else:
        print(f"Se encontraron {len(transactions)} transaccion(es).")

    write_csv(transactions, output_path)
    print(f"Guardado: {output_path}")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convierte un estado de cuenta Santander en PDF a CSV."
    )
    parser.add_argument("pdf", type=Path, help="Ruta al PDF del estado de cuenta")
    parser.add_argument(
        "-o", "--output", type=Path, default=None,
        help="Ruta del CSV de salida (por defecto: mismo nombre con extension .csv)",
    )
    args = parser.parse_args()

    try:
        convert(args.pdf, args.output)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
