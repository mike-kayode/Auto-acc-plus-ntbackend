import csv

from services.csv_service import save_account_and_verify


def test_save_account_appends_and_verifies(tmp_path):
	first = save_account_and_verify(
		"477175749", "$Manager12345", "1:50", "NairaTrader 500K", tmp_path,
	)
	second = save_account_and_verify(
		"477175882", "$Manager58321", "1:50", "NairaTrader 500K", tmp_path,
	)

	assert first == second == tmp_path / "report.csv"
	with second.open(newline="", encoding="utf-8") as file:
		assert list(csv.reader(file)) == [
			["MT5 Number", "Password", "Leverage", "Account Nickname"],
			["477175749", "$Manager12345", "1:50", "NairaTrader 500K"],
			["477175882", "$Manager58321", "1:50", "NairaTrader 500K"],
		]


def test_duplicate_row_is_not_written_twice(tmp_path):
	first = save_account_and_verify(
		"477175749", "$Manager12345", "1:50", "NairaTrader 500K", tmp_path,
	)
	again = save_account_and_verify(
		"477175749", "$Manager12345", "1:50", "NairaTrader 500K", tmp_path,
	)

	assert first == again
	with again.open(newline="", encoding="utf-8") as file:
		rows = list(csv.reader(file))
	assert len(rows) == 2


def test_legacy_two_column_report_is_upgraded(tmp_path):
	path = tmp_path / "report.csv"
	path.write_text("MT5 Number,Password\n477161681,$Manager00001\n", encoding="utf-8")

	save_account_and_verify(
		"477215991", "$Manager11111", "1:50", "NairaTrader 500K", tmp_path,
	)

	with path.open(newline="", encoding="utf-8") as file:
		assert list(csv.reader(file)) == [
			["MT5 Number", "Password", "Leverage", "Account Nickname"],
			["477161681", "$Manager00001", "", ""],
			["477215991", "$Manager11111", "1:50", "NairaTrader 500K"],
		]


def test_legacy_three_column_report_preserves_nickname(tmp_path):
	path = tmp_path / "report.csv"
	path.write_text(
		"MT5 Number,Password,Nickname\n477161681,$Manager00001,Existing account\n",
		encoding="utf-8",
	)

	save_account_and_verify(
		"477215991", "$Manager11111", "1:50", "NairaTrader 500K", tmp_path,
	)

	with path.open(newline="", encoding="utf-8") as file:
		assert list(csv.reader(file)) == [
			["MT5 Number", "Password", "Leverage", "Account Nickname"],
			["477161681", "$Manager00001", "", "Existing account"],
			["477215991", "$Manager11111", "1:50", "NairaTrader 500K"],
		]


def test_existing_header_without_trailing_newline_is_normalized_before_append(tmp_path):
	path = tmp_path / "report.csv"
	path.write_text(
		"MT5 Number, Password, Leverage, Account Nickname",
		encoding="utf-8",
	)

	save_account_and_verify(
		"477215991", "$Manager11111", "1:50", "NairaTrader 500K", tmp_path,
	)

	with path.open(newline="", encoding="utf-8") as file:
		assert list(csv.reader(file)) == [
			["MT5 Number", "Password", "Leverage", "Account Nickname"],
			["477215991", "$Manager11111", "1:50", "NairaTrader 500K"],
		]


def test_existing_spaced_row_is_recognized_as_duplicate(tmp_path):
	path = tmp_path / "report.csv"
	path.write_text(
		"MT5 Number, Password, Leverage, Account Nickname\n"
		"477215991, $Manager11111, 1:50, NairaTrader 500K",
		encoding="utf-8",
	)

	save_account_and_verify(
		"477215991", "$Manager11111", "1:50", "NairaTrader 500K", tmp_path,
	)

	with path.open(newline="", encoding="utf-8") as file:
		assert list(csv.reader(file, skipinitialspace=True)) == [
			["MT5 Number", "Password", "Leverage", "Account Nickname"],
			["477215991", "$Manager11111", "1:50", "NairaTrader 500K"],
		]