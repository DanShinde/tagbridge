import pytest

from tagbridge.sources.s7_address import parse_s7_address, plan_s7_reads


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("DB10.DBD4", ("DB", 10, 4, 4, None)),
        (" db12.dbx0.7 ", ("DB", 12, 0, 1, 7)),
        ("DB1.DBW20", ("DB", 1, 20, 2, None)),
        ("DB2.DBB3", ("DB", 2, 3, 1, None)),
        ("I0.1", ("I", 0, 0, 1, 1)),
        ("QX1.0", ("Q", 0, 1, 1, 0)),
        ("MW20", ("M", 0, 20, 2, None)),
        ("MD12", ("M", 0, 12, 4, None)),
        ("M5", ("M", 0, 5, 1, None)),
    ],
)
def test_parse_address(text, expected):
    a = parse_s7_address(text)
    assert (a.area, a.db, a.offset, a.width, a.bit) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "DB0.DBW0",
        "DB65536.DBB0",
        "DB1.DBX0",
        "DB1.DBW0.1",
        "M0.8",
        "MW0.1",
        "I-1",
        "DB1.DBD65533",
        "M65536",
        "DB1.DBX0.1junk",
    ],
)
def test_reject_invalid_addresses(text):
    with pytest.raises(ValueError):
        parse_s7_address(text)


def test_plan_merges_only_contiguous_ranges_in_same_area_and_db():
    tags = [
        (name, parse_s7_address(address))
        for name, address in [
            ("bit", "DB1.DBX0.7"),
            ("word", "DB1.DBW0"),
            ("next", "DB1.DBW2"),
            ("gap", "DB1.DBB8"),
            ("other_db", "DB2.DBB0"),
            ("input", "I0.0"),
        ]
    ]
    blocks = plan_s7_reads(reversed(tags), max_bytes=4)
    assert [(b.area, b.db, b.start, b.size) for b in blocks] == [
        ("DB", 1, 0, 4),
        ("DB", 1, 8, 1),
        ("DB", 2, 0, 1),
        ("I", 0, 0, 1),
    ]
    assert {name for name, _ in blocks[0].tags} == {"bit", "word", "next"}


def test_plan_respects_limit_without_splitting_tags():
    tags = [(str(i), parse_s7_address(f"DB1.DBD{i}")) for i in (0, 4, 8)]
    assert [b.size for b in plan_s7_reads(tags, max_bytes=8)] == [8, 4]
    with pytest.raises(ValueError):
        plan_s7_reads(tags, max_bytes=3)
    with pytest.raises(ValueError):
        plan_s7_reads(tags, max_bytes=0)
    with pytest.raises(ValueError):
        plan_s7_reads([tags[0], tags[0]])
    assert plan_s7_reads([]) == []
