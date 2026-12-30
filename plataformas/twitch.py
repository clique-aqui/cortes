import os
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.twitch.tv/helix"

# Categorias que o sistema acompanha (nomes exatamente como aparecem na Twitch).
# Para mudar sem mexer no código: crie a variável CATEGORIAS no GitHub
# (Settings > Secrets and variables > Actions > Variables).
# Use "todas" para acompanhar qualquer categoria.
# "top" = os jogos mais assistidos na Twitch no momento (atualiza sozinho).
CATEGORIAS_PADRAO = "top"
TOTAL_JOGOS = 5
JOGOS_FIXOS = ["Grand Theft Auto VI"]  # sempre entram, mesmo fora do top
LIVES_POR_JOGO = 20
# Categorias que não são jogo de videogame ou que dão problema no YouTube.
IGNORAR = {"Just Chatting", "IRL", "Slots", "Virtual Casino", "Sports", "Music"}


def categorias_configuradas():
    texto = os.getenv("CATEGORIAS") or CATEGORIAS_PADRAO
    if texto.strip().lower() in ("todas", "todos", "*"):
        return []
    return [nome.strip() for nome in texto.split(",") if nome.strip()]


class Twitch:
    def __init__(self):
        self.client_id = os.getenv("TWITCH_CLIENT_ID")
        self.client_secret = os.getenv("TWITCH_CLIENT_SECRET")
        self.token = None

        if not self.client_id or not self.client_secret:
            raise RuntimeError("Credenciais da Twitch não configuradas.")

    def autenticar(self):
        resposta = requests.post(
            "https://id.twitch.tv/oauth2/token",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials"
            },
            timeout=30
        )
        resposta.raise_for_status()
        self.token = resposta.json()["access_token"]

    def requisicao(self, endpoint, params=None):
        for _ in range(2):
            if not self.token:
                self.autenticar()

            resposta = requests.get(
                f"{API}/{endpoint}",
                params=params or {},
                headers={
                    "Client-Id": self.client_id,
                    "Authorization": f"Bearer {self.token}"
                },
                timeout=30
            )

            if resposta.status_code == 401:  # token vencido: pega outro e tenta de novo
                self.token = None
                continue

            resposta.raise_for_status()
            return resposta.json()

        raise RuntimeError("A Twitch recusou o token de acesso.")

    def achar_categorias(self, nomes):
        """Devolve {game_id: nome} das categorias que existem na Twitch."""
        if not nomes:
            return {}
        dados = self.requisicao("games", {"name": nomes}).get("data", [])
        return {jogo["id"]: jogo["name"] for jogo in dados}

    def jogos_mais_vistos(self, total=TOTAL_JOGOS):
        """Devolve {game_id: nome}. Categorias que não são jogo vêm sem igdb_id."""
        dados = self.requisicao("games/top", {"first": 50}).get("data", [])
        jogos = [
            jogo for jogo in dados
            if jogo.get("igdb_id") and jogo["name"] not in IGNORAR
        ]
        return {jogo["id"]: jogo["name"] for jogo in jogos[:total]}

    def descobrir_transmissoes(self, limite=100):
        nomes = categorias_configuradas()

        if not nomes:
            return self.listar_lives({}, limite)

        if [nome.lower() for nome in nomes] == ["top"]:
            categorias = self.achar_categorias(JOGOS_FIXOS)
            for game_id, nome in self.jogos_mais_vistos().items():
                if len(categorias) >= TOTAL_JOGOS:
                    break
                categorias.setdefault(game_id, nome)
        else:
            categorias = self.achar_categorias(nomes)

        if not categorias:
            print("Nenhuma categoria encontrada na Twitch:", nomes, flush=True)
            return []

        print("Categorias monitoradas:", list(categorias.values()), flush=True)

        # Uma busca por jogo, para o maior não esconder os outros.
        encontrados = []
        for game_id in categorias:
            encontrados += self.listar_lives({"game_id": game_id}, LIVES_POR_JOGO)
        return encontrados

    def listar_lives(self, filtro, limite):
        resultado = self.requisicao("streams", {"first": min(limite, 100), **filtro})
        return resultado.get("data", [])

    def buscar_clipes(self, broadcaster_id, dias=1, limite=10):
        inicio = (
            datetime.now(timezone.utc) -
            timedelta(days=dias)
        ).isoformat(timespec="seconds").replace("+00:00", "Z")

        resultado = self.requisicao(
            "clips",
            {
                "broadcaster_id": broadcaster_id,
                "started_at": inicio,
                "first": min(limite, 100)
            }
        )

        return resultado.get("data", [])


def descobrir():
    twitch = Twitch()
    transmissoes = twitch.descobrir_transmissoes()

    resultado = []

    for live in transmissoes:
        resultado.append({
            "plataforma": "twitch",
            "canal": live.get("user_name"),
            "canal_id": live.get("user_id"),
            "titulo": live.get("title"),
            "categoria": live.get("game_name"),
            "game_id": live.get("game_id"),
            "idioma": live.get("language"),
            "espectadores": live.get("viewer_count", 0),
            "inicio": live.get("started_at"),
            "thumbnail": live.get("thumbnail_url")
        })

    return resultado


if __name__ == "__main__":
    for live in descobrir():
        print(
            live["canal"],
            "|",
            live["categoria"],
            "|",
            live["espectadores"],
            "espectadores"
        )
