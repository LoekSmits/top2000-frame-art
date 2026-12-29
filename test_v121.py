"""Regression tests for real-world v1.2.0 feedback."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from test_v120 import make_chart
from test_v116 import dt, art
from presentation import DisplayState
from song_facts import FactCache
from PIL import Image, ImageDraw

class Test121(unittest.TestCase):
    def test_fact_waits_until_successful_display(self):
        chart=make_chart(); state=DisplayState(); now=dt('2026-12-27T08:28:00'); track=chart.at(now)
        state.make(track,chart,now,0,lambda *_:'')
        for clock in (100,110,180):
            v=state.make(track,chart,now,clock,lambda *_:'Fact')
            self.assertEqual(v.fact,'Fact')
        state.confirm(v,180)
        self.assertTrue(state.make(track,chart,now,269,lambda *_:'Fact').fact)
        self.assertFalse(state.make(track,chart,now,270,lambda *_:'Fact').fact)
    def test_priority_promotes_current_track_without_duplicate_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=FactCache(Path(tmp)/'facts.json',start_worker=False)
            c.schedule('First','Track');c.schedule('Current','Song');c.schedule('Current','Song',priority=0)
            item=c.jobs.get_nowait();self.assertEqual(item[2:],('current|song','Current','Song',None))
            self.assertEqual(c.pending['current|song'],item[:2]);c.jobs.task_done()
            self.assertEqual(c.jobs.qsize(),2)
            c.schedule('Current','Song',priority=0);self.assertEqual(c.jobs.qsize(),2)
    def test_seed_current_and_next_hour_and_chart_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=FactCache(Path(tmp)/'facts.json',start_worker=False)
            for artist,title in [('Henk Westbroek','Zelfs Je Naam Is Mooi'),('Madness','One Step Beyond'),('AC/DC','Let There Be Rock'),('Acda & De Munnik','Niet Of Nooit Geweest'),('The Band','The Weight'),("Guns N' Roses",'Patience'),('David Bowie','Sound And Vision'),('Rowwen Hèze','Auto Vliegtuug'),("Gilbert O'Sullivan",'Nothing Rhymed'),('Prince',"Sign 'O' The Times (Albumversie)"),('Linkin Park',"What I've Done"),('Boudewijn de Groot','Jimmy'),('Keane','Sovereign Light Cafe'),('Ike & Tina Turner','River Deep Mountain High'),('Neil Young','Like A Hurricane (Albumversie)'),('John Legend','All Of Me')]:
                self.assertTrue(c.get(artist,title),(artist,title))
    def test_sidebar_colors_distinguishable(self):
        img=Image.new('RGB',(3840,2160),'#947A62')
        labels=[];original=art._panel_text
        def record(draw,xy,text,*a,**kw):
            labels.append((text,kw.get('fill')));return original(draw,xy,text,*a,**kw)
        with patch.object(art,'_panel_text',record):
            art._hour_sidebar(img,'Dit uur · planning',((4,'Past','Song','past'),(3,'Played','Song','played'),(2,'Current','Song','current'),(1,'Next','Song','upcoming')))
        self.assertIn(('4  Past','#FFE0A4'),labels)
        self.assertIn(('✓ 3  Played','#ABFFC5'),labels)
        self.assertIn(('▸ 2  Current','white'),labels)
        self.assertIn(('1  Next','white'),labels)
        self.assertEqual(img.getpixel((3029,510)),(255,208,123));self.assertEqual(img.getpixel((3029,638)),(112,255,158));self.assertEqual(img.getpixel((3029,766)),(255,89,109))
