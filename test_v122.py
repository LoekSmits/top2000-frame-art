import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from test_v116 import fixture
from now_playing import Chart
from npo_facts import extract_fact, validated_url
from song_facts import FactCache, Metadata, ProviderUnavailable, identity
import json

PATH = "/muziek/nummers/01974d52-88de-7218-9922-f671637161c9/how-my-heart-was-won"
def page(paragraph, heading="How My Heart Was Won - Di-Rect"):
    return ('<h1>'+heading+'</h1><div class="TrackDetailPage__ArtistPageGridWrapper-sc-4a2ce6f2-1">'
            '<div class="MainContentParagraph__StyledParagraph-sc-351c1353-0 cfqYzY">'
            +paragraph+'</div></div>')

class Test122(unittest.TestCase):
    def test_chart_detail_url(self):
        data=fixture()
        data["positions"][0]["track"]["detailUrl"]=PATH
        data["positions"][1]["track"]["detailUrl"]="https://example.test/other"
        chart=Chart(2026,data)
        self.assertEqual(chart.detail_urls,{1:PATH})
        self.assertTrue(validated_url(PATH).startswith("https://www.nporadio2.nl/"))
        for path in (None,"//example.test",PATH+"?x=1",PATH+"/extra","https://example.test"+PATH):
            self.assertIsNone(validated_url(path))

    def test_short_verified_fact_and_wrong_recording(self):
        html=page("De single ontstond tijdens een sessie in een oude studio. Het album verscheen later.")
        fact=extract_fact(html,"DI-RECT","How My Heart Was Won")
        self.assertEqual(fact,"“De single ontstond tijdens een sessie in een oude studio.” — NPO Radio 2")
        self.assertIsNone(extract_fact(html,"Other artist","How My Heart Was Won"))
        self.assertIsNone(extract_fact(html,"DI-RECT","Other song"))

    def test_no_empty_long_quotes_lyrics_rank_or_other_content(self):
        for para in ("Geen nummer informatie gevonden",
                     "Het nummer steeg deze week naar de derde plaats in de hitlijst.",
                     'Het refrein van het nummer gaat zo: “een regel tekst”.',
                     'De producer vertelde: “een uitspraak over het nummer in de studio”.',
                     "De single is geschreven in een prachtige studio met een oude piano en een gitaar en nog veel andere instrumenten die daar bewaard werden.",
                     "<script>De single ontstond tijdens een sessie in een oude studio.</script>"):
            self.assertIsNone(extract_fact(page(para),"DI-RECT","How My Heart Was Won"),para)
        self.assertIsNone(extract_fact('<h1>How My Heart Was Won - Di-Rect</h1><div>De single ontstond tijdens een sessie in een oude studio.</div>',"DI-RECT","How My Heart Was Won"))

    def test_http_and_source_fallback(self):
        m=Metadata()
        with patch.object(m,"request",return_value=Mock(content=page("De single ontstond tijdens een sessie in een oude studio.").encode(),headers={"Content-Type":"text/html; charset=utf-8"})) as fetch:
            self.assertIn("NPO Radio 2",m.npo("DI-RECT","How My Heart Was Won",PATH)[0])
            fetch.assert_called_once_with("https://www.nporadio2.nl"+PATH,html=True)
        with patch.object(m,"npo",side_effect=ProviderUnavailable("NPO temporarily unavailable")),patch.object(m,"wikidata",return_value=None),patch.object(m,"musicbrainz",return_value=("Een feit.","https://musicbrainz.org/test")):
            self.assertEqual(m.lookup("A","B",PATH)[0],"Een feit.")
        with patch.object(m,"npo",return_value=None),patch.object(m,"wikidata",side_effect=ProviderUnavailable("cooldown")),patch.object(m,"musicbrainz",return_value=None):
            with self.assertRaises(ProviderUnavailable):
                m.lookup("A","B",PATH)

    def test_cache_migration_and_curated_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"facts.json"
            path.write_text(json.dumps({"a|b":{"retry":99999999999},"c|d":{"text":"Bestaand feit","source":"https://example.test"},"e|f":{"retry":99999999999,"lookup_version":2}}))
            f=FactCache(path,start_worker=False)
            f.schedule("A","B",detail_url=PATH)
            f.schedule("E","F")
            self.assertEqual(f.jobs.qsize(),1)
            self.assertEqual(f.jobs.get_nowait()[-1],PATH)
            self.assertEqual(f.get("C","D"),"Bestaand feit")
            for artist,title in [("DI-RECT","How My Heart Was Won"),("Édith Piaf","Non, Je Ne Regrette Rien"),("Whitney Houston","I Will Always Love You"),("Donna Summer","State Of Independence"),("Queen","Crazy Little Thing Called Love"),("Anouk","Michel")]:
                self.assertTrue(f.get(artist,title),(artist,title))
    def test_provider_errors_not_full_day_negative_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta=Mock()
            meta.lookup.side_effect=ProviderUnavailable("Wikidata: cooldown")
            f=FactCache(Path(tmp)/"cache.json",metadata=meta)
            f.schedule("A","B",detail_url=PATH)
            f.jobs.join()
            row=f.entries[identity("A","B")]
            import time
            self.assertLess(row["retry"]-time.time(),180)
            self.assertEqual(row["lookup_version"],2)
            meta.lookup.assert_called_once_with("A","B",detail_url=PATH)
