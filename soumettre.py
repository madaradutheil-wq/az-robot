"""Robot de soumission : tourne sur GitHub Actions (gratuit), même PC éteint.

a_soumettre.json (rempli par AZ Clipper) : [{"cle", "campagne": lien de la campagne, "tiktok": id Zernio, "titre"}].
30 min après la publication du TikTok, le robot ouvre le lien de la campagne avec ta session enregistrée,
trouve la case du lien, colle le lien du TikTok et clique sur Soumettre. Une seule fois par clip.
Secrets : ZERNIO (clé), SESSION (ta connexion aux plateformes, fichier session.json). ESSAI=1 : ne clique pas le dernier bouton.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ICI = Path(__file__).parent
LISTE = ICI / "a_soumettre.json"
ATTENTE = timedelta(minutes=30)
CHAMP = re.compile(r"lien|link|url|tiktok|http|vid[ée]o|post", re.I)
OUVRIR = re.compile(r"soumettre|submit|envoyer|ajouter|add|upload|participer", re.I)
VALIDER = re.compile(r"soumettre|submit|envoyer|send|confirmer|confirm|valider|post", re.I)
REUSSI = re.compile(r"merci|thank|soumis|submitted|envoy[ée]|success|re[çc]u|pending|en attente|review", re.I)


def lien_publie(cle_zernio: str, pid: str) -> tuple[str, datetime] | None:
    r = requests.get(f"https://zernio.com/api/v1/posts/{pid}", headers={"Authorization": f"Bearer {cle_zernio}"}, timeout=60)
    if not r.ok:
        return None
    p = r.json().get("post") or {}
    if p.get("status") in ("failed", "cancelled"):
        return ("", datetime.min.replace(tzinfo=timezone.utc))
    pf = next((x for x in p.get("platforms", []) if x.get("platformPostUrl") and x.get("publishedAt")), None)
    if not pf:
        return None
    return pf["platformPostUrl"], datetime.fromisoformat(pf["publishedAt"].replace("Z", "+00:00"))


def _visibles(loc):
    return [loc.nth(i) for i in range(loc.count()) if loc.nth(i).is_visible()]


def _champ(page):
    for el in _visibles(page.locator("input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=search]), textarea")):
        info = " ".join(filter(None, [el.get_attribute(a) for a in ("placeholder", "aria-label", "name", "type", "id")]))
        if CHAMP.search(info):
            return el
    return None


def _bouton(page, motif):
    b = [el for el in _visibles(page.locator("button, [role=button], input[type=submit]"))
         if motif.search((el.inner_text() or el.get_attribute("value") or "").strip()) and el.is_enabled()]
    return b[-1] if b else None


def soumettre(page, campagne: str, lien: str, essai: bool = False) -> str:
    """Remplit le formulaire de n'importe quelle campagne. Renvoie "ok", "essai" ou la raison de l'échec."""
    page.goto(campagne, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)
    champ = _champ(page)
    if not champ:  # le formulaire est souvent derrière un bouton « Soumettre »
        b = _bouton(page, OUVRIR)
        if not b:
            return "pas de bouton de soumission sur la page (session expirée ?)"
        b.click()
        page.wait_for_timeout(2500)
        champ = _champ(page)
    if not champ:
        return "case du lien introuvable"
    champ.fill(lien)
    page.wait_for_timeout(800)
    b = _bouton(page, VALIDER)
    if not b:
        return "bouton de validation introuvable"
    if essai:
        return "essai"
    b.click()
    page.wait_for_timeout(5000)
    texte = page.locator("body").inner_text()
    vide = not champ.is_visible() or not champ.input_value()
    return "ok" if REUSSI.search(texte) or vide else "pas de confirmation après le clic"


def main() -> int:
    from playwright.sync_api import sync_playwright
    essai_campagne = os.environ.get("ESSAI_CAMPAGNE", "").strip()
    if essai_campagne:  # bouton « Run workflow » : remplit sans jamais cliquer sur Soumettre, et prend une capture
        with sync_playwright() as pw:
            nav = pw.chromium.launch()
            page = nav.new_context(storage_state=json.loads(os.environ.get("SESSION") or "{}") or None, locale="fr-FR",
                                   viewport={"width": 1280, "height": 900}).new_page()
            print("essai :", soumettre(page, essai_campagne, "https://www.tiktok.com/@essai/video/1", essai=True))
            corps = page.locator("body").inner_text()
            print("connecté :", not re.search(r"Se connecter|Sign in|Log in", corps), "| boutons :",
                  [b.inner_text().strip()[:30] for b in page.locator("button:visible").all()][:15])
            page.screenshot(path=str(ICI / "capture_essai.png"), full_page=True)
            nav.close()
        return 0
    liste = json.loads(LISTE.read_text(encoding="utf-8")) if LISTE.exists() else []
    essai = os.environ.get("ESSAI") == "1"
    maintenant = datetime.now(timezone.utc)
    prets = []
    for x in liste:
        if x.get("fait") or not x.get("campagne", "").startswith("http"):
            continue
        r = lien_publie(os.environ["ZERNIO"], x["tiktok"])
        if r and not r[0]:
            x.update(fait=True, resultat="TikTok raté sur Zernio")
        elif r and maintenant >= r[1] + ATTENTE:
            prets.append((x, r[0]))
    if prets:
        session = json.loads(os.environ.get("SESSION") or "{}") or None
        with sync_playwright() as pw:
            nav = pw.chromium.launch()
            ctx = nav.new_context(storage_state=session, locale="fr-FR", viewport={"width": 1280, "height": 900})
            for x, lien in prets:
                page = ctx.new_page()
                try:
                    res = soumettre(page, x["campagne"], lien, essai)
                except Exception as e:
                    res = f"erreur : {str(e)[:150]}"
                page.screenshot(path=str(ICI / f"capture_{re.sub(r'[^\w]', '_', x['cle'])}.png"))
                page.close()
                x.update(lien=lien, resultat=res, essais=x.get("essais", 0) + 1, quand=maintenant.isoformat(timespec="minutes"))
                x["fait"] = res == "ok" or x["essais"] >= 3  # 3 essais maximum, jamais de doublon
                print(x["cle"], res)
            nav.close()
    LISTE.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
