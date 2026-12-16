import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

GROUPS = json.loads((ROOT / "ryhmat.json").read_text(encoding="utf-8"))["ryhmat"]


class BuildTest(unittest.TestCase):
    def setUp(self):
        text = (ROOT / "tests" / "sample.ics").read_text(encoding="utf-8")
        self.recs = build.to_records(build.parse_ics(text), GROUPS)

    def test_count_and_order(self):
        self.assertEqual([r["d"] for r in self.recs],
                         ["2027-12-19", "2027-12-19", "2027-12-20", "2027-12-22",
                          "2027-12-23", "2027-12-24", "2027-12-25", "2027-12-26"])

    def test_times_in_helsinki(self):
        self.assertEqual((self.recs[0]["s"], self.recs[0]["e"]), ("09:45", "12:00"))
        self.assertEqual((self.recs[1]["s"], self.recs[1]["e"]), ("18:30", "20:30"))
        self.assertEqual((self.recs[2]["s"], self.recs[2]["e"]), ("08:30", ""))  # monipäiväinen
        self.assertEqual(self.recs[4]["s"], "")  # koko päivän tapahtuma

    def test_groups(self):
        self.assertEqual([r["g"] for r in self.recs],
                         ["T2014", "2014 valkoinen", "2018–2019", "T2014 YJ",
                          "2008–2011", "2016 sininen", "Aikuiset", "2015 valkoinen"])

    def test_types(self):
        self.assertEqual([r["t"] for r in self.recs],
                         ["Sarja tai liiga", "Harjoitusottelu", "Turnaus", "Sarja tai liiga",
                          "Sarja tai liiga", "Harjoitusottelu", "Muu", "Sarja tai liiga"])
        self.assertTrue(self.recs[3]["x"])

    def test_name_without_group_prefix(self):
        self.assertEqual(self.recs[1]["n"], "2014 Valkoinen harkkapeli vs FC Esimerkki")
        self.assertTrue(self.recs[0]["n"].startswith("T13 Esimerkkiliiga:"))

    def test_arrival_and_game_time(self):
        self.assertEqual((self.recs[0]["s"], self.recs[0]["k"]), ("09:45", "10:30"))
        self.assertEqual((self.recs[1]["s"], self.recs[1]["k"]), ("18:30", ""))
        self.assertEqual(build.arrival_and_game("Peli alkaa klo 12.00\n2x30min", "11:20"), ("11:20", "12:00"))
        self.assertEqual(build.arrival_and_game("Paikalla klo 13.15\neka peli 13:45\nvika peli 15:15", "10:45"),
                         ("13:15", "13:45"))
        self.assertEqual(build.arrival_and_game("Turnaus 8:00-18:00", "08:00"), ("08:00", ""))
        self.assertEqual(build.arrival_and_game("Harjoitusottelu.\nPaikalla klo 14.15.\nPeli alkaa klo 15", "14:15"),
                         ("14:15", "15:00"))
        self.assertEqual(build.arrival_and_game("2x25 min 20.12.2026", "10:00"), ("10:00", ""))

    def test_game_time_formats_seen_in_myclub(self):
        cases = [
            ("Paikalla 9:15, eka peli alkaa klo 10:00, peliaika 25 min", "09:15", ("09:15", "10:00")),
            ("Peli alkaa 12.00\n2x30min", "11:20", ("11:20", "12:00")),
            ("paikalla 11:30, peli alkaa 12:15, pelataan 3x30 min.", "11:30", ("11:30", "12:15")),
            ("Paikalla klo 14:15, peli alkaa klo 15. Pelataan n. 2x30 min.", "14:15", ("14:15", "15:00")),
            ("Paikalla klo 8:00, eka peli klo 9:00, 1x25 min", "08:00", ("08:00", "09:00")),
            ("paikalla:15:00  P2016 harraste A 8v8, 3 peliä, 1x25min\nPelit:\n15:30 kenttä 1 A - B", "15:00",
             ("15:00", "15:30")),
            ("Paikalla klo 8.30\nSisu - FC Esimerkki klo 09.00", "08:30", ("08:30", "09:00")),
            ("Saapuminen klo 10.30 jonka jälkeen lämmittely ja peli.", "10:30", ("10:30", "")),
            ("Peli ulkona! Peli alkaa tai paikalla klo 10.30", "10:30", ("10:30", "")),
            ("2x25min\n11vs11", "11:15", ("11:15", "")),
        ]
        for desc, start, expected in cases:
            self.assertEqual(build.arrival_and_game(desc, start), expected, desc)

    def test_futsal_belongs_to_2016_valkoinen(self):
        self.assertEqual(build.detect_group("2016-2017 EP kutsutut", "P11 Futsal piirisarja", "", GROUPS), "2016 valkoinen")
        self.assertEqual(build.detect_group("2016-2017", "Futsal P11 piirisarja", "", GROUPS), "2016 valkoinen")
        self.assertEqual(build.detect_group("2016-2017", "2016 Sininen harkkapeli vs FCK", "", GROUPS), "2016 sininen")

    def test_place(self):
        self.assertEqual(self.recs[0]["p"], "Esimerkkiareena")
        self.assertEqual(self.recs[0]["a"], "Esimerkkiareena, Esimerkkitie 1, 03100 Nummela")

    def test_personal_data_removed(self):
        blob = json.dumps(self.recs, ensure_ascii=False)
        for bad in ("040 123 4567", "testi@example.com", "Matti", "Liisa", "myclub"):
            self.assertNotIn(bad, blob)
        self.assertIn("Paikalla 9:45.", self.recs[0]["i"])
        self.assertIn("Eka peli alkaa 10:30", self.recs[0]["i"])
        self.assertIn("https://tulospalvelu.example.fi/ottelu/1", self.recs[0]["i"])
        self.assertEqual(self.recs[0]["u"], "")

    def test_colors(self):
        colors = build.group_colors(self.recs, GROUPS)
        self.assertEqual(colors["T2014"], "#EA9999")
        self.assertEqual(colors["Aikuiset"], build.FALLBACK_COLORS[0])  # ensimmäinen vapaa väri

    def test_render(self):
        import datetime as dt
        page = build.render(self.recs, build.group_colors(self.recs, GROUPS),
                            dt.datetime(2027, 12, 4, 9, 5, tzinfo=build.TZ))
        self.assertIn("päivitetty 4.12.2027 klo 09:05", page)
        self.assertNotIn("/*DATA*/null", page)


if __name__ == "__main__":
    unittest.main()
