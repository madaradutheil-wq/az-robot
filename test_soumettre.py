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
FENETRE = """<button onclick="document.body.dataset.recu='mauvais bouton'">Soumettre le clip</button><p>Pas déjà soumis</p>
<div role=dialog><input type=url placeholder="Colle un lien"><input type=checkbox id=c><button id=b aria-disabled=true>Soumettre le clip</button></div>
<script>c.onchange=()=>setTimeout(()=>b.setAttribute('aria-disabled','false'),1500);
b.onclick=()=>{if(b.getAttribute('aria-disabled')=='true')return;document.body.dataset.recu=document.querySelector('[type=url]').value;document.querySelector('[role=dialog]').remove()}</script>"""  # comme Content Rewards
REFUS = FENETRE.replace("c.onchange", "c.onclick=()=>0;window.x")
RIEN = "<h1>Connecte-toi</h1><a href=#>Se connecter</a>"

# Reels : même heure et même légende que le TikTok, jamais un autre ; la fusion garde les clips ajoutés par le PC
def _p(i, pf, h, txt, etat="scheduled"):
    return {"_id": i, "status": etat, "scheduledFor": h, "content": txt, "platforms": [{"platform": pf}]}


class _R:
    ok = True

    def json(self):
        return {"posts": [_p("t1", "tiktok", "18h", "a"), _p("r1", "instagram", "18h", "a "), _p("t2", "tiktok", "21h", "b"),
                          _p("r2", "instagram", "21h", "autre"), _p("t3", "tiktok", "22h", "c"), _p("r3", "instagram", "22h", "c", "cancelled")]}


vrai_get, s.requests.get = s.requests.get, lambda *a, **k: _R()
l = [{"cle": f"k:{i}", "tiktok": f"t{i}"} for i in (1, 2, 3)]
s.trouver_reels("x", l)
s.requests.get = vrai_get
assert [x.get("reel") for x in l] == [{"id": "r1"}, None, None], l
assert s.fusion([{"cle": "a", "campagne": "neuf"}, {"cle": "b"}], [{"cle": "a", "campagne": "vieux", "fait": True}]) == [
    {"cle": "a", "campagne": "neuf", "fait": True}, {"cle": "b"}]

t = Path(tempfile.mkdtemp())
with sync_playwright() as pw:
    nav = pw.chromium.launch(channel="chrome")  # Chrome du PC ; sur GitHub le robot a son propre Chromium
    for nom, html, attendu in (("direct", DIRECT, "ok"), ("cache", CACHE, "ok"), ("fenetre", FENETRE, "ok"), ("refus", REFUS, "le site refuse"), ("rien", RIEN, "pas de bouton")):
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
