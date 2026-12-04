import argparse
import json
import os
import sys

import requests
from dotenv import load_dotenv


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Dispara o Agenda no Zap")
    parser.add_argument("--resumo", action="store_true", help="pede só o resumo do dia")
    parser.add_argument("--forcar", action="store_true", help="manda o resumo mesmo fora do horário")
    parser.add_argument("--historico", action="store_true", help="mostra os últimos envios e erros")
    args = parser.parse_args()

    try:
        # historico consulta o motor direto e o resto dispara o webhook do n8n
        if args.historico:
            url = os.getenv("MOTOR_URL_LOCAL", "http://localhost:8000") + "/historico?limite=5"
            resposta = requests.get(url, headers={"X-API-Key": os.environ["MOTOR_API_KEY"]}, timeout=10)
        else:
            url = os.getenv("N8N_WEBHOOK_URL", "http://localhost:5678/webhook/agenda-no-zap")
            corpo = {"tipo": "resumo" if args.resumo else "automatico", "forcar": args.forcar}
            resposta = requests.post(
                url, json=corpo, headers={"X-Webhook-Token": os.environ["WEBHOOK_TOKEN"]}, timeout=10
            )
    except KeyError as erro:
        print(f"Falta a variável {erro} no .env", file=sys.stderr)
        return 2
    except requests.RequestException as erro:
        print(f"Não consegui conectar ({type(erro).__name__}). O Docker está rodando?", file=sys.stderr)
        return 1

    if not resposta.ok:
        print(f"O servidor respondeu {resposta.status_code}: {resposta.text[:500]}", file=sys.stderr)
        return 1

    print(json.dumps(resposta.json(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
