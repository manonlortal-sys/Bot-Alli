"""Salle S7 : repère qui joue à quel jeu Seven7Games et le met à disposition
de l'Activité Discord « S7 » (route /api/salle servie par Flask dans main.py).

Rien ici ne touche aux autres cogs : en cas d'erreur, le message est ignoré.
"""
from __future__ import annotations

import re
import threading
import time

import discord
from discord.ext import commands

# Combien de temps un joueur reste devant son jeu après sa dernière partie.
PRESENCE_SECONDES = 120

# Mots du pied d'embed « Seven7 · <Jeu> » → place dans la salle.
JEUX = [
    ("roulette", "roulette"),
    ("blackjack", "blackjack"),
    ("hold", "holdem"),
    ("poker", "holdem"),
    ("multipl", "multi"),
    ("ultimate", "holdem"),
    ("ticket", "tickets"),
    ("gratter", "tickets"),
    ("machine", "slots"),
    ("classic", "slots"),
    ("gold", "slots"),
    ("slot", "slots"),
]

MENTION = re.compile(r"<@!?(\d+)>")

# État partagé avec le thread Flask : {user_id: {...}}
_lock = threading.Lock()
_joueurs: dict[int, dict] = {}


def etat_salle() -> dict:
    """Appelé par Flask : liste des joueurs encore présents (sans mises ni gains)."""
    maintenant = time.time()
    with _lock:
        for uid in [u for u, j in _joueurs.items() if maintenant - j["vu"] > PRESENCE_SECONDES]:
            del _joueurs[uid]
        joueurs = [
            {"id": str(uid), "name": j["name"], "game": j["game"], "avatar": j["avatar"]}
            for uid, j in _joueurs.items()
        ]
    return {"joueurs": joueurs, "maj": int(maintenant)}


def _jeu_depuis(texte: str) -> str | None:
    t = texte.lower()
    for mot, jeu in JEUX:
        if mot in t:
            return jeu
    return None


def _avatar(membre: discord.abc.User) -> str:
    # Passe par le mappage d'URL « /cdn » de l'Activité (cdn.discordapp.com).
    url = membre.display_avatar.replace(size=64, format="png").url
    return url.replace("https://cdn.discordapp.com", "/cdn")


class SalleS7(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _est_seven7(self, message: discord.Message) -> bool:
        return message.author.bot and "seven7games" in message.author.name.lower().replace(" ", "")

    def _analyser(self, message: discord.Message) -> None:
        if not message.guild or not self._est_seven7(message):
            return

        jeu = None
        ids: set[int] = set()
        for e in message.embeds:
            pied = (e.footer.text or "") if e.footer else ""
            if pied.lower().startswith("seven7"):
                jeu = jeu or _jeu_depuis(pied.split("·", 1)[-1])
            if not jeu and e.author and e.author.name:
                jeu = _jeu_depuis(e.author.name)
            textes = [e.title or "", e.description or ""]
            textes += [f.name + " " + f.value for f in e.fields]
            for t in textes:
                ids.update(int(x) for x in MENTION.findall(t))
        if not jeu:
            # Sinon, le nom du salon (#machine-à-sous-1, #roulette-jeton, #ultimate-poker…)
            jeu = _jeu_depuis(getattr(message.channel, "name", "") or "")
        if not jeu:
            return

        ids.update(int(x) for x in MENTION.findall(message.content or ""))
        meta = getattr(message, "interaction_metadata", None)
        if meta and getattr(meta, "user", None):
            ids.add(meta.user.id)

        maintenant = time.time()
        for uid in ids:
            membre = message.guild.get_member(uid)
            if not membre or membre.bot:
                continue
            with _lock:
                _joueurs[uid] = {
                    "name": membre.display_name[:32],
                    "game": jeu,
                    "avatar": _avatar(membre),
                    "vu": maintenant,
                }

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        try:
            self._analyser(message)
        except Exception as e:  # ne jamais gêner le reste du bot
            print(f"[salle_s7] message ignoré : {e}")

    @commands.Cog.listener()
    async def on_message_edit(self, avant: discord.Message, apres: discord.Message):
        try:
            self._analyser(apres)
        except Exception as e:
            print(f"[salle_s7] modification ignorée : {e}")


async def setup(bot: commands.Bot):
    await bot.add_cog(SalleS7(bot))
