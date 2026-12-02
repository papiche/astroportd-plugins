# Plugin `dnslink`

Publie un nom DNSLink (`_dnslink.<nom>.<zone>`) chez OVH pour un site IPFS, une station ou un membre.
**Script de référence** : les autres projets (coracle, zelkova…) l'appellent, ils n'en gardent aucune copie.

## Où sont les paramètres

La configuration de chaque coopérative (kind 30800, `d=cooperative-config`) porte `OVH_APP_KEY`, `OVH_APP_SECRET`,
`OVH_CONSUMER_KEY` et `OVH_ZONE`. Ils se renseignent dans l'interface d'astroportd (Ma station › Économie › Régie,
*Configuration coopérative*, section *Domaine de la coopérative*). Le plugin, pour chaque plan de `planes.json` (une
coopérative = un plan) :

1. déduit le nom de l'UPlanet (64 zéros pour ORIGIN, dernière ligne de `swarm.key` sinon) ;
2. en dérive la clé publique coopérative (scrypt Duniter de `<UPLANETNAME>.G1` → sha256 → secp256k1) ;
3. lit, **dans la base du plan** (`<dossier du plan>/uplanet.db`, lecture seule), le dernier événement de cette clé
   (astroportd en a vérifié la signature à l'arrivée) ; une UPlanet Ẑen n'a plus de port HTTP et son relai est fermé
   à la lecture anonyme, la base est donc la seule voie ;
4. déchiffre les secrets en mémoire (AES-256-CBC, clé = sha256(UPLANETNAME)) — jamais passés en argument de commande.

**ORIGIN est l'exception.** Son nom (64 zéros) est public : n'importe qui peut déchiffrer ses « secrets » et signer sa
configuration. astroportd ne publie donc **jamais** un secret d'ORIGIN : saisis dans le même écran, les identifiants OVH
restent dans l'état local de la station (table `kv`, portée `coop_local`), où le plugin les lit ; ceux qu'une
configuration ORIGIN publiée contiendrait sont ignorés (astroportd les rapatrie au démarrage et les retire).

Aucun code d'Astroport.ONE, aucun `cooperative_config.sh`, aucune dépendance (Python 3 standard). Les variables
d'environnement `OVH_APP_KEY`… priment si elles sont posées.

## Utilisation

```bash
./install.sh                       # pose la commande `ovh-me`
ovh-me coops                       # coopératives de la station et état de leurs paramètres OVH
ovh-me --coop copylaradio upsert coracle <CID>      # crée ou met à jour _dnslink.coracle.<zone de la coopérative>
ovh-me list | get <nom> | create|update|upsert <nom> <cible> | delete <nom>
ovh-me env                         # export OVH_APP_KEY=… pour `eval` (acme.sh) : secrets par stdout, jamais en argument
ovh-me host <nom>                  # crée le CNAME <nom>.<zone> → <zone> s'il n'existe ni A, ni AAAA, ni CNAME
```

Choix de la coopérative : `--coop NOM`, sinon `OVH_COOP=NOM`, sinon l'unique plan, sinon un menu dans un terminal
(sans terminal : erreur qui liste les coopératives, jamais d'attente muette). Le démon n'a pas besoin de tourner : la
base suffit.

Cibles : `k51…` → `/ipns/`, `Qm…`/`bafy…` → `/ipfs/`, ou `/ipns/…`, `/ipfs/…`, `dnslink=…` tels quels. TTL 0, mêmes
enregistrements que la tâche `dnslink` d'astroportd. Journal (sans secret) : `<station>/plugins/dnslink/journal.jsonl`.

Tests : `python3 -m unittest tests.test_dnslink` (vecteurs de chiffrement d'astroportd, base et API OVH simulées).
