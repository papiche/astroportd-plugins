#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path

VENV_DIR = Path.home() / ".astro"
VENV_PYTHON = VENV_DIR / "bin" / "python"
REQUIRED_PACKAGES = ["requests"]


def ensure_venv() -> None:
    if Path(sys.executable).resolve() == VENV_PYTHON.resolve():
        return

    if not VENV_PYTHON.exists():
        print(f"Création de l'environnement virtuel dans {VENV_DIR}...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
        subprocess.run([str(VENV_PYTHON), "-m", "pip", "install", "--upgrade", "pip"], check=True)

    if REQUIRED_PACKAGES:
        check_cmd = [
            str(VENV_PYTHON),
            "-c",
            "; ".join(f"import {pkg}" for pkg in REQUIRED_PACKAGES),
        ]
        if subprocess.run(check_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            print(f"Installation des paquets dans {VENV_DIR} : {', '.join(REQUIRED_PACKAGES)}...")
            subprocess.run(
                [str(VENV_PYTHON), "-m", "pip", "install", *REQUIRED_PACKAGES],
                check=True,
            )

    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), *sys.argv])


ensure_venv()

import getpass
import stat
import requests

API_BASE = "https://api.mixroute.ai"
INVITE_URL = "https://console.mixroute.ai/invite/eiba0H7k"
KEY_PATH = Path.home() / ".zen" / "mixroute_key"

# Tarifs officiels exacts relevés sur mixroute.ai/models ($ / 1M tokens : Input, Output)
REF_PRICES: dict[str, tuple[float, float]] = {
    "glm-4-flash": (0.00, 0.00),
    "glm-4.7-flashx": (0.07, 0.40),
    "gpt-5-nano": (0.05, 0.40),
    "gpt-6-luna": (0.10, 0.50),
    "claude-haiku-5-5": (0.10, 0.50),
    "qwen3.5-flash": (0.10, 0.40),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "deepseek-v4-flash": (0.14, 0.28),
    "glm-5.3-flash": (0.15, 0.50),
    "grok-4.1-fast": (0.20, 0.50),
    "qwen3.6-35b-a3b": (0.25, 1.49),
    "qwen3.5-35b-a3b": (0.25, 2.00),
    "deepseek-v3.2": (0.28, 0.42),
    "deepseek-v4.1-flash": (0.30, 1.20),
    "deepseek-v4.1-flash-1017": (0.30, 1.20),
    "gemini-3.5-flash-lite": (0.30, 1.20),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "gemini-4-neon": (3.00, 15.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-4-5": (5.00, 25.00),
}


def get_api_key() -> str:
    if KEY_PATH.exists():
        key = "".join(KEY_PATH.read_text(encoding="utf-8").split())
        if key:
            os.chmod(KEY_PATH, stat.S_IRUSR | stat.S_IWUSR)
            return key

    print("\n=== Configuration de votre clé API MixRoute ===")
    print("Vous n'avez pas encore de clé MixRoute ?")
    print(f"Créez un compte gratuitement (5 $ de crédit offerts) via : \033[1;36m{INVITE_URL}\033[0m\n")

    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    raw = getpass.getpass("Collez votre clé API MixRoute (sk-...) : ")
    key = "".join(raw.split())
    if not key:
        sys.exit(f"Erreur : clé vide. Obtenez votre clé sur {INVITE_URL}")
    KEY_PATH.write_text(key + "\n", encoding="utf-8")
    os.chmod(KEY_PATH, stat.S_IRUSR | stat.S_IWUSR)
    return key


def fetch_models(api_key: str) -> list[dict]:
    url = f"{API_BASE}/v1/models"
    try:
        resp = requests.get(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
                "User-Agent": "claude-mixroute-launcher/1.4",
            },
            timeout=15,
        )
    except requests.RequestException as e:
        sys.exit(f"Impossible de joindre {url} : {e}")

    if resp.status_code == 401:
        print(f"\nClé refusée (HTTP 401). Suppression de {KEY_PATH}.")
        print(f"Générez une clé valide sur : {INVITE_URL}")
        KEY_PATH.unlink(missing_ok=True)
        sys.exit(1)
    if not resp.ok:
        sys.exit(f"Erreur API MixRoute ({url}) -> HTTP {resp.status_code} :\n{resp.text[:400]}")

    payload = resp.json()
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    if isinstance(payload, list):
        return payload
    sys.exit(f"Réponse inattendue de {url} : {str(payload)[:300]}")


