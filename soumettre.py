"""Robot de soumission : tourne sur GitHub Actions (gratuit), même PC éteint.

a_soumettre.json (rempli par AZ Clipper) : [{"cle", "campagne": lien de la campagne, "tiktok": id Zernio, "titre"}].
Le robot retrouve tout seul le Reel du même clip dans Zernio et le note dans "reel".
Dès que le TikTok (puis le Reel) est publié, il ouvre le lien de la campagne avec ta session enregistrée,
trouve la case du lien, colle le lien et clique sur Soumettre. Une seule fois par vidéo.
Secrets : ZERNIO (clé), SESSION (ta connexion aux plateformes, fichier session.json). ESSAI=1 : ne clique pas le dernier bouton.
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ICI = Path(__file__).parent
LISTE = ICI / "a_soumettre.json"
AVANCE = timedelta(hours=2)  # GitHub ne passe que toutes les 30 à 60 min : le robot reste allumé si un clip sort bientôt
DUREE_MAX = timedelta(hours=4)  # GitHub coupe à 6 h
ATTENTE = timedelta(minutes=1)  # les campagnes veulent le lien DANS les 30 min après la publication
CHAMP = re.compile(r"lien|link|url|tiktok|http|vid[ée]o|post", re.I)
OUVRIR = re.compile(r"soumettre|submit|envoyer|ajouter|add|upload|participer", re.I)
VALIDER = re.compile(r"soumettre|submit|envoyer|send|confirmer|confirm|valider|post", re.I)
REUSSI = re.compile(r"merci|thank|soumis|submitted|envoy[ée]|success|re[çc]u|pending|en attente|review", re.I)
SANS_CONFIRMATION = "pas de confirmation après le clic"
RESULTATS = ("lien", "resultat", "essais", "quand", "fait", "reel")  # ce que le robot écrit ; le reste vient du PC


def lien_publie(cle_zernio: str, pid: str) -> tuple[str | None, datetime] | None:
    """(lien, publié le) ; (None, prévu le) si pas encore publié ; ("", ...) si raté ; None si Zernio ne répond pas."""
    r = requests.get(f"https://zernio.com/api/v1/posts/{pid}", headers={"Authorization": f"Bearer {cle_zernio}"}, timeout=60)
    if r.status_code in (401, 403):
        print(f"::error::Zernio refuse la clé du robot ({r.status_code}) : secret ZERNIO à remplacer sur GitHub")
        sys.exit(1)
    if not r.ok:
        return None
    p = r.json().get("post") or {}
    if p.get("status") in ("failed", "cancelled"):
        return ("", datetime.min.replace(tzinfo=timezone.utc))
    pf = next((x for x in p.get("platforms", []) if x.get("platformPostUrl") and x.get("publishedAt")), None)
    if not pf:
        prevu = p.get("scheduledFor")
        return None, datetime.fromisoformat(prevu.replace("Z", "+00:00")) if prevu else datetime.max.replace(tzinfo=timezone.utc)
    return pf["platformPostUrl"], datetime.fromisoformat(pf["publishedAt"].replace("Z", "+00:00"))


def trouver_reels(cle_zernio: str, liste: list) -> None:
    """Le Reel d'un clip = le post Instagram prévu à la même heure avec la même légende que son TikTok."""
    sans = [x for x in liste if not x.get("fait") and not x.get("reel") and not x.get("essai")]
    if not sans:
        return
    # shortcut: 100 posts les plus tardifs, paginer si plus de 50 clips sont programmés d'avance
    r = requests.get("https://zernio.com/api/v1/posts?limit=100", headers={"Authorization": f"Bearer {cle_zernio}"}, timeout=60)
    if not r.ok:
        return
    posts = r.json().get("posts") or []

    def repere(p):
        return p.get("scheduledFor"), (p.get("content") or "").strip()[:2000]
    reels = {repere(p): p["_id"] for p in posts
             if p.get("status") != "cancelled" and [q["platform"] for q in p["platforms"]] == ["instagram"]}
    tiktoks = {p["_id"]: repere(p) for p in posts}
    for x in sans:
        pid = reels.get(tiktoks.get(x["tiktok"]))
        if pid:
            x["reel"] = {"id": pid}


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
         if motif.search((el.inner_text() or el.get_attribute("value") or "").strip()) and el.is_enabled() and el.get_attribute("aria-disabled") != "true"]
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
    fen = champ.locator("xpath=ancestor::*[@role='dialog'][1]")
    zone = fen if fen.count() else page  # le bouton de la page, derrière la fenêtre, a souvent le même nom
    if essai:
        return "essai"
    for c in _visibles(zone.locator("input[type=checkbox]")):  # « J'ai lu les exigences… »
        if not c.is_checked():
            c.evaluate("e => e.click()")  # la vraie case est cachée sous un dessin : un clic à la souris échoue
    for _ in range(10):  # le site vérifie le lien avant d'activer le bouton
        b = _bouton(zone, VALIDER)
        if b:
            break
        page.wait_for_timeout(1000)
    if not b:
        return "le site refuse ce lien (compte pas lié à Content Rewards, ou publié il y a plus de 30 min)"
    avant = set(page.locator("body").inner_text().splitlines())
    b.evaluate("e => e.click()")  # passe même si le bandeau des cookies est devant
    page.wait_for_timeout(5000)
    nouveau = "\n".join(l for l in page.locator("body").inner_text().splitlines() if l not in avant)
    vide = not champ.is_visible() or not champ.input_value()
    return "ok" if REUSSI.search(nouveau) or vide else SANS_CONFIRMATION


