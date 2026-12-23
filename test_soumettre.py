"""python robot/test_soumettre.py : le robot sur deux faux sites de campagne (formulaire visible, formulaire derrière un bouton)."""
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import soumettre as s

DIRECT = """<h1>Campagne Squeezie</h1><input placeholder="Colle le lien de ton TikTok"><button>Soumettre</button>
<script>document.querySelector('button').onclick=()=>{document.body.dataset.recu=document.querySelector('input').value;
document.body.insertAdjacentHTML('beforeend','<p>Merci, soumission reçue</p>')}</script>"""
CACHE = """<h1>Campaign</h1><button id=o>Submit content</button><div id=d hidden><label>Video URL <input aria-label="Video URL" name=url></label>
<button id=v>Confirm</button></div><script>o.onclick=()=>d.hidden=false;
v.onclick=()=>{document.body.dataset.recu=document.querySelector('[name=url]').value;d.remove()}</script>"""
RIEN = "<h1>Connecte-toi</h1><a href=#>Se connecter</a>"

t = Path(tempfile.mkdtemp())
with sync_playwright() as pw:
    nav = pw.chromium.launch(channel="chrome")  # Chrome du PC ; sur GitHub le robot a son propre Chromium
    for nom, html, attendu in (("direct", DIRECT, "ok"), ("cache", CACHE, "ok"), ("rien", RIEN, "pas de bouton")):
        f = t / f"{nom}.html"
        f.write_text(html, encoding="utf-8")
        page = nav.new_page()
        res = s.soumettre(page, f.as_uri(), "https://www.tiktok.com/@az/video/1")
        assert res.startswith(attendu), (nom, res)
        if attendu == "ok":
            assert page.locator("body").get_attribute("data-recu") == "https://www.tiktok.com/@az/video/1", nom
        page2 = nav.new_page()  # mode essai : remplit mais ne clique pas
        if attendu == "ok":
            assert s.soumettre(page2, f.as_uri(), "https://x", essai=True) == "essai"
            assert page2.locator("body").get_attribute("data-recu") is None
    nav.close()
print("ok")
