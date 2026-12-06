"""Tests for tools/kiln_logs.py: parsing the LabVIEW and DAQFactory log files."""

import numpy as np
import pytest

from tools import kiln_logs


def write(path, text):
    path.write_text(text, encoding="ascii")
    return path


# ---------------------------------------------------------------------------
# LabVIEW daily files
# ---------------------------------------------------------------------------

def test_parse_labview_file_reads_columns_and_times(tmp_path):
    path = write(tmp_path / "02-03-2021.txt",
                 "00:00\t123.61\t1.76\t371\t125.6\t88.5\n23:59\t131.33\t1.77\t348\t127.3\t90.5\n")
    times, values, bad = kiln_logs.parse_labview_file(path)
    assert bad == 0
    assert times[0] == np.datetime64("2021-03-02T00:00:00")      # DD-MM-YYYY, so 2 March
    assert times[1] == np.datetime64("2021-03-02T23:59:00")
    assert values[0].tolist() == [123.61, 1.76, 371.0, 125.6, 88.5]   # temp q rpm p1 p2


def test_parse_labview_file_counts_and_skips_bad_rows(tmp_path):
    path = write(tmp_path / "01-01-2021.txt",
                 "00:00\t1\t2\t3\t4\t5\n"
                 "00:01\t1\t2\t3\n"                  # too few fields
                 "00:02\tabc\t2\t3\t4\t5\n"          # not a number
                 "25:00\t1\t2\t3\t4\t5\n"            # impossible clock time
                 "\n"                                # blank line is not an error
                 "00:05\t1\t2\t3\t4\t5\n")
    times, values, bad = kiln_logs.parse_labview_file(path)
    assert bad == 3
    assert len(times) == 2 and len(values) == 2


def test_parse_labview_file_empty_file(tmp_path):
    times, values, bad = kiln_logs.parse_labview_file(write(tmp_path / "01-01-2021.txt", ""))
    assert len(times) == 0 and values.shape == (0, 5) and bad == 0


@pytest.mark.parametrize("name", ["notes.txt", "2021-01-01.txt", "31-02-2021.txt"])
def test_parse_labview_file_rejects_bad_file_names(tmp_path, name):
    with pytest.raises(ValueError):
        kiln_logs.parse_labview_file(write(tmp_path / name, "00:00\t1\t2\t3\t4\t5\n"))


def test_load_labview_sorts_across_files_and_reports_bad_files(tmp_path):
    write(tmp_path / "02-01-2021.txt", "00:00\t1\t1\t1\t1\t1\n")
    write(tmp_path / "01-01-2021.txt", "00:00\t2\t2\t2\t2\t2\n")
    write(tmp_path / "readme.txt", "hello")
    data = kiln_logs.load_labview(tmp_path, use_cache=False)
    assert data["time"].tolist() == [np.datetime64("2021-01-01T00:00:00"),
                                     np.datetime64("2021-01-02T00:00:00")]
    assert data["temp"].tolist() == [2.0, 1.0]
    assert data["bad_files"] == ["readme.txt"]


# ---------------------------------------------------------------------------
# DAQFactory CSV files
# ---------------------------------------------------------------------------

HEADER = "TheTime," + ",".join(f"P{i:02d}" for i in range(1, 61)) + ",ExhaustTemp_Fan"


def ascii_row(stamp, fill="100", overrides=None):
    fields = [fill] * 61
    for index, value in (overrides or {}).items():
        fields[index] = value
    return f"{stamp}," + ",".join(fields)


def test_parse_ascii_file_reads_unix_stamp_as_local_clock(tmp_path):
    path = write(tmp_path / "KilnDA_x.csv", HEADER + "\n" + ascii_row("1677124534.971") + "\n")
    times, values, bad = kiln_logs.parse_ascii_file(path)
    # 1677124534.971 rounds to 03:55:35 on 2023-02-23. The stamp is local clock time stored as
    # if it were UTC (outages line up with the LabVIEW logs only without a +5:30 shift), so
    # no offset is added. The real file is named KilnDA_230223_035536 for the same reason.
    assert times[0] == np.datetime64("2023-02-23T03:55:35")
    assert values.shape == (1, 61) and bad == 0


def test_parse_ascii_file_empty_field_is_nan_not_a_bad_row(tmp_path):
    row = ascii_row("1677124534.0", overrides={5: "", 60: ""})
    values = kiln_logs.parse_ascii_file(write(tmp_path / "KilnDA_x.csv", HEADER + "\n" + row + "\n"))[1]
    assert np.isnan(values[0, 5]) and np.isnan(values[0, 60])
    assert values[0, 0] == 100.0


def test_parse_ascii_file_text_in_a_field_is_a_bad_row(tmp_path):
    rows = ascii_row("1677124534.0") + "\n" + ascii_row("1677124594.0", overrides={3: "oops"}) + "\n"
    times, _, bad = kiln_logs.parse_ascii_file(write(tmp_path / "KilnDA_x.csv", HEADER + "\n" + rows))
    assert bad == 1 and len(times) == 1


def test_parse_ascii_file_uses_header_for_column_order(tmp_path):
    text = "TheTime,P02,P01\n1677124534.0,22,11\n"
    values = kiln_logs.parse_ascii_file(write(tmp_path / "KilnDA_x.csv", text))[1]
    assert values[0, 0] == 11.0 and values[0, 1] == 22.0   # P01, P02
    assert np.isnan(values[0, 2])                          # P03 is not in this file


def test_parse_ascii_file_rejects_unknown_header(tmp_path):
    with pytest.raises(ValueError):
        kiln_logs.parse_ascii_file(write(tmp_path / "KilnDA_x.csv", "a,b\n1,2\n"))


def test_load_ascii_drops_duplicate_timestamps(tmp_path):
    write(tmp_path / "KilnDA_1.csv", HEADER + "\n" + ascii_row("1677124534.0") + "\n")
    write(tmp_path / "KilnDA_2.csv", HEADER + "\n" + ascii_row("1677124534.0") + "\n"
          + ascii_row("1677124594.0") + "\n")
    data = kiln_logs.load_ascii(tmp_path, use_cache=False)
    assert len(data["time"]) == 2


# ---------------------------------------------------------------------------
# Gaps
# ---------------------------------------------------------------------------

def test_daily_gaps_finds_only_long_gaps():
    base = np.datetime64("2021-01-01T00:00:00")
    time = base + np.array([0, 60, 120, 120 + 3600, 120 + 3660]).astype("timedelta64[s]")
    gaps = kiln_logs.daily_gaps(time)
    assert len(gaps) == 1 and gaps[0][2] == 60          # 60 minutes


def test_daily_gaps_short_input():
    assert kiln_logs.daily_gaps(np.array([], dtype="datetime64[s]")) == []
