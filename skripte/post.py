# -*- coding: utf-8 -*-
"""Veroeffentlicht ein Bild als Instagram-Story oder Feed-Post (Meta Graph API).

Braucht einen Instagram-Professional-Account, der mit einer Facebook-Seite
verknuepft ist, und einen Zugangstoken mit den Rechten
instagram_basic, instagram_content_publish, pages_show_list.

Robust gebaut (16.12.2026):
 - wartet, bis das Bild unter seiner oeffentlichen Adresse wirklich abrufbar ist
   (raw.githubusercontent.com braucht nach einem Commit manchmal ein paar Sekunden)
 - wiederholt Container-Anlage und Veroeffentlichen mehrfach, bevor er aufgibt
 - schreibt Metas Fehlermeldung im Klartext ins Protokoll
"""
import time
import requests

API = "https://graph.facebook.com/v21.0"


class MetaFehler(RuntimeError):
    pass


def _pruefe(r, was):
    if r.ok:
        return r.json()
    try:
        fehler = r.json().get("error", {})
    except ValueError:
        fehler = {"message": r.text[:300]}
    raise MetaFehler(f"{was}: HTTP {r.status_code} - {fehler.get('message')} "
                     f"(code {fehler.get('code')}, subcode {fehler.get('error_subcode')})")


def warte_auf_bild(url, sekunden=120):
    """Erst posten, wenn das Bild oeffentlich abrufbar ist - sonst holt Meta ein 404."""
    ende = time.time() + sekunden
    while time.time() < ende:
        try:
            r = requests.get(url, timeout=20)
            if r.ok and r.headers.get("content-type", "").startswith("image") and len(r.content) > 10_000:
                return
        except requests.RequestException:
            pass
        time.sleep(5)
    raise MetaFehler(f"Bild ist nach {sekunden}s noch nicht abrufbar: {url}")


def _container(account_id, token, **felder):
    r = requests.post(f"{API}/{account_id}/media", data={"access_token": token, **felder}, timeout=60)
    return _pruefe(r, "Container anlegen")["id"]


def _warte_bereit(container_id, token, versuche=36):
    """Meta laedt das Bild erst herunter - erst danach darf veroeffentlicht werden."""
    for _ in range(versuche):
        r = requests.get(f"{API}/{container_id}",
                         params={"fields": "status_code,status", "access_token": token}, timeout=30)
        status = _pruefe(r, "Container-Status").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise MetaFehler(f"Meta konnte das Bild nicht verarbeiten: {r.json()}")
        time.sleep(5)
    raise MetaFehler("Zeitueberschreitung: Container wurde nicht fertig")


def _schon_veroeffentlicht(container_id, token):
    """Schutz gegen Doppel-Posts: war der Container trotz Fehlermeldung schon live?"""
    try:
        r = requests.get(f"{API}/{container_id}",
                         params={"fields": "status_code", "access_token": token}, timeout=30)
        return r.ok and r.json().get("status_code") == "PUBLISHED"
    except requests.RequestException:
        return False


def _veroeffentliche(account_id, token, container_id, versuche=6):
    letzter = None
    for i in range(versuche):
        try:
            r = requests.post(f"{API}/{account_id}/media_publish",
                              data={"creation_id": container_id, "access_token": token}, timeout=90)
            return _pruefe(r, "Veroeffentlichen")["id"]
        except (MetaFehler, requests.RequestException) as e:
            letzter = e
            print(f"  Versuch {i + 1}/{versuche} fehlgeschlagen: {e}")
            time.sleep(15 * (i + 1))
            if _schon_veroeffentlicht(container_id, token):
                print("  ... ist aber doch live gegangen.")
                return f"container:{container_id}"
    raise letzter


def _poste(account_id, token, bild_url, runden=3, **felder):
    warte_auf_bild(bild_url)
    letzter = None
    for runde in range(runden):
        try:
            cid = _container(account_id, token, image_url=bild_url, **felder)
            _warte_bereit(cid, token)
            return _veroeffentliche(account_id, token, cid)
        except (MetaFehler, requests.RequestException) as e:
            letzter = e
            print(f"Runde {runde + 1}/{runden} gescheitert: {e}")
            time.sleep(30)
    raise letzter


def story(account_id, token, bild_url):
    return _poste(account_id, token, bild_url, media_type="STORIES")


def feed(account_id, token, bild_url, caption):
    return _poste(account_id, token, bild_url, caption=caption)


def pruefe_token(account_id, token):
    """Kurzer Test ohne zu posten - sagt, ob Token und Account-ID stimmen."""
    r = requests.get(f"{API}/{account_id}",
                     params={"fields": "username,name", "access_token": token}, timeout=30)
    return _pruefe(r, "Token pruefen")
