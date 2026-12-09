"""Les questions de `media-add` sans option : réponses simulées, jamais de vrai terminal ni de dépôt."""
import argparse
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("media_add", ROOT / "media/bin/media_add.py")
ma = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ma)
w = ma.wizard


def args(*argv):
    return ma.parser().parse_args(list(argv))


def scripted(*answers):
    it = iter(answers)

    def read(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None  # fin de saisie : le terminal est fermé
    return read


class Guessing(unittest.TestCase):
    def test_a_title_is_read_from_a_file_name(self):
        self.assertEqual(w.guess_title("Le.Voyage.de.Chihiro.2001.1080p.BluRay.x264"), "Le Voyage de Chihiro")
        self.assertEqual(w.guess_year("Le.Voyage.de.Chihiro.2001.1080p"), 2001)
        self.assertEqual(w.guess_title("Ma_Serie_S01E03_720p"), "Ma Serie")
        self.assertEqual(w.guess_title("essai"), "essai")

    def test_season_and_episode_are_read_in_both_notations(self):
        self.assertEqual(w.guess_episode("Ma.Serie.S02E10"), (2, 10))
        self.assertEqual(w.guess_episode("Ma Serie 1x03"), (1, 3))
        self.assertEqual(w.guess_episode("un film"), (None, None))

    def test_a_tmdb_address_or_identifier_gives_its_number(self):
        for text in ("https://www.themoviedb.org/movie/301528-toy-story-4", "301528-toy-story-4", "301528", "https://www.themoviedb.org/tv/1399"):
            self.assertIn(w.tmdb_id_of(text), (301528, 1399), text)
        self.assertIsNone(w.tmdb_id_of("toy story"))

    def test_a_path_pasted_in_the_terminal_is_cleaned(self):
        self.assertEqual(w.clean_path("'/tmp/mon film.mkv'"), "/tmp/mon film.mkv")
        self.assertEqual(w.clean_path("file:///tmp/a.mkv"), "/tmp/a.mkv")
        self.assertEqual(w.clean_path("/tmp/mon\\ film.mkv"), "/tmp/mon film.mkv")


class TmdbKey(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for patch in (mock.patch.object(ma, "CONFIG", Path(d.name) / "plugins" / "config.json"),
                      mock.patch.dict(ma.os.environ, {}, clear=False)):
            patch.start()
            self.addCleanup(patch.stop)
        ma.os.environ.pop("TMDB_API_KEY", None)

    def test_a_valid_key_is_saved_and_found_again(self):
        with mock.patch.object(ma, "tmdb_get", return_value={}):
            self.assertTrue(ma.tmdb_setup(out=lambda *_: None, getkey=lambda _: " abc "))
        self.assertEqual(ma.json.loads(ma.CONFIG.read_text())["tmdb_api_key"], "abc")
        ma.os.environ.pop("TMDB_API_KEY")
        self.assertEqual(ma.tmdb_key_from_config(), "abc")
        self.assertEqual(ma.CONFIG.stat().st_mode & 0o777, 0o600)

    def test_a_refusal_is_remembered_and_never_asked_again(self):
        self.assertFalse(ma.tmdb_setup(out=lambda *_: None, getkey=lambda _: "n"))
        def boom(_):
            raise AssertionError("redemandé")
        self.assertFalse(ma.tmdb_setup(out=lambda *_: None, getkey=boom))

    def test_a_rejected_key_is_asked_again(self):
        err = ma.urllib.error.HTTPError("u", 401, "no", {}, None)
        keys = iter(["mauvaise", "bonne"])
        def get(key, *_):
            if key == "mauvaise":
                raise err
            return {}
        with mock.patch.object(ma, "tmdb_get", side_effect=get):
            self.assertTrue(ma.tmdb_setup(out=lambda *_: None, getkey=lambda _: next(keys)))
        self.assertEqual(ma.tmdb_key_from_config(), "bonne")


class Questions(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.film = Path(self.dir.name) / "Le.Voyage.de.Chihiro.2001.mkv"
        self.film.write_bytes(b"x")

    def run_wizard(self, a, *answers, **kw):
        kw.setdefault("out", lambda *_: None)
        with mock.patch.object(w, "audio_tracks", return_value=kw.pop("tracks", [])):
            return w.run(a, read=scripted(*answers), **kw)

    def test_a_film_is_asked_for_its_file_title_year_and_who_sees_it(self):
        a = args()
        # nature (1 = film), fichier, « c'est bien ça ? » (Entrée), qui (2 = amis), lancer (Entrée)
        self.run_wizard(a, "1", str(self.film), "", "2", "")
        self.assertEqual((a.type, a.title, a.year, a.level, a.source), ("film", "Le Voyage de Chihiro", 2001, "circle", str(self.film)))

    def test_the_default_answers_keep_the_deposit_private(self):
        a = args(str(self.film))
        self.run_wizard(a, "", "", "", "")
        self.assertEqual((a.type, a.level), ("film", "private"))

    def test_a_series_episode_reads_the_numbers_from_the_name_and_asks_the_rest(self):
        f = Path(self.dir.name) / "Ma.Serie.S02E10.mkv"
        f.write_bytes(b"x")
        a = args(str(f))
        # nature (2), « c'est bien ça ? » (Entrée), qui, lancer
        self.run_wizard(a, "2", "", "", "")
        self.assertEqual((a.type, a.series, a.season, a.episode), ("episode", "Ma Serie", 2, 10))

    def test_a_web_address_defaults_to_a_video_and_music_asks_for_the_artist(self):
        a = args("https://www.youtube.com/watch?v=abc")
        self.run_wizard(a, "", "", "", "", "")
        self.assertEqual(a.type, "video")
        a = args("https://www.youtube.com/watch?v=abc")
        # nature (4 = musique), artiste, titre, album, piste, qui, lancer
        self.run_wizard(a, "4", "Artiste", "", "Album", "3", "", "")
        self.assertEqual((a.type, a.artist, a.album, a.track), ("music", "Artiste", "Album", 3))

    def test_tmdb_is_asked_only_when_a_key_exists_and_takes_an_address(self):
        a = args()
        self.run_wizard(a, "1", str(self.film), "", "https://www.themoviedb.org/movie/129-chihiro", "", "", tmdb_available=True)
        self.assertEqual(a.tmdb_id, 129)
        a = args()
        self.run_wizard(a, "1", str(self.film), "", "n", "", "", tmdb_available=True)
        self.assertTrue(a.no_catalog)

    def test_several_audio_tracks_offer_a_choice_with_french_by_default(self):
        tracks = [(1, "eng", "ac3", 6, ""), (2, "fra", "ac3", 2, "VF")]
        a = args(str(self.film))
        self.run_wizard(a, "", "", "", "", "", tracks=tracks)  # nature, confirmation, piste (Entrée = française), qui, lancer
        self.assertIsNone(a.audio, "la française, déjà celle par défaut, ne change rien")
        a = args(str(self.film))
        self.run_wizard(a, "", "", "1", "", "", tracks=tracks)
        self.assertEqual(a.audio, 1)

    def test_a_wrong_guess_asks_title_and_year(self):
        a = args(str(self.film))
        self.run_wizard(a, "", "n", "Chihiro", "2002", "", "")  # nature, « c'est bien ça ? » non, titre, année, qui, lancer
        self.assertEqual((a.title, a.year), ("Chihiro", 2002))

    def test_the_private_copy_attestation_must_be_accepted(self):
        a = args(str(self.film))
        with self.assertRaises(w.Abort):
            self.run_wizard(a, "n", consent_needed=lambda: "J'atteste…")
        a = args(str(self.film))
        self.run_wizard(a, "o", "", "", "", "", consent_needed=lambda: "J'atteste…")
        self.assertEqual(a.type, "film")

    def test_several_accounts_ask_which_one(self):
        a = args(str(self.film))
        self.run_wizard(a, "2", "", "", "", "", accounts=["a@x.org", "b@x.org"])
        self.assertEqual(a.account, "b@x.org")

    def test_q_and_the_end_of_input_cancel(self):
        for answers in (("q",), ()):
            with self.assertRaises(w.Abort):
                self.run_wizard(args(), *answers)
        with self.assertRaises(w.Abort):  # confirmation refusée
            self.run_wizard(args(str(self.film)), "", "", "", "n")

    def test_a_missing_file_stops_before_anything_is_asked_about_it(self):
        with self.assertRaises(w.Abort):
            self.run_wizard(args(), "1", "/tmp/n-existe-pas-media.mkv")

    def test_the_equivalent_command_is_shown_to_be_replayed(self):
        a = args("--level", "circle")
        a.type, a.title, a.year = "film", "Le Voyage", 2001
        line = w.command_line(a, "film.mkv")
        self.assertEqual(line, "media-add film.mkv --type film --title 'Le Voyage' --year 2001 --level circle")


class WhenToAsk(unittest.TestCase):
    def test_questions_only_without_options_and_in_a_terminal(self):
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("sys.stdout.isatty", return_value=True):
            self.assertTrue(ma.ask_questions(args()))
            self.assertTrue(ma.ask_questions(args("film.mkv")))
            self.assertFalse(ma.ask_questions(args("film.mkv", "--type", "film")), "une nature donnée : rien à demander")
            self.assertFalse(ma.ask_questions(args("film.mkv", "--title", "X")))
            self.assertFalse(ma.ask_questions(args("--yes")))
            self.assertFalse(ma.ask_questions(args("--attest")))
        with mock.patch("sys.stdin.isatty", return_value=False):
            self.assertFalse(ma.ask_questions(args()), "Open With, cron, scripts : jamais de question")


if __name__ == "__main__":
    unittest.main()
