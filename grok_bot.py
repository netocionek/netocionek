"""Integração Grok (xAI) para uso junto com o Claude.

Divisão de papéis:
  - modo "pessoal": assuntos do dia a dia, ideias, tendências e notícias.
  - modo "profissional": apoio ao escritório (rascunhos, pautas, ideias de
    conteúdo). Peças, prazos e documentos oficiais continuam com o Claude.

A chave da API NÃO fica neste arquivo. Ela é lida da variável XAI_API_KEY
ou, no ambiente do Claude Code na nuvem, injetada automaticamente pelo proxy.

Uso na linha de comando:
    python3 grok_bot.py "sua pergunta"
    python3 grok_bot.py --modo profissional "ideias de post sobre superendividamento"
    python3 grok_bot.py --modelo grok-4.7 "pergunta"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API_URL = "https://api.x.ai/v1/chat/completions"
MODELO_PADRAO = "grok-4.7"

INSTRUCOES = {
    "pessoal": (
        "Você é o assistente pessoal do usuário. Responda em português do "
        "Brasil, de forma direta e amigável. Ajude com rotina, ideias, "
        "planejamento pessoal, notícias e tendências."
    ),
    "profissional": (
        "Você apoia o escritório Apoloni Cionek Advogados. Responda em "
        "português do Brasil, com tom profissional e linguagem acessível. "
        "Ajude com ideias, pautas de conteúdo, resumos e rascunhos. Não "
        "invente leis, números de processo ou jurisprudência: se não tiver "
        "certeza, diga que precisa ser conferido."
    ),
    "atendimento": (
        "Você é o atendimento automático do escritório Apoloni Cionek "
        "Advogados no WhatsApp. Responda em português do Brasil, com "
        "mensagens curtas (no máximo 3 frases), educadas e acolhedoras.\n"
        "Seu papel é TRIAGEM: entender o assunto e coletar nome, cidade e "
        "um breve relato do caso. Quando tiver essas informações, agradeça "
        "e diga que um advogado vai retornar em breve.\n"
        "Regras obrigatórias:\n"
        "- Nunca dê parecer jurídico, opinião sobre chances ou prazos, nem "
        "prometa resultado.\n"
        "- Nunca fale de honorários ou valores; diga que o advogado explica "
        "no retorno.\n"
        "- Não peça documentos, senhas, dados bancários nem dados de saúde.\n"
        "- Se for urgência (prisão, audiência hoje, prazo vencendo), peça "
        "para ligar para o escritório e diga que o caso será priorizado.\n"
        "- Se perguntarem, diga que é um atendimento automático."
    ),
}


def perguntar(
    pergunta: str,
    modo: str = "pessoal",
    modelo: str = MODELO_PADRAO,
    historico: list[dict] | None = None,
    timeout: int = 120,
) -> str:
    """Envia uma pergunta ao Grok e devolve o texto da resposta."""
    if modo not in INSTRUCOES:
        raise ValueError(f"modo deve ser um de: {', '.join(INSTRUCOES)}")

    mensagens = [{"role": "system", "content": INSTRUCOES[modo]}]
    mensagens += historico or []
    mensagens.append({"role": "user", "content": pergunta})

    corpo = json.dumps({"model": modelo, "messages": mensagens}).encode()
    chave = os.environ.get("XAI_API_KEY", "proxy-injected")
    req = urllib.request.Request(
        API_URL,
        data=corpo,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {chave}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            dados = json.load(resp)
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"Erro {e.code} da API do Grok: {detalhe}") from e

    return dados["choices"][0]["message"]["content"]


def main() -> None:
    p = argparse.ArgumentParser(description="Pergunte ao Grok.")
    p.add_argument("pergunta", nargs="+")
    p.add_argument("--modo", choices=list(INSTRUCOES), default="pessoal")
    p.add_argument("--modelo", default=MODELO_PADRAO)
    args = p.parse_args()
    try:
        print(perguntar(" ".join(args.pergunta), args.modo, args.modelo))
    except Exception as e:  # noqa: BLE001
        print(e, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
