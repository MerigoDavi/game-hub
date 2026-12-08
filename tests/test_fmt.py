from datetime import datetime

import pytest

from gamehub.core import fmt

NOW = datetime(2026, 12, 5, 15, 0)


@pytest.mark.parametrize("seconds,text", [
    (0, "Nunca jogado"),
    (1, "menos de 1 min"),
    (59, "menos de 1 min"),
    (60, "1 min"),
    (59 * 60 + 59, "59 min"),
    (3600, "1 h 00 min"),
    (3900, "1 h 05 min"),
    (9 * 3600 + 59 * 60, "9 h 59 min"),
    (10 * 3600, "10 h"),
    (12 * 3600 + 1800, "12 h"),
])
def test_playtime(seconds, text):
    assert fmt.playtime(seconds) == text


@pytest.mark.parametrize("iso,text", [
    (None, ""),
    ("", ""),
    ("lixo", ""),
    ("2026-12-05T01:00:00", "hoje"),
    ("2026-12-04T23:59:00", "ontem"),
    ("2026-12-02T10:00:00", "há 3 dias"),
    ("2026-11-29T10:00:00", "há 6 dias"),
    ("2026-11-28T10:00:00", "em 28 de nov."),
    ("2026-12-01T10:00:00", "há 4 dias"),
    ("2025-03-02T10:00:00", "em 2 de mar. de 2025"),
    ("2026-12-09T10:00:00", "hoje"),  # clock skew: never "in the future"
])
def test_when(iso, text):
    assert fmt.when(iso, NOW) == text


def test_when_beyond_week_shows_day_and_month():
    assert fmt.when("2026-11-02T10:00:00", NOW) == "em 2 de nov."


@pytest.mark.parametrize("n,text", [
    (0, "0 B"),
    (512, "512 B"),
    (12_000, "12 KB"),
    (850_000_000, "850 MB"),
    (1_200_000_000, "1,2 GB"),
    (25_000_000_000, "25,0 GB"),
    (999_400, "999 KB"),
    (999_600, "1 MB"),
    (999_600_000, "1,0 GB"),
])
def test_size(n, text):
    assert fmt.size(n) == text


def test_summary_joins_playtime_and_last_played():
    assert fmt.summary(12 * 3600, "2026-12-04T10:00:00", NOW) == "12 h · ontem"
    assert fmt.summary(0, None, NOW) == "Nunca jogado"
    assert fmt.summary(300, None, NOW) == "5 min"


def test_summary_shows_date_for_v01_games_without_playtime():
    assert fmt.summary(0, "2026-12-04T10:00:00", NOW) == "ontem"
