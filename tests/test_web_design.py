"""Protect the user-provided drawings and stylesheet while adding behaviour."""
import re
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class OriginalDesignTests(unittest.TestCase):
    def test_original_stylesheet_and_every_svg_are_preserved(self):
        original=(ROOT/'docs/reference/index.html').read_text(encoding='utf-8-sig')
        page=(ROOT/'pet_server/web/index.html').read_text(encoding='utf-8-sig')
        stylesheet=(ROOT/'pet_server/web/style.css').read_text(encoding='utf-8-sig')
        self.assertEqual(re.search(r'<style>([\s\S]*?)</style>',original).group(1),stylesheet)
        self.assertEqual(re.findall(r'<svg\b[\s\S]*?</svg>',original),re.findall(r'<svg\b[\s\S]*?</svg>',page))

    def test_new_controls_remain_inside_existing_device_tab(self):
        from html.parser import HTMLParser
        class Panels(HTMLParser):
            def __init__(self):
                super().__init__();self.current=None;self.found={}
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if tag=='section':self.current=attrs.get('id')
                if attrs.get('id') in ['tokenRow','controlDetails','skillDetails','skillForm']:
                    self.found[attrs['id']]=self.current
            def handle_endtag(self,tag):
                if tag=='section':self.current=None
        parser=Panels();parser.feed((ROOT/'pet_server/web/index.html').read_text(encoding='utf-8'))
        self.assertEqual(parser.found,dict.fromkeys(['tokenRow','controlDetails','skillDetails','skillForm'],'tDev'))
