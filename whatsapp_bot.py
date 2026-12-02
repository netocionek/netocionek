"""Grok Bot no WhatsApp (API oficial da Meta / WhatsApp Cloud API).

Funciona com:
  - o número de teste gratuito da Meta;
  - um número próprio;
  - um número em coexistência com o app WhatsApp Business.

Fluxo: cliente manda mensagem -> Meta chama este servidor (webhook) ->
Grok gera a resposta (modo "atendimento") -> o bot responde pelo WhatsApp.

Proteções:
  - ignora números da lista NUMEROS_IGNORADOS (família, amigos, parceiros);
  - quando você responde pelo app (coexistência), o bot fica em silêncio
    naquela conversa por PAUSA_HUMANO_HORAS;
  - só responde a quem escreveu (nunca inicia conversa);
  - avisa na primeira mensagem que é um atendimento automático;
  - opcionalmente, só responde fora do expediente.

Variáveis de ambiente (configuradas no servidor, nunca no código):
  WHATSAPP_TOKEN            token de acesso da Meta (ou do parceiro)
  WHATSAPP_PHONE_NUMBER_ID  ID do número na Meta
  WHATSAPP_VERIFY_TOKEN     senha que você inventa para validar o webhook
  WHATSAPP_APP_SECRET       (opcional) segredo do app, para validar assinatura
  XAI_API_KEY               chave do Grok
  NUMEROS_IGNORADOS         ex.: "5541999990000,5541988880000"
  PAUSA_HUMANO_HORAS        padrão 4
  SO_FORA_DO_EXPEDIENTE     "1" para responder só fora do horário comercial
  EXPEDIENTE                padrão "9-18" (seg a sex, horário de Brasília)
  GRAPH_API_BASE            padrão https://graph.facebook.com/v23.0
  BANCO                     caminho do SQLite, padrão bot.db
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import sqlite3
import threading
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Flask, abort, request

from grok_bot import perguntar

log = logging.getLogger("whatsapp_bot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

FUSO = ZoneInfo("America/Sao_Paulo")
AVISO_INICIAL = (
    "Olá! Aqui é o atendimento automático do escritório Apoloni Cionek "
    "Advogados. Vou anotar algumas informações e um advogado retorna em breve."
)
SO_TEXTO = (
    "No momento consigo ler apenas mensagens de texto. Pode me escrever "
    "resumidamente o que precisa?"
)
MAX_HISTORICO = 12


def cfg(nome: str, padrao: str = "") -> str:
    return os.environ.get(nome, padrao).strip()


def so_digitos(numero: str) -> str:
    return "".join(c for c in numero if c.isdigit())


# ---------------------------------------------------------------- banco ---

_lock = threading.Lock()


def db() -> sqlite3.Connection:
    con = sqlite3.connect(cfg("BANCO", "bot.db"), check_same_thread=False)
    con.execute(
        "CREATE TABLE IF NOT EXISTS mensagens ("
        " numero TEXT, papel TEXT, texto TEXT, quando REAL)"
    )
    con.execute("CREATE TABLE IF NOT EXISTS pausas (numero TEXT PRIMARY KEY, ate REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS vistos (id TEXT PRIMARY KEY)")
    return con


def ja_visto(msg_id: str) -> bool:
    with _lock, db() as con:
        try:
            con.execute("INSERT INTO vistos (id) VALUES (?)", (msg_id,))
            return False
        except sqlite3.IntegrityError:
            return True


def salvar(numero: str, papel: str, texto: str) -> None:
    with _lock, db() as con:
        con.execute(
            "INSERT INTO mensagens VALUES (?, ?, ?, ?)", (numero, papel, texto, time.time())
        )


def historico(numero: str) -> list[dict]:
    with _lock, db() as con:
        linhas = con.execute(
            "SELECT papel, texto FROM mensagens WHERE numero = ? "
            "ORDER BY quando DESC LIMIT ?",
            (numero, MAX_HISTORICO),
        ).fetchall()
    return [{"role": p, "content": t} for p, t in reversed(linhas)]


def pausar(numero: str) -> None:
    horas = float(cfg("PAUSA_HUMANO_HORAS", "4"))
    with _lock, db() as con:
        con.execute(
            "INSERT OR REPLACE INTO pausas VALUES (?, ?)", (numero, time.time() + horas * 3600)
        )


def em_pausa(numero: str) -> bool:
    with _lock, db() as con:
        linha = con.execute("SELECT ate FROM pausas WHERE numero = ?", (numero,)).fetchone()
    return bool(linha and linha[0] > time.time())


# --------------------------------------------------------------- regras ---


def ignorado(numero: str) -> bool:
    lista = {so_digitos(n) for n in cfg("NUMEROS_IGNORADOS").split(",") if n.strip()}
    return so_digitos(numero) in lista


def dentro_do_expediente(agora: datetime | None = None) -> bool:
    agora = agora or datetime.now(FUSO)
    inicio, fim = (int(x) for x in cfg("EXPEDIENTE", "9-18").split("-"))
    return agora.weekday() < 5 and inicio <= agora.hour < fim


def deve_responder(numero: str) -> bool:
    if ignorado(numero) or em_pausa(numero):
        return False
    if cfg("SO_FORA_DO_EXPEDIENTE") == "1" and dentro_do_expediente():
        return False
    return True


# ------------------------------------------------------------- whatsapp ---


def chamar_api(corpo: dict) -> None:
    url = f"{cfg('GRAPH_API_BASE', 'https://graph.facebook.com/v23.0')}/{cfg('WHATSAPP_PHONE_NUMBER_ID')}/messages"
    req = urllib.request.Request(
        url,
        data=json.dumps(corpo).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg('WHATSAPP_TOKEN')}",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def enviar_texto(numero: str, texto: str) -> None:
    chamar_api(
        {
            "messaging_product": "whatsapp",
            "to": numero,
            "type": "text",
            "text": {"body": texto[:4000]},
        }
    )


def marcar_lida_digitando(msg_id: str) -> None:
    try:
        chamar_api(
            {
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": msg_id,
                "typing_indicator": {"type": "text"},
            }
        )
    except Exception as e:  # noqa: BLE001 - indicador é opcional
        log.warning("não consegui marcar como lida: %s", e)


# ---------------------------------------------------------- atendimento ---


def atender(numero: str, msg_id: str, tipo: str, texto: str) -> None:
    try:
        if not deve_responder(numero):
            log.info("ignorando %s (lista, pausa ou expediente)", numero[-4:])
            return
        marcar_lida_digitando(msg_id)

        if tipo != "text":
            enviar_texto(numero, SO_TEXTO)
            return

        primeira_vez = not historico(numero)
        salvar(numero, "user", texto)
        resposta = perguntar(texto, modo="atendimento", historico=historico(numero)[:-1])
        if primeira_vez:
            resposta = f"{AVISO_INICIAL}\n\n{resposta}"
        time.sleep(2)  # ritmo humano
        enviar_texto(numero, resposta)
        salvar(numero, "assistant", resposta)
    except Exception:  # noqa: BLE001
        log.exception("falha ao atender %s", numero[-4:])


def processar(payload: dict) -> list[threading.Thread]:
    threads = []
    for entrada in payload.get("entry", []):
        for mudanca in entrada.get("changes", []):
            campo = mudanca.get("field")
            valor = mudanca.get("value", {})

            # Coexistência: você respondeu pelo app -> bot fica quieto.
            if campo == "smb_message_echoes":
                for eco in valor.get("message_echoes", []):
                    cliente = eco.get("to", "")
                    if cliente:
                        pausar(cliente)
                        texto = eco.get("text", {}).get("body")
                        if texto:
                            salvar(cliente, "assistant", texto)
                        log.info("você entrou na conversa com %s; pausando", cliente[-4:])
                continue

            if campo != "messages":
                continue
            for msg in valor.get("messages", []):
                msg_id = msg.get("id", "")
                if not msg_id or ja_visto(msg_id):
                    continue
                numero = msg.get("from", "")
                tipo = msg.get("type", "")
                texto = msg.get("text", {}).get("body", "")
                t = threading.Thread(target=atender, args=(numero, msg_id, tipo, texto), daemon=True)
                t.start()
                threads.append(t)
    return threads


# --------------------------------------------------------------- flask ----

app = Flask(__name__)


@app.get("/")
def saude():
    return "Grok Bot no ar"


@app.get("/webhook")
def verificar():
    if (
        request.args.get("hub.mode") == "subscribe"
        and request.args.get("hub.verify_token") == cfg("WHATSAPP_VERIFY_TOKEN")
        and cfg("WHATSAPP_VERIFY_TOKEN")
    ):
        return request.args.get("hub.challenge", "")
    abort(403)


@app.post("/webhook")
def receber():
    segredo = cfg("WHATSAPP_APP_SECRET")
    if segredo:
        esperado = "sha256=" + hmac.new(segredo.encode(), request.get_data(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(esperado, request.headers.get("X-Hub-Signature-256", "")):
            abort(403)
    processar(request.get_json(silent=True) or {})
    return "ok"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(cfg("PORT", "8000")))
