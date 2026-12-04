import os
from datetime import time
from zoneinfo import ZoneInfo

import yaml


class ConfigInvalida(Exception):
    pass


def ler_ambiente():
    api_key = os.getenv("MOTOR_API_KEY", "")
    if len(api_key) < 32:
        raise ConfigInvalida("MOTOR_API_KEY ausente ou com menos de 32 caracteres")

    icloud_usuario = os.getenv("ICLOUD_USUARIO", "").strip()
    icloud_senha = os.getenv("ICLOUD_SENHA_APP", "").strip()
    # o icloud eh opcional mas se preencher um campo tem q preencher o outro
    if bool(icloud_usuario) != bool(icloud_senha):
        raise ConfigInvalida("preencha ICLOUD_USUARIO e ICLOUD_SENHA_APP juntos")

    icloud_url = os.getenv("ICLOUD_URL", "https://caldav.icloud.com")
    if not icloud_url.startswith(("https://", "http://127.0.0.1")):
        raise ConfigInvalida("ICLOUD_URL deve começar com https://")

    try:
        porta = int(os.getenv("MOTOR_PORTA", "8000"))
    except ValueError as erro:
        raise ConfigInvalida("MOTOR_PORTA deve ser um número") from erro

    return {
        "api_key": api_key,
        "regras": os.getenv("REGRAS_PATH", "config/regras.yaml"),
        "banco": os.getenv("BANCO_PATH", "dados/agenda.db"),
        "host": os.getenv("MOTOR_HOST", "127.0.0.1"),
        "porta": porta,
        "icloud_url": icloud_url,
        "icloud_usuario": icloud_usuario,
        "icloud_senha": icloud_senha,
    }


# qualquer erro no yaml vira ConfigInvalida com uma mensagem clara
def ler_regras(caminho):
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            dados = yaml.safe_load(arquivo)

        lembretes = dados["lembretes_minutos"]
        if not lembretes or not all(isinstance(minutos, int) and minutos > 0 for minutos in lembretes):
            raise ValueError("lembretes_minutos deve ser uma lista de números inteiros positivos")

        silencio = dados.get("silencio")
        return {
            "fuso": ZoneInfo(dados["fuso_horario"]),
            "lembretes": lembretes,
            "resumo_inicio": time.fromisoformat(dados["resumo"]["horario"]),
            "resumo_fim": time.fromisoformat(dados["resumo"]["limite"]),
            "ignorar": [palavra.lower() for palavra in dados.get("palavras_ignoradas", [])],
            "prioridade": [palavra.lower() for palavra in dados.get("palavras_prioritarias", [])],
            "silencio_inicio": time.fromisoformat(silencio["inicio"]) if silencio else None,
            "silencio_fim": time.fromisoformat(silencio["fim"]) if silencio else None,
        }
    except Exception as erro:
        raise ConfigInvalida(f"regras.yaml inválido: {erro}") from erro