def passage(liste: list) -> bool:
    """Soumet les clips publiés. Renvoie True s'il faut repasser bientôt (clip qui sort dans moins de 2 h, ou à réessayer)."""
    from playwright.sync_api import sync_playwright
    essai = os.environ.get("ESSAI") == "1"
    maintenant = datetime.now(timezone.utc)
    prets, bientot = [], False
    trouver_reels(os.environ["ZERNIO"], liste)
    for x, d, pid in [(x, x, x["tiktok"]) for x in liste] + [(x, x["reel"], x["reel"]["id"]) for x in liste if x.get("reel")]:
        if d.get("fait") or not x.get("campagne", "").startswith("http"):
            continue
        r = lien_publie(os.environ["ZERNIO"], pid)
        if not r:
            bientot = True
        elif r[0] == "":
            d.update(fait=True, resultat="publication ratée sur Zernio")
        elif r[0] and maintenant >= r[1] + ATTENTE:
            prets.append((x, d, r[0]))
        elif r[1] <= maintenant + AVANCE:
            bientot = True
    if prets:
        session = json.loads(os.environ.get("SESSION") or "{}") or None
        with sync_playwright() as pw:
            nav = pw.chromium.launch()
            ctx = nav.new_context(storage_state=session, locale="fr-FR", viewport={"width": 1280, "height": 900})
            for x, d, lien in prets:
                page = ctx.new_page()
                try:
                    res = soumettre(page, x["campagne"], lien, essai or bool(x.get("essai")))  # "essai": remplit sans cliquer
                except Exception as e:
                    res = f"erreur : {str(e)[:150]}"
                page.close()
                d.update(lien=lien, resultat=res, essais=d.get("essais", 0) + 1, quand=maintenant.isoformat(timespec="minutes"))
                # après le clic on ne réessaie jamais : ça ferait une double soumission
                d["fait"] = res in ("ok", "essai", SANS_CONFIRMATION) or d["essais"] >= 10  # toutes les 2 min : couvre les 30 min autorisées
                bientot = bientot or not d["fait"]
                print(f"::notice::{x['cle']} {'TikTok' if d is x else 'Reel'} {res}")
            nav.close()
    return bientot


def fusion(distante: list, liste: list) -> list:
    """Les clips du dépôt (le PC a pu en ajouter) avec les résultats du robot."""
    miens = {x["cle"]: {k: x[k] for k in RESULTATS if k in x} for x in liste}
    return [{**x, **miens.get(x["cle"], {})} for x in distante]


def synchro(liste: list) -> list:
    """Enregistre les résultats sur GitHub tout de suite et récupère les clips ajoutés entre-temps."""
    def git(*a):
        return subprocess.run(["git", "-C", str(ICI), "-c", "user.name=robot", "-c", "user.email=robot@users.noreply.github.com", *a]).returncode
    for _ in range(3):
        if git("fetch", "-q", "origin", "main") or git("reset", "-q", "--hard", "origin/main"):
            time.sleep(5)
            continue
        distante = json.loads(LISTE.read_text(encoding="utf-8"))
        liste = fusion(distante, liste)
        if liste == distante:
            return liste
        LISTE.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
        if git("commit", "-qam", "soumissions") == 0 and git("push", "-q", "origin", "HEAD:main") == 0:
            return liste
    print("::error::résultats pas enregistrés sur GitHub")
    return liste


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
            nav.close()
        return 0
    liste = json.loads(LISTE.read_text(encoding="utf-8")) if LISTE.exists() else []
    fin = datetime.now(timezone.utc) + DUREE_MAX
    while True:
        encore = passage(liste)
        if os.environ.get("GITHUB_ACTIONS"):  # jamais sur le PC : synchro remet le dossier à zéro
            liste = synchro(liste)
        if not encore or datetime.now(timezone.utc) > fin:
            break
        time.sleep(120)
    return 0


if __name__ == "__main__":
    sys.exit(main())
