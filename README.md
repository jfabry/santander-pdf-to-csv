# santander-pdf-to-csv

Converts Santander Chile bank statement PDFs (Cartola de Cuenta Corriente) to CSV files.

## Requirements

- Python 3.9+
- [pdfplumber](https://github.com/jsvine/pdfplumber)

```bash
pip install -r requirements.txt
```

## Usage

```bash
python converter.py path/to/estado_de_cuenta.pdf
```

By default the CSV is written next to the PDF with the same name. Use `-o` to specify a different output path:

```bash
python converter.py path/to/estado_de_cuenta.pdf -o output/transactions.csv
```

## Output

The CSV preserves the same columns as the PDF:

| Column | Description |
|---|---|
| `Fecha` | Transaction date (`dd/mm/yyyy`) |
| `Sucursal` | Branch |
| `Descripcion` | Transaction description |
| `N° DCTO` | Document number (blank when not applicable) |
| `Cheques y Otros Cargos` | Debits |
| `Depositos y Otros Abonos` | Credits |
| `Saldo` | Running balance |


> Amounts use `.` as the thousands separator (Chilean format), e.g. `79.986` = $79,986 CLP.

## Notes

- Multi-page statements are supported; all pages are merged into a single CSV.
- The statement year is extracted automatically from the header (`CARTOLA DESDE … HASTA`).
- Rows that are not transactions (summaries, footnotes, etc.) are ignored automatically.