def get_price_tuple(model_obj: dict) -> tuple[float, float] | None:
    p = model_obj.get("pricing") or {}
    try:
        inp = float(p.get("prompt") or p.get("input") or 0) * 1_000_000
        out = float(p.get("completion") or p.get("output") or 0) * 1_000_000
        if inp > 0 or out > 0:
            return (inp, out)
    except (ValueError, TypeError):
        pass

    mid = model_obj.get("id", "").lower()
    bare = mid.split("/")[-1]
    if bare in REF_PRICES:
        return REF_PRICES[bare]
    for k, vals in REF_PRICES.items():
        if k in bare:
            return vals
    return None


def fmt_price(prices: tuple[float, float] | None) -> str:
    if prices is not None:
        if prices == (0.0, 0.0):
            return "GRATUIT ($0.00 /1M)"
        return f"${prices[0]:.2f} in / ${prices[1]:.2f} out /1M"
    return "voir mixroute.ai/models"


def main() -> None:
    api_key = get_api_key()
    models = fetch_models(api_key)
    ids_map = {m.get("id", ""): m for m in models if m.get("id")}

    candidates = [
        (["deepseek-v4-flash"], "Champion Q/P ($0.14/$0.28) — Ultra économique pour Bash & logs"),
        (["glm-5.3-flash"], "Grand contexte & rapide ($0.15/$0.50) — Gros scripts & configs"),
        (["claude-haiku-5-5", "gpt-6-luna"], "Natif & ultra-léger ($0.10/$0.50) — Tâches rapides"),
        (["deepseek-v4.1-flash", "deepseek-v4.1-flash-1017"], "Top code & outils ($0.30/$1.20) — Éditions complexes"),
        (["qwen3.6-35b-a3b", "qwen3.5-35b-a3b"], "MoE ($0.25/$1.49) — Diagnostic CUDA & Python"),
        (["claude-sonnet-5-5", "claude-sonnet-5"], "Natif Claude Code ($2.00/$10.00) — Fiabilité maximale"),
        (["claude-opus-5-5"], "Puissance max ($4.00/$20.00) — Dépannage lourd"),
    ]

    curated: list[tuple[str, str]] = []
    seen: set[str] = set()

    for preferred_ids, desc in candidates:
        chosen_id = None
        for pid in preferred_ids:
            if pid in ids_map and pid not in seen:
                chosen_id = pid
                break
        if not chosen_id:
            for pid in preferred_ids:
                for mid in sorted(ids_map):
                    if mid.endswith("/" + pid) and mid not in seen:
                        chosen_id = mid
                        break
                if chosen_id:
                    break
        if chosen_id:
            seen.add(chosen_id)
            p_str = fmt_price(get_price_tuple(ids_map[chosen_id]))
            curated.append((chosen_id, f"{chosen_id:24s} [{p_str:24s}] — {desc}"))

    print(f"\n=== Claude Code via MixRoute ({len(models)} modèles actifs · Zero Markup) ===")
    for idx, (_, label) in enumerate(curated, start=1):
        print(f"  {idx}) {label}")
    list_idx = len(curated) + 1
    print(f"  {list_idx}) Lister les {len(models)} modèles disponibles")

    choice = input(f"\nChoisissez un numéro (1-{list_idx}) [défaut: 1] : ").strip()

    if choice == "":
        selected_model = curated[0][0] if curated else "deepseek-v4-flash"
    elif choice.isdigit() and 1 <= int(choice) <= len(curated):
        selected_model = curated[int(choice) - 1][0]
    elif choice == str(list_idx):
        print("")
        for mid in sorted(ids_map):
            p_str = fmt_price(get_price_tuple(ids_map[mid]))
            print(f"- {mid:42s} | {p_str}")
        selected_model = input("\nCollez l'ID exact du modèle souhaité : ").strip()
    else:
        selected_model = choice

    if not selected_model:
        sys.exit("Aucun modèle sélectionné.")

    fast_model = next(
        (m for m in ("claude-haiku-5-5", "deepseek-v4-flash", "glm-5.3-flash") if m in ids_map),
        selected_model,
    )

    print(f"\nLancement de Claude Code avec : \033[1;32m{selected_model}\033[0m (sous-tâches: {fast_model})\n")

    env = os.environ.copy()
    env["ANTHROPIC_BASE_URL"] = API_BASE
    env["ANTHROPIC_AUTH_TOKEN"] = api_key
    env["ANTHROPIC_API_KEY"] = api_key
    env["ANTHROPIC_MODEL"] = selected_model
    env["ANTHROPIC_SMALL_FAST_MODEL"] = fast_model
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"

    cmd = ["npx", "--yes", "@anthropic-ai/claude-code", "--model", selected_model, *sys.argv[1:]]
    os.execvpe(cmd[0], cmd, env)


if __name__ == "__main__":
    main()