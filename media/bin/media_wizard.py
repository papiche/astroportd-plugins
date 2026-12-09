"""Les questions de `media-add` quand on le lance sans option, comme le faisait `ajouter_media.sh` (qui les posait avec zenity) :
ici dans le terminal, sans dépendance. Chaque question propose une réponse par défaut (entre crochets) : Entrée l'accepte.

L'assistant ne dépose rien. Il remplit les options que `media-add` aurait reçues, montre la commande équivalente (pour la
rejouer ou l'automatiser plus tard), demande confirmation, puis rend la main.
"""
import json
import re
import shlex
import subprocess
from pathlib import Path


class Abort(Exception):
    """Réponse « annuler » (q), fin de saisie ou Ctrl-C : rien n'est déposé."""


def ask(prompt, default="", *, read=input):
    """Une question ; Entrée garde `default`. `q` seul annule."""
    suffix = f" [{default}]" if default not in ("", None) else ""
    try:
        raw = read(f"{prompt}{suffix} : ").strip()
    except (EOFError, KeyboardInterrupt):
        raise Abort() from None
    if raw.lower() == "q":
        raise Abort()
    return raw or (str(default) if default not in (None,) else "")


def yes(prompt, default=True, *, read=input):
    """Oui/non : Entrée prend la valeur par défaut."""
    hint = "O/n" if default else "o/N"
    while True:
        a = ask(f"{prompt} ({hint})", "", read=read).lower()
        if not a:
            return default
        if a in ("o", "oui", "y", "yes"):
            return True
        if a in ("n", "non", "no"):
            return False


def choose(title, options, default=1, *, read=input, out=print):
    """Menu numéroté : rend l'indice (0, 1…) du choix. `options` : liste de libellés."""
    out(title)
    for i, label in enumerate(options, 1):
        out(f"  {i}) {label}")
    while True:
        a = ask("Votre choix", str(default), read=read)
        if a.isdigit() and 1 <= int(a) <= len(options):
            return int(a) - 1
        out(f"  Tapez un numéro de 1 à {len(options)} (ou q pour annuler).")


# ───────────────────────────── Ce qu'on devine du nom du fichier ─────────────────────────────

_NOISE = re.compile(r"\b(\d{3,4}p|x26[45]|h26[45]|hevc|bluray|brrip|bdrip|web-?dl|webrip|dvdrip|hdtv|multi|vostfr|vff|truefrench|french|aac|ac3|dts)\b.*", re.I)
_EPISODE = re.compile(r"s(\d{1,2})[ ._-]?e(\d{1,3})|\b(\d{1,2})x(\d{2,3})\b", re.I)
_YEAR = re.compile(r"(?<![0-9])((?:19|20)\d{2})(?![0-9])")


def guess_episode(stem):
    """(saison, épisode) d'un nom comme `Ma.Serie.S01E03` ou `1x03` ; (None, None) sinon."""
    m = _EPISODE.search(stem)
    if not m:
        return None, None
    return (int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4)))


def guess_year(stem):
    m = _YEAR.search(stem)
    return int(m.group(1)) if m else None


