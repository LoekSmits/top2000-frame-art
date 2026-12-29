import unittest
from unittest.mock import patch, Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import timedelta
from io import BytesIO
from PIL import Image
from test_v116 import fixture, dt
from now_playing import Chart, NowPlaying, SourceSelector, parse_rest, next_poll_interval, is_fresh
from catalog import Catalog, image_url, search_match
from cover_cache import CoverCache, download
from npo_facts import verified_page

PATH="/muziek/nummers/1e9f477f-1584-4f9a-b360-c6e6d4728d44/als-het-vuur-gedoofd-is"
COVER="https://npo-artistdb.b-cdn.net/images/verified-cover.jpg"
ARTIST="Acda en De Munnik"
SONG="Als Het Vuur Gedoofd Is"
SEARCH=f'<main><a href="{PATH}"><p>Track</p><p>Als het vuur gedoofd is - Acda &amp; De Munnik</p></a></main>'
PAGE=f'<main><h1>Als het vuur gedoofd is - Acda &amp; De Munnik</h1><img alt="Als het vuur gedoofd is" src="{COVER}"></main>'

class TestCatalog(unittest.TestCase):
    def test_exact_match_alias(self):
        self.assertEqual(search_match(SEARCH,ARTIST,SONG),PATH)
        self.assertIsNone(search_match(SEARCH,ARTIST,"Other"))
        self.assertIsNone(search_match(SEARCH,"Other",SONG))
        other=PATH.replace("1e9f477f","1e9f477a")
        self.assertIsNone(search_match(SEARCH+SEARCH.replace(PATH,other),ARTIST,SONG))

    def test_catalog_search_and_cover(self):
        cat=Catalog()
        with patch.object(cat,"html",side_effect=[SEARCH,PAGE]) as html:
            record=cat.get(ARTIST,SONG)
            self.assertEqual(record.cover,COVER)
            self.assertIn("%26",html.call_args_list[0].args[0])
            self.assertEqual(cat.get(ARTIST,SONG),record)
            self.assertEqual(html.call_count,2)

    def test_wrong_page_then_search(self):
        cat=Catalog()
        with patch.object(cat,"html",side_effect=[PAGE.replace("Acda &amp; De Munnik","Other"),SEARCH,PAGE]):
            record=cat.get(ARTIST,SONG,PATH.replace("1e9f477f","1e9f477a"))
            self.assertEqual(record.cover,COVER)

    def test_url_validation(self):
        self.assertEqual(image_url(COVER),COVER)
        for url in ["http://npo-artistdb.b-cdn.net/a.jpg","https://example.test/a.jpg","https://npo-artistdb.b-cdn.net/a.mp3","https://npo-artistdb.b-cdn.net:80/a.jpg"]:
            self.assertIsNone(image_url(url))

    def test_prefetch_dedupe_and_late_arrival(self):
        with TemporaryDirectory() as temp:
            cache=CoverCache(Mock(),temp,start_worker=False)
            cache.schedule(ARTIST,SONG,COVER)
            cache.schedule("Acda & De Munnik",SONG,COVER)
            self.assertEqual(cache.jobs.qsize(),1)
            self.assertIsNone(cache.get(ARTIST,SONG))
            key=cache.jobs.get_nowait()[2]
            buf=BytesIO()
            Image.new("RGB",(100,100)).save(buf,"JPEG")
            cache.store(key,buf.getvalue())
            self.assertTrue(cache.get("Acda & De Munnik",SONG).is_file())
            self.assertIsNone(cache.get(ARTIST,"Other"))
            self.assertEqual(len(list(Path(temp).glob("*.jpg"))),1)

    def test_cover_fallback(self):
        with TemporaryDirectory() as temp:
            cat=Mock()
            cat.get.return_value=Mock(cover=COVER)
            cache=CoverCache(cat,temp,start_worker=False)
            with patch("cover_cache.download",side_effect=[None,b"image"]) as get,patch("cover_cache.get_track_cover") as lastfm:
                self.assertEqual(cache.resolve(ARTIST,SONG,None,PATH),(b"image","NPO catalog"))
                lastfm.assert_not_called()
                self.assertEqual(get.call_count,2)

    def test_image_download_rejects_non_image(self):
        response=Mock(status_code=200,headers={"Content-Type":"audio/mpeg"})
        with patch("cover_cache.requests.get") as get:
            get.return_value.__enter__.return_value=response
            self.assertIsNone(download(COVER))
            response.iter_content.assert_not_called()

class TestTiming(unittest.TestCase):
    def setUp(self):
        self.chart=Chart(2026,fixture())
        self.now=dt("2026-12-27T08:36:00")
        self.item={"artist":"Xavier Rudd","title":"#1276: Follow The Sun","startdatetime":"2026-12-27T08:35:40","enddatetime":"2026-12-27T08:39:50","image_url_400x400":COVER}

    def test_rest_local_time_verified(self):
        track=parse_rest({"data":[self.item]},self.now,self.chart)
        self.assertEqual(track.provider,"npo-tracks")
        self.assertEqual(track.from_time,"2026-12-27T08:35:40+01:00")
        selector=SourceSelector()
        selector.chart=self.chart
        selector.rest_track=track
        selected=selector.select(self.now,None)
        self.assertEqual((selected.rank,selected.source),(1276,"live"))

    def test_rest_wrong_rank_artist_expired_future(self):
        for changed in [{"title":"#1277: Follow The Sun"},{"artist":"Other"},{"enddatetime":"2026-12-27T08:36:00"},{"startdatetime":"2026-12-27T08:36:01"}]:
            self.assertIsNone(parse_rest({"data":[{**self.item,**changed}]},self.now,self.chart))

    def test_rest_newer_actual_beats_overlapping_primary(self):
        selector=SourceSelector()
        selector.chart=self.chart
        selector.rest_track=parse_rest({"data":[self.item]},self.now,self.chart)
        live=NowPlaying("a","Gimme All Your Lovin'","ZZ Top","2026-12-27T08:31:30+01:00","2026-12-27T08:36:12+01:00")
        self.assertEqual(selector.select(self.now,live).rank,1276)

    def test_faster_near_boundary(self):
        track=parse_rest({"data":[self.item]},self.now,self.chart)
        self.assertEqual(next_poll_interval(track,self.now,15),15)
        self.assertEqual(next_poll_interval(track,dt("2026-12-27T08:39:40"),15),5)
        self.assertFalse(is_fresh(track,dt("2026-12-27T08:39:50")))
