import csv
import os
from pathlib import Path


HEADERS = ["MT5 Number", "Password", "Leverage", "Account Nickname"]
LEGACY_HEADERS = {
	("MT5 Number", "Password"),
	("MT5 Number", "Password", "Nickname"),
}
REPORT_FILENAME = "report.csv"


def _upgrade_legacy(path: Path) -> None:
	"""Rewrite an old 2-column report to include the Nickname column.

	Existing rows keep their data; their nickname is unknown here so it is
	left blank (the one-off DB migration backfills real nicknames).
	"""
	with path.open("r", newline="", encoding="utf-8") as file:
		raw_rows = list(csv.reader(file))
		file.seek(0)
		rows = list(csv.reader(file, skipinitialspace=True))
	if not rows:
		return
	header = tuple(cell.strip() for cell in raw_rows[0])
	if header == tuple(HEADERS):
		if raw_rows[0] != HEADERS:
			rows[0] = HEADERS
			with path.open("w", newline="", encoding="utf-8") as file:
				csv.writer(file).writerows(rows)
		return
	if header not in LEGACY_HEADERS:
		return
	upgraded = [HEADERS]
	for row in rows[1:]:
		if len(row) < 2:
			continue
		nickname = row[2] if len(row) >= 3 else ""
		upgraded.append([row[0], row[1], "", nickname])
	with path.open("w", newline="", encoding="utf-8") as file:
		csv.writer(file).writerows(upgraded)


def save_account_and_verify(
	mt5_number: str,
	password: str,
	leverage: str,
	nickname: str,
	directory: str | Path,
) -> Path:
	"""Append and verify an account row using the report.csv schema."""
	target = Path(directory)
	target.mkdir(parents=True, exist_ok=True)
	path = target / REPORT_FILENAME
	account_row = [mt5_number, password, leverage, nickname]
	if path.exists():
		_upgrade_legacy(path)
		with path.open("r", newline="", encoding="utf-8") as file:
			rows = list(csv.reader(file, skipinitialspace=True))
		if any(row == account_row for row in rows[1:]):
			return path

	file_is_empty = not path.exists() or path.stat().st_size == 0
	if not file_is_empty:
		with path.open("rb") as file:
			file.seek(-1, os.SEEK_END)
			ends_with_newline = file.read(1) in {b"\n", b"\r"}
		if not ends_with_newline:
			with path.open("ab") as file:
				file.write(b"\n")

	with path.open("a", newline="", encoding="utf-8") as file:
		if file_is_empty:
			csv.writer(file).writerow(HEADERS)
		csv.writer(file).writerow(account_row)
		file.flush()

	with path.open("r", newline="", encoding="utf-8") as file:
		rows = list(csv.reader(file, skipinitialspace=True))
	if not any(row == account_row for row in rows[1:]):
		raise OSError(f"REPORT_VERIFICATION_FAILED: {mt5_number}")
	return path
