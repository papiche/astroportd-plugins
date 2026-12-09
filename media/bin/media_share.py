#!/usr/bin/env python3
"""media-share : partage avec le cercle N¹ (ou retire du partage) des médias déjà déposés dans l'espace du membre.

La station signe l'événement vidéo (NIP-71, kind 21/22) avec la clé du membre ; les amis N¹ sont prévenus. Rien n'est
redéposé : seul l'événement est publié (ou supprimé, avec --stop) et le niveau de la fiche passe à « circle » (ou « private »).

media-share                       # liste les médias et demande lesquels partager
media-share "good luck"           # partage ceux dont le titre contient ce texte
media-share --stop "good luck"    # retire du partage
media-share --list                # montre l'état (privé / partagé) sans rien changer
"""
import argparse
import json
import sys
import unicodedata

import media_add as ma


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFD", str(text).lower()) if not unicodedata.combining(c))


def label(item):
    year = f" ({item['year']})" if item.get("year") else ""
    return f"{item.get('title', '?')}{year}"


def fetch(dav):
    status, res = dav.api("GET", "/api/v1/ucloud/media")
    if status != 200 or not isinstance(res, dict):
        raise ma.Refused(f"la station n'a pas rendu la médiathèque (HTTP {status})")
    return [i for i in res.get("items", []) if i.get("fiche") or i.get("bare")]  # « bare » : vidéo sans fiche (WebDAV, téléphone)


def choose(items, read=input):
    for n, i in enumerate(items, 1):
        print(f"  {n:>3}) [{'partagé' if i.get('level') == 'circle' else 'privé  '}] {label(i)}", file=sys.stderr)
    raw = read("Lesquels ? (numéros séparés par des espaces, « tout », Entrée : annuler) : ").strip()
    if not raw:
        return []
    if fold(raw) in ("tout", "tous", "all"):
        return items
    picked = []
    for tok in raw.replace(",", " ").split():
        if not tok.isdigit() or not 1 <= int(tok) <= len(items):
            raise ma.Refused(f"« {tok} » : pas dans la liste")
        picked.append(items[int(tok) - 1])
    return picked


def main(argv=None):
    p = argparse.ArgumentParser(prog="media-share", description=__doc__.split("\n\n")[0])
    p.add_argument("title", nargs="?", help="partie du titre (sans accents ni majuscules)")
    p.add_argument("--stop", action="store_true", help="retirer du partage au lieu de partager")
    p.add_argument("--list", action="store_true", help="afficher l'état sans rien changer")
    p.add_argument("-y", "--yes", action="store_true", help="ne pas demander confirmation")
    p.add_argument("--account", help="compte (e-mail) du membre ; défaut : le seul configuré")
    args = p.parse_args(argv)
    try:
        cfg = ma.load_config()
        email, token = ma.pick_account(cfg, args.account)
        dav = ma.Dav(cfg.get("station_url", ""), email, token, cfg.get("mount", "/dav"))
        items = fetch(dav)
        on = not args.stop
        if args.list:
            for i in items:
                print(f"{'partagé' if i.get('level') == 'circle' else 'privé  '}  {label(i)}")
            return 0
        todo = [i for i in items if (i.get("level") == "circle") != on]
        if args.title:
            needle = fold(args.title)
            todo = [i for i in todo if needle in fold(label(i)) or needle in fold(i.get("original_title") or "")]
        elif sys.stdin.isatty():
            if not todo:
                ma.say("Rien à " + ("partager." if on else "retirer."))
                return 0
            todo = choose(todo)
        if not todo:
            ma.say("Aucun média ne correspond" + (" (ou il est déjà dans cet état)." if args.title else "."))
            return 1
        if not args.yes and sys.stdin.isatty() and on:
            names = ", ".join(label(i) for i in todo[:5]) + (" …" if len(todo) > 5 else "")
            if input(f"Partager avec votre cercle N¹ (ils sont prévenus) : {names} ? (O/n) : ").strip().lower() in ("n", "non"):
                ma.say("Annulé.")
                return 1
        for i in todo:
            if i.get("bare"):  # vidéo déposée sans fiche : la station en fait une (titre tiré du nom du fichier), puis on la partage
                st, made = dav.api("POST", "/api/v1/ucloud/media/make", body={"path": i["path"]})
                fiche = ((made or {}).get("item") or {}).get("fiche") if st == 200 else None
                if not fiche:
                    raise ma.Refused(f"fiche impossible pour {label(i)} (HTTP {st}) : {made}")
                i["fiche"] = fiche
        status, res = dav.api("POST", "/api/v1/ucloud/media/share", body={"paths": [i["fiche"] for i in todo], "on": on})
        if status != 200:
            raise ma.Refused(f"la station a refusé ({'HTTP %s' % status}) : {res}")
        ma.journal({"account": email, "share": on, "titles": [label(i) for i in todo]})
        print(json.dumps({"shared": on, "count": len(todo), "titles": [label(i) for i in todo], **(res or {})}, ensure_ascii=False))
        return 0
    except ma.Refused as e:
        ma.say(f"media-share : {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
