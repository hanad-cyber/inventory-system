from datetime import time, timedelta

from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework import exceptions

from config.date_utils import coerce_datetime


class DateUtilsTests(SimpleTestCase):
    def test_date_boundaries_use_mogadishu_local_day(self):
        with timezone.override("Africa/Mogadishu"):
            start = coerce_datetime("2026-07-30")
            end = coerce_datetime("2026-07-30", end=True)

        self.assertEqual(start.utcoffset(), timedelta(hours=3))
        self.assertEqual(start.time(), time.min)
        self.assertEqual(end.time(), time.max)

    def test_invalid_date_is_rejected(self):
        with self.assertRaises(exceptions.ValidationError):
            coerce_datetime("2026-02-30")
