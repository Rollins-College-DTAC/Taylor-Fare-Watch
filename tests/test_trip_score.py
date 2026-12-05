from dashboard.trip_score import (
    advisory_part, band, exchange_part, fare_part, fuel_part, storms_part, trip_score,
)


def test_todays_numbers():
    # $181 vs usual $195-$520, Level 2, 0 storms off season, pesos 17.94 -> 19.61, no jet fuel
    parts = [fare_part(181, 195, 520), advisory_part(2), storms_part(0, False),
             exchange_part(17.94, 19.61), fuel_part(None, None)]
    assert parts[0].points == 40
    assert round(parts[1].points, 1) == 13.3
    assert parts[2].points == 15
    assert round(parts[3].points, 1) == 14.5  # +9.3%, just under the +10% cap
    assert parts[4].points is None
    score = trip_score(parts)
    assert 90 < score < 95  # 82.6 of the 90 points that have data
    assert band(score) == "Good time to book"


def test_fare_at_top_of_range_scores_zero():
    assert fare_part(520, 195, 520).points == 0
    assert fare_part(357.5, 195, 520).points == 20


def test_missing_parts_are_left_out_not_zero():
    assert trip_score([advisory_part(1), fuel_part(None, None)]) == 100
    assert trip_score([fuel_part(None, None)]) is None


def test_storms_and_worst_case():
    assert storms_part(0, True).points == 12
    assert storms_part(2, False).points == 0
    worst = [fare_part(600, 195, 520), advisory_part(4), storms_part(3, True),
             exchange_part(20, 17), fuel_part(2.0, 2.5)]
    assert trip_score(worst) == 0
    assert band(0) == "Wait"
