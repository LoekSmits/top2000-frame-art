import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from test_v116 import fixture  # real services mocked
from song_facts import FactCache, identity, SEED, MAX_FACT

class EditorialPriority(unittest.TestCase):
    def test_every_planned_track_638_to_694(self):
        rows=json.loads(SEED.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(rows),710)
        self.assertEqual(len({identity(r["artist"],r["song"]) for r in rows}),len(rows))
        from song_facts import editorial_identity
        self.assertEqual(len({editorial_identity(r["artist"],r["song"]) for r in rows}),len(rows))
        self.assertTrue((set(range(515,601))-{531}) <= {r.get("rank_2026") for r in rows})
        self.assertTrue(set(range(450,515)) <= {r.get("rank_2026") for r in rows})
        self.assertTrue(set(range(380,450)) <= {r.get("rank_2026") for r in rows})
        self.assertTrue((set(range(300,380))-{309,369}) <= {r.get("rank_2026") for r in rows})
        self.assertIn(identity("Doe Maar","De Bom"), {identity(r["artist"],r["song"]) for r in rows})
        self.assertIn(identity("Frank Boeijen Groep","Zeg Me Dat Het Niet Zo Is"), {identity(r["artist"],r["song"]) for r in rows})
        self.assertTrue((set(range(220,300))-{259}) <= {r.get("rank_2026") for r in rows})
        self.assertIn(identity("Frank Sinatra","My Way"), {identity(r["artist"],r["song"]) for r in rows})
        self.assertTrue((set(range(140,220))-{193,197}) <= {r.get("rank_2026") for r in rows})
        self.assertIn(identity("Eric Clapton","Tears In Heaven"), {identity(r["artist"],r["song"]) for r in rows})
        self.assertIn(identity("Kayak","Ruthless Queen"), {identity(r["artist"],r["song"]) for r in rows})
        zout = [r for r in rows if r["artist"] in ("BLØF ft. Geike Arnaert","BLØF ft. Geike") and r["song"]=="Zoutelande"]
        self.assertEqual(len(zout),2)
        self.assertEqual(zout[0]["text"],zout[1]["text"])
        self.assertEqual(zout[0]["source"],zout[1]["source"])
        self.assertIn("Frankfurt Oder",zout[0]["text"])
        self.assertTrue((set(range(60,140))-{66,87}) <= {r.get("rank_2026") for r in rows})
        self.assertIn(identity("Dire Straits","Money For Nothing"), {identity(r["artist"],r["song"]) for r in rows})
        self.assertIn(identity("John Lennon","Imagine"), {identity(r["artist"],r["song"]) for r in rows})
        self.assertTrue((set(range(1,60))-{1,2,3,9,20,26}) <= {r.get("rank_2026") for r in rows})
        for artist,song in [("Queen","Bohemian Rhapsody"),("Billy Joel","Piano Man"),("Eagles","Hotel California"),("Pink Floyd","Wish You Were Here"),("Golden Earring","Radar Love"),("Toto","Africa")]:
            self.assertIn(identity(artist,song), {identity(r["artist"],r["song"]) for r in rows})
        self.assertIn(identity("Bee Gees", "Stayin' Alive"), {identity(r["artist"],r["song"]) for r in rows})
        expected=set(range(638,695))
        self.assertTrue(expected <= {r.get("rank_2026") for r in rows})
        with TemporaryDirectory() as tmp:
            cache=FactCache(Path(tmp)/"facts.json",metadata=Mock(),start_worker=False)
            for row in rows:
                self.assertEqual(cache.get(row["artist"],row["song"]),row["text"])
                self.assertEqual(cache.quality(row["artist"],row["song"]),"editorial")
                self.assertEqual(cache.source(row["artist"],row["song"]),row["source"])
                self.assertTrue(0<len(row["text"])<=MAX_FACT)
                self.assertTrue(row["source"].startswith("https://"))
                cache.schedule(row["artist"],row["song"])
            self.assertEqual(cache.jobs.qsize(),0)

    def test_local_story_overrides_weak_or_negative_cache(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"facts.json"
            path.write_text(json.dumps({
                identity("Marco Borsato","De Waarheid"):{"text":"Het nummer verscheen in 1996.","source":"https://www.wikidata.org/wiki/Q1"},
                identity("ABBA","Does Your Mother Know?"):{"retry":9999999999,"lookup_version":3}
            }))
            cache=FactCache(path,metadata=Mock(),start_worker=False)
            self.assertIn("Daphne Deckers",cache.get("Marco Borsato","De Waarheid"))
            self.assertIn("Björn",cache.get("ABBA","Does Your Mother Know?"))

    def test_aliases_and_versions(self):
        with TemporaryDirectory() as tmp:
            cache=FactCache(Path(tmp)/"facts.json",metadata=Mock(),start_worker=False)
            self.assertIn("Anfield",cache.get("Gerry and The Pacemakers","You'll Never Walk Alone"))
            self.assertTrue(cache.get("Black Sabbath","Iron Man"))
            self.assertTrue(cache.get("Rowwen Heze","Limburg (Live)"))
            self.assertFalse(cache.get("Rowwen Heze","Limburg"))
            self.assertFalse(cache.get("Other Artist","Iron Man"))
            cache.schedule("Gerry and The Pacemakers","You'll Never Walk Alone")
            self.assertEqual(cache.jobs.qsize(),0)

    def test_quality_fallback(self):
        with TemporaryDirectory() as tmp:
            cache=FactCache(Path(tmp)/"facts.json",metadata=Mock(),start_worker=False)
            key=identity("Test","Example")
            self.assertEqual(cache.quality("Test","Example"),"missing")
            cache.entries[key]={"text":"Een basisfeit.","source":"https://www.wikidata.org/wiki/Q1"}
            self.assertEqual(cache.quality("Test","Example"),"metadata")
            cache.entries[key]["source"]="https://www.nporadio2.nl/muziek/nummers/test"
            self.assertEqual(cache.quality("Test","Example"),"npo")
