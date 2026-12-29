"""Offline v1.2.0 tests: app display logic, metadata matching and layout."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from datetime import timedelta
from test_v116 import dt, fixture, art
from now_playing import Chart, SourceSelector, NowPlaying
from presentation import DisplayState, FACT_SECONDS
from song_facts import FactCache, Metadata, identity, SEED, MAX_FACT
from PIL import Image, ImageDraw

def make_chart():
    data=fixture()
    for entry in data["positions"]:
        if entry["position"]["current"]==1279:
            entry["broadcastTime"]="2026-12-27T08:03:00+01:00"
    return Chart(2026,data)

class TestPresentation(unittest.TestCase):
    def setUp(self):
        self.selector=SourceSelector()
        self.selector.chart=make_chart()
        self.state=DisplayState()
        self.fact=lambda a,s:"Een gecontroleerd verhaal over het lied."
        self.now=dt("2026-12-27T08:28:00")
        self.chart=self.selector.chart
    def make(self,now,live=None,clock=0):
        return self.state.make(self.selector.select(now,live),self.chart,now,clock,self.fact)
    def test_sidebar_permanent_and_fact_expires(self):
        a=self.make(self.now)
        self.state.confirm(a,0)
        b=self.make(self.now+timedelta(seconds=30),clock=30)
        c=self.make(self.now+timedelta(seconds=90),clock=90)
        self.assertEqual(a.key,b.key)
        self.assertNotEqual(a.key,c.key)
        self.assertEqual(a.rows,c.rows)
        self.assertTrue(a.fact)
        self.assertFalse(c.fact)
        self.assertEqual(len(a.rows),4)
        self.assertEqual([r[3] for r in a.rows],["past","current","upcoming","upcoming"])
        self.assertIn("planning",a.heading)
    def test_source_switch_does_not_restart_story_timer(self):
        a=self.make(self.now)
        self.state.confirm(a,0)
        live=NowPlaying("id","I Follow Rivers","Triggerfinger",
                        "2026-12-27T08:27:14+01:00","2026-12-27T08:31:00+01:00")
        b=self.make(self.now+timedelta(seconds=95),live,95)
        self.assertFalse(b.fact)
        self.assertNotIn("planning",b.heading)
    def test_news_gap_shows_complete_upcoming_hour(self):
        a=self.make(dt("2026-12-27T08:01:00"))
        b=self.make(dt("2026-12-27T08:02:00"),clock=60)
        c=self.make(dt("2026-12-27T08:03:01"),clock=121)
        self.assertTrue(a.news)
        self.assertEqual(a.key,b.key)
        self.assertEqual(len(a.rows),4)
        self.assertTrue(all(r[3]=="upcoming" for r in a.rows))
        self.assertEqual(a.fact,"")
        self.assertFalse(c.news)
        self.assertTrue(c.fact)
    def test_actual_live_track_over_hour_boundary_wins(self):
        live=NowPlaying("id","Previous track","Artist","2026-12-27T07:57:00+01:00",
                        "2026-12-27T08:01:30+01:00")
        a=self.make(dt("2026-12-27T08:01:00"),live)
        b=self.make(dt("2026-12-27T08:01:45"),live,45)
        self.assertFalse(a.news)
        self.assertTrue(b.news)
    def test_unavailable_outside_chart_no_false_news(self):
        a=self.make(dt("2027-01-01T10:00:00"))
        self.assertFalse(a.news)
        self.assertFalse(a.rows)
    def test_actual_played_check_not_based_on_planning_only(self):
        first=NowPlaying("id","Can't Hold Us","Macklemore & Ryan Lewis ft. Ray Dalton",
                        "2026-12-27T08:03:00+01:00","2026-12-27T08:07:00+01:00")
        self.make(dt("2026-12-27T08:04:00"),first)
        b=self.make(self.now,clock=1440)
        self.assertEqual(b.rows[0][3],"played")
    def test_late_story_same_track_then_hidden(self):
        result=self.selector.select(self.now,None)
        self.assertFalse(self.state.make(result,self.chart,self.now,0,lambda *_:"").fact)
        late=self.state.make(result,self.chart,self.now,125,self.fact)
        self.assertTrue(late.fact)
        self.state.confirm(late,130)
        self.assertTrue(self.state.make(result,self.chart,self.now,219,self.fact).fact)
        self.assertFalse(self.state.make(result,self.chart,self.now,220,self.fact).fact)

class TestFacts(unittest.TestCase):
    def test_curated_versions_exact_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=FactCache(Path(tmp)/"facts.json", start_worker=False)
            self.assertIn("Elvis",cache.get("Alannah Myles","Black Velvet (Albumversie)"))
            self.assertIn("nporadio2.nl",cache.source("Maroon 5","Memories"))
            self.assertFalse(cache.get("Other Artist","Memories"))
            rows=json.loads(SEED.read_text())
            self.assertEqual(len(rows),len({identity(r["artist"],r["song"]) for r in rows}))
            self.assertTrue(all(0<len(r["text"])<=MAX_FACT and r["source"].startswith("https://") for r in rows))
    def test_nonblocking_queue_dedup_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"facts.json"
            cache=FactCache(path,start_worker=False)
            cache.schedule("Artist","Track")
            cache.schedule("Artist","Track")
            cache.schedule("Maroon 5","Memories")
            self.assertEqual(cache.jobs.qsize(),1)
            cache.entries[identity("Artist","Track")]={"text":"Een feit.","source":"https://example.test"}
            cache.save()
            restored=FactCache(path,start_worker=False)
            restored.schedule("Artist","Track")
            self.assertEqual(restored.get("Artist","Track"),"Een feit.")
            self.assertEqual(restored.jobs.qsize(),0)
    def test_worker_stores_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            metadata=Mock()
            metadata.lookup.return_value=("Een feit.","https://example.test")
            path=Path(tmp)/"facts.json"
            cache=FactCache(path,metadata=metadata)
            cache.schedule("New artist","New track")
            cache.jobs.join()
            self.assertEqual(cache.get("New artist","New track"),"Een feit.")
            self.assertTrue(path.exists())
    def test_musicbrainz_exact_artist_title_only(self):
        m=Metadata()
        song={"title":"Test song","score":100,"id":"abc","first-release-date":"1999-01-02",
              "artist-credit":[{"name":"Real artist"}],"releases":[]}
        with patch.object(m,"get",return_value={"recordings":[song]}):
            self.assertIsNone(m.musicbrainz("Wrong artist","Test song"))
            self.assertIn("1999",m.musicbrainz("Real artist","Test song")[0])
    def test_musicbrainz_ambiguous_recordings_rejected(self):
        m=Metadata()
        first={"title":"Test song","score":100,"id":"abc","first-release-date":"1999-01-02",
              "artist-credit":[{"name":"Real artist"}],"releases":[]}
        with patch.object(m,"get",return_value={"recordings":[first,dict(first,id="def",**{"first-release-date":"2005"})]}):
            self.assertIsNone(m.musicbrainz("Real artist","Test song"))
    def test_provider_backoff_avoids_repeated_requests(self):
        m=Metadata()
        response=Mock(status_code=429,headers={"Retry-After":"120"})
        response.raise_for_status.side_effect=RuntimeError("throttled")
        with patch("song_facts.requests.get",return_value=response) as http:
            with self.assertRaises(RuntimeError):
                m.get("https://example.test/api",{})
            with self.assertRaises(RuntimeError):
                m.get("https://example.test/api",{})
            http.assert_called_once()

    def test_wikidata_exact_performer_required(self):
        def claim(value):
            return {"mainsnak":{"datavalue":{"value":value}}}
        song={"labels":{"en":{"value":"Example Song"}},"claims":{
            "P175":[claim({"id":"Q2"})],"P86":[claim({"id":"Q3"})],"P31":[claim({"id":"Q7366"})]}}
        related={"Q2":{"labels":{"en":{"value":"Right Artist"}}},"Q3":{"labels":{"en":{"value":"Composer"}}}}
        metadata=Metadata()
        page={"query":{"pages":{"1":{"pageprops":{"wikibase_item":"Q1"}}}}}
        with patch.object(metadata,"get",return_value=page),patch.object(metadata,"entities",side_effect=[{"Q1":song},related]):
            self.assertIn("Composer",metadata.wikidata("Right Artist","Example Song")[0])
        with patch.object(metadata,"get",return_value=page),patch.object(metadata,"entities",side_effect=[{"Q1":song},related]*2):
            self.assertIsNone(metadata.wikidata("Wrong Artist","Example Song"))
        song["claims"]["P31"]=[claim({"id":"Q482994"})] # album, not song
        with patch.object(metadata,"get",return_value=page),patch.object(metadata,"entities",side_effect=[{"Q1":song}]*2):
            self.assertIsNone(metadata.wikidata("Right Artist","Example Song"))

class TestApp(unittest.TestCase):
    def test_repeated_same_key_uploads_once(self):
        import sys
        import types
        from unittest.mock import patch
        now=dt("2026-12-27T08:28:00")
        chart=make_chart()
        result=chart.at(now)
        from track_cover import get_track_cover
        track_cover=types.SimpleNamespace(get_track_cover=get_track_cover)
        with patch.dict(sys.modules,{"track_cover":track_cover}):
            import app
            covers=Mock()
            covers.get.return_value=None
            facts=Mock()
            facts.get.return_value="Een feit."
            with patch.object(app,"CoverCache",return_value=covers),patch.object(app,"FactCache",return_value=facts),patch.object(app,"get_now_playing",return_value=result),patch.object(app,"get_cached_chart",return_value=chart),patch.object(app,"datetime") as clock,patch.object(app,"check_artmode",return_value=True),patch.object(app,"create_now_playing_image",return_value="test.jpg") as render,patch.object(app,"upload_to_samsung_frame",return_value="new") as upload,patch.object(app.time,"sleep",side_effect=[None,KeyboardInterrupt]):
                clock.now.return_value=now
                with self.assertRaises(KeyboardInterrupt):
                    app.main()
                render.assert_called_once()
                upload.assert_called_once()

class TestRichVisual(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        path=Path(self.tmp.name)
        self.bg=path/"bg.jpg"; self.out=path/"out.jpg"
        Image.new("RGB",(1920,1080),"#BA8855").save(self.bg)
        self.rows=tuple((100-i,f"Artist {i} very long name",f"Song {i} and a long title","current" if i==3 else "upcoming") for i in range(16))
    def tearDown(self):
        self.tmp.cleanup()
    def test_rich_music_fact_all_rows_and_no_trend(self):
        labels=[]
        original=ImageDraw.ImageDraw.text
        def record(draw,xy,text,*a,**kw):
            labels.append((xy,text))
            return original(draw,xy,text,*a,**kw)
        story="Dit is een verrassend achtergrondverhaal met meerdere zinnen over de artiest en de geschiedenis van het lied. " * 3
        with patch.object(art,"BACKGROUND_IMAGE",str(self.bg)),patch.object(ImageDraw.ImageDraw,"text",record):
            art.create_now_playing_image("Artist","Song",None,str(self.out),rank=97,previous=100,
                 next_artist="Next",next_song="Title",rich_layout=True,fact=story,hour_rows=self.rows,hour_heading="Dit uur")
        words=" ".join(t for _,t in labels)
        self.assertNotIn("Vorig jaar",words)
        self.assertIn("verrassend",words)
        self.assertIn("Hierna gepland",words)
        for i in range(16):
            self.assertTrue(any(f"{100-i}  Artist {i} " in t for _,t in labels))
        for (x,y),t in labels:
            self.assertTrue(0<=x<3840 and 0<=y<2160)
        with Image.open(self.out) as img:
            self.assertEqual(img.size,(3840,2160))
    def test_news_all_rows_and_no_cover_fetch(self):
        labels=[]
        original=ImageDraw.ImageDraw.text
        def record(draw,xy,text,*a,**kw):
            labels.append(text)
            return original(draw,xy,text,*a,**kw)
        with patch.object(art,"BACKGROUND_IMAGE",str(self.bg)),patch.object(art,"_cached_cover") as cover,patch.object(ImageDraw.ImageDraw,"text",record):
            art.create_now_playing_image("Old artist","Old title","https://example.test",str(self.out),
                                         news=True,hour_rows=self.rows,hour_heading="Komend uur",rich_layout=True)
            cover.assert_not_called()
        self.assertNotIn("Old title",labels)
        self.assertIn("Komend uur",labels)
        self.assertTrue(all(any(f"#{100-i}  Artist {i} " in t for t in labels) for i in range(16)))
    def test_cover_cache_same_url_not_requested_twice(self):
        b=io.BytesIO()
        Image.new("RGB",(80,80),"white").save(b,format="PNG")
        with patch.object(art,"_cover_cache",(None,None)),patch.object(art.requests,"get",return_value=Mock(content=b.getvalue())) as get:
            x=art._cached_cover("https://example.test/cover.png")
            y=art._cached_cover("https://example.test/cover.png")
            self.assertIs(x,y)
            get.assert_called_once()
