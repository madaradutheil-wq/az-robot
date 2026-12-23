"""Lance-le une fois : un Chrome s'ouvre, connecte-toi à tes plateformes de campagnes (Whop, Reach...), puis appuie sur Entrée ici.
Ta connexion est enregistrée dans session.json, à coller toi-même dans le secret SESSION de GitHub. Ne la partage avec personne."""
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    ctx = pw.chromium.launch(channel="chrome", headless=False).new_context(locale="fr-FR")
    ctx.new_page().goto("https://whop.com/login/")
    input("Connecte-toi à toutes tes plateformes dans la fenêtre Chrome (un onglet par site), puis appuie sur Entrée ici… ")
    ctx.storage_state(path=str(Path(__file__).parent / "session.json"))
print("Connexion enregistrée dans session.json.")