def guess_title(stem):
    """Un titre lisible tiré d'un nom de fichier : avant l'année, le S01E03 ou les mentions de qualité."""
    s = re.sub(r"[\[(][^\])]*[\])]", " ", stem)
    cut = len(s)
    for rx in (_EPISODE, _YEAR):
        m = rx.search(s)
        if m and m.start() > 0:
            cut = min(cut, m.start())
    s = s[:cut]
    s = _NOISE.sub("", s)
    s = re.sub(r"[._]+", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -")


def tmdb_id_of(text):
    """Identifiant TMDB d'une adresse (`…/movie/301528-toy-story-4`), d'un `301528-toy-story-4` ou d'un `301528` ; None sinon."""
    m = re.search(r"(?:themoviedb\.org/(?:movie|tv)/|^)(\d+)(?:-|/|$)", text.strip())
    return int(m.group(1)) if m else None


def clean_path(text):
    """Un chemin collé dans le terminal : guillemets, `file://`, `~`, espaces protégés."""
    t = text.strip()
    if len(t) > 1 and t[0] == t[-1] and t[0] in "'\"":
        t = t[1:-1]
    if t.startswith("file://"):
        t = t[7:]
    t = t.replace("\\ ", " ")
    return str(Path(t).expanduser())


def audio_tracks(path):
    """Pistes audio d'un fichier : [(numéro à partir de 1, langue, codec, canaux, titre)]. Vide si ffprobe est absent ou échoue."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name,channels:stream_tags=language,title",
                            "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
        streams = json.loads(r.stdout or "{}").get("streams", [])
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return [(i, (s.get("tags") or {}).get("language", "und"), s.get("codec_name", "?"), s.get("channels", "?"), (s.get("tags") or {}).get("title", ""))
            for i, s in enumerate(streams, 1)]


# ───────────────────────────── Le parcours ─────────────────────────────

KINDS = [("film", "Un film"), ("episode", "Un épisode de série"), ("video", "Une vidéo (fichier ou adresse web)"),
         ("music", "Un morceau de musique"), ("mix", "Un mix de DJ (adresse web : un morceau par entrée de la tracklist)")]


def command_line(args, source):
    """La commande `media-add` équivalente aux réponses données."""
    parts = ["media-add", source]
    for flag, value in (("--type", args.type), ("--title", args.title), ("--year", args.year), ("--series", args.series), ("--season", args.season),
                        ("--episode", args.episode), ("--artist", args.artist), ("--album", args.album), ("--track", args.track),
                        ("--tmdb-id", args.tmdb_id), ("--audio", getattr(args, "audio", None)), ("--account", args.account)):
        if value not in (None, ""):
            parts += [flag, str(value)]
    if args.no_catalog:
        parts.append("--no-catalog")
    parts += ["--level", args.level]
    return shlex.join(parts)


def run(args, *, accounts=(), consent_needed=None, tmdb_available=False, tmdb_setup=None, read=input, out=print):
    """Pose les questions et remplit `args` (même objet que celui d'argparse). Lève `Abort` si on renonce.

    `accounts` : e-mails de la configuration (une question seulement s'il y en a plusieurs) ; `consent_needed()` rend le texte
    de l'attestation de copie privée tant que le compte ne l'a pas donnée ; `tmdb_available` : une clé TMDB est définie ;
    `tmdb_setup(read, out)` réclame la clé à l'utilisateur, l'enregistre et rend True si elle est désormais disponible (None : pas de demande)."""
    out("media-add : on dépose un média dans votre espace. Entrée garde la réponse proposée ; q annule.\n")

    if len(accounts) > 1 and not args.account:
        args.account = accounts[choose("Pour quel compte ?", list(accounts), read=read, out=out)]
        out("")
    text = consent_needed() if consent_needed else None
    if text:
        out("Copie privée : " + text)
        if not yes("Acceptez-vous ?", False, read=read):
            raise Abort()
        out("")

    is_url = bool(args.source and re.match(r"https?://", args.source))
    if args.type is None:
        default = 3 if is_url else 1
        args.type = KINDS[choose("Que déposez-vous ?", [label for _, label in KINDS], default, read=read, out=out)][0]
        out("")
    kind = args.type

    if not args.source:
        if kind == "mix":
            args.source = ask("Adresse du mix (YouTube…)", read=read)
        elif kind in ("film", "episode"):
            args.source = clean_path(ask("Fichier à déposer (glissez-le dans le terminal)", read=read))
        else:
            args.source = ask("Fichier ou adresse web", read=read)
        if not args.source:
            raise Abort()
        is_url = bool(re.match(r"https?://", args.source))
        if not is_url:
            args.source = clean_path(args.source)
            if not Path(args.source).is_file():
                out(f"  Introuvable : {args.source}")
                raise Abort()
    stem = Path(args.source).stem if not is_url else ""

    if kind == "film":
        gt, gy = (guess_title(stem), guess_year(stem)) if stem else ("", None)
        if not args.title and gt and args.year is None:
            shown = f"{gt} ({gy})" if gy else gt
            if yes(f"Je reconnais « {shown} ». C'est bien ça ?", True, read=read):
                args.title, args.year = gt, gy
        if not args.title:
            args.title = ask("Titre", gt, read=read)
        if args.year is None:
            year = ask("Année de sortie", gy or "", read=read)
            args.year = int(year) if str(year).isdigit() else None
        tmdb_available = _tmdb(args, tmdb_available, "film", read, out, tmdb_setup)
    elif kind == "episode":
        season, episode = guess_episode(stem) if stem else (None, None)
        gt = guess_title(stem) if stem else ""
        if not args.series and gt and season is not None and episode is not None and args.season is None and args.episode is None:
            if yes(f"Je reconnais « {gt} », saison {season}, épisode {episode}. C'est bien ça ?", True, read=read):
                args.series, args.season, args.episode = gt, season, episode
        args.series = args.series or ask("Nom de la série", gt, read=read)
        s = ask("Numéro de saison", args.season or season or 1, read=read) if args.season is None else args.season
        e = ask("Numéro d'épisode", args.episode or episode or "", read=read) if args.episode is None else args.episode
        args.season = int(s) if str(s).isdigit() else 1
        args.episode = int(e) if str(e).isdigit() else None
        if args.episode is None:
            out("  Il faut un numéro d'épisode.")
            raise Abort()
        tmdb_available = _tmdb(args, tmdb_available, "série", read, out, tmdb_setup)
    elif kind == "video":
        args.title = args.title or ask("Titre (facultatif : sinon celui de la vidéo)", guess_title(stem) if stem else "", read=read) or None
        year = ask("Année (facultatif)", guess_year(stem) or "", read=read) if args.year is None else args.year
        args.year = int(year) if str(year).isdigit() else None
    elif kind == "music":
        args.artist = args.artist or ask("Artiste", read=read) or None
        args.title = args.title or ask("Titre du morceau (facultatif : sinon celui de la source)", guess_title(stem) if stem else "", read=read) or None
        args.album = args.album or ask("Album (facultatif)", read=read) or None
        t = ask("Numéro de piste (facultatif)", read=read) if args.track is None else args.track
        args.track = int(t) if str(t).isdigit() else None

    # Plusieurs pistes audio : la française passe en premier par défaut ; on propose de changer (comme « Bande sonore »).
    if kind in ("film", "episode", "video") and not is_url and not args.no_transcode and getattr(args, "audio", None) is None:
        tracks = audio_tracks(args.source)
        if len(tracks) > 1:
            labels = [f"{lang} · {codec} · {ch} canaux" + (f" · {title}" if title else "") for _, lang, codec, ch, title in tracks]
            french = next((i for i, t in enumerate(tracks) if t[1] in ("fra", "fre", "fr")), 0)
            out("\nPlusieurs pistes audio ont été trouvées (la française est proposée). Une seule est gardée dans le MP4 (lisible partout) et sa langue est notée dans la fiche.")
            pick = choose("Quelle bande sonore garder ?", labels, french + 1, read=read, out=out)
            args.audio = pick + 1 if pick != french else None

    out("")
    who = choose("Qui pourra le voir ?", ["Vous seul (vous pourrez le partager plus tard : media-share)", "Vos amis proches (votre cercle N¹ : ils sont prévenus et peuvent le lire)"],
                 2 if args.level == "circle" else 1, read=read, out=out)
    args.level = "circle" if who == 1 else "private"

    out("\nRécapitulatif : " + command_line(args, shlex.quote(args.source)))
    if not yes("Lancer le dépôt ?", True, read=read):
        raise Abort()
    return args


def _tmdb(args, available, what, read, out, setup=None):
    """Le catalogue TMDB : adresse ou identifiant d'un coup, ou recherche d'après le titre, ou rien. Rend si la clé est disponible."""
    if args.tmdb_id is not None or args.no_catalog:
        return available
    if not available and setup:
        available = bool(setup(read, out))
    if not available:
        out(f"  (Pas de catalogue : sans clé TMDB, ni affiche ni résumé pour ce {what}.)")
        return available
    a = ask(f"Adresse ou identifiant TMDB du {what} (Entrée : chercher d'après le titre, n : sans catalogue)", read=read)
    if a.lower() in ("n", "non"):
        args.no_catalog = True
    elif a:
        n = tmdb_id_of(a)
        if n is None:
            out("  Identifiant non reconnu : recherche d'après le titre.")
        else:
            args.tmdb_id = n
    return available
