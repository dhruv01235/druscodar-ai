import datetime, os, sys, tempfile, unittest
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db, features

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
UTC = datetime.timezone.utc


class IstDayStart(unittest.TestCase):
    def test_just_after_ist_midnight(self):
        # 27 Dec 00:10 IST -> din 27 Dec 00:00 IST = 26 Dec 18:30 UTC se shuru
        now = datetime.datetime(2026, 12, 27, 0, 10, tzinfo=IST)
        self.assertEqual(db.ist_day_start_utc(now),
                         datetime.datetime(2026, 12, 26, 18, 30, tzinfo=UTC))

    def test_late_ist_evening_same_boundary(self):
        now = datetime.datetime(2026, 12, 27, 23, 59, tzinfo=IST)
        self.assertEqual(db.ist_day_start_utc(now),
                         datetime.datetime(2026, 12, 26, 18, 30, tzinfo=UTC))

    def test_utc_morning_is_ist_afternoon(self):
        # 27 Dec 04:00 UTC = 09:30 IST, purana CURRENT_DATE yahan reset karta tha;
        # IST boundary phir bhi 26 Dec 18:30 UTC hi rahegi
        now = datetime.datetime(2026, 12, 27, 4, 0, tzinfo=UTC)
        self.assertEqual(db.ist_day_start_utc(now),
                         datetime.datetime(2026, 12, 26, 18, 30, tzinfo=UTC))

    def test_param_format_sqlite(self):
        if db.is_pg():
            self.skipTest("sqlite format")
        now = datetime.datetime(2026, 12, 27, 0, 10, tzinfo=IST)
        self.assertEqual(db.day_start_param(now), "2026-12-26 18:30:00")

    def test_today_count_uses_ist_boundary(self):
        if db.is_pg():
            self.skipTest("sqlite local")
        db.init_db()
        uid = 987654321  # asal user nahi banana: id sequence/workspace takraav na ho
        start = db.ist_day_start_utc()
        before = (start - datetime.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
        after = (start + datetime.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
        for ts in (before, after):
            db.execute(
                "INSERT INTO audit_log(user_id,action,detail,created_at) "
                "VALUES(?,?,?,?)", (uid, "error_fix", "", ts))
        # IST midnight se pehle wala kal ka hai, sirf baad wala gina jaye
        self.assertEqual(features._today_count(uid, "error_fix"), 1)


if __name__ == "__main__":
    unittest.main()
