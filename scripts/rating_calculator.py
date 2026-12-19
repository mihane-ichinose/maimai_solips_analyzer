import math


RATING_TABLE = [
    (100.5, 22.4),
    (100.0, 21.6),
    (99.5, 21.1),
    (99.0, 20.8),
    (98.0, 20.3),
    (97.0, 20.0),
    (94.0, 16.8),
    (90.0, 15.2),
    (80.0, 13.6),
    (75.0, 12.0),
    (70.0, 11.2),
    (60.0, 9.6),
    (50.0, 8.0),
    (40.0, 6.4),
    (30.0, 4.8),
    (20.0, 3.2),
    (10.0, 1.6),
    (0.0, 0.0),
]


def get_rating(achievement: float, internal_level: float) -> int:
    capped_achievement = min(achievement, 100.5)

    for threshold, coefficient in RATING_TABLE:
        if capped_achievement >= threshold:
            return math.floor(
                internal_level
                * coefficient
                * capped_achievement
                / 100
            )

    return 0
