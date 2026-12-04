import math
from datetime import date, datetime, time

DIAS_SEMANA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
NOMES_AGENDA = {"google": "Google", "icloud": "iCloud"}
MAX_LINHAS_RESUMO = 40


def ler_evento(bruto, regras):
    if not isinstance(bruto, dict) or not bruto.get("id"):
        return None
    if bruto.get("status") == "cancelled":
        return None

    for convidado in bruto.get("attendees", []):
        if convidado.get("self") and convidado.get("responseStatus") == "declined":
            return None

    titulo = str(bruto.get("summary") or "(sem título)")[:100]
    if any(palavra in titulo.lower() for palavra in regras["ignorar"]):
        return None

    inicio = bruto.get("start")
    if not isinstance(inicio, dict):
        return None

    try:
        if "dateTime" in inicio:
            data = datetime.fromisoformat(inicio["dateTime"].replace("Z", "+00:00")).astimezone(regras["fuso"])
            dia_inteiro = False
        elif "date" in inicio:
            data = datetime.combine(date.fromisoformat(inicio["date"]), time(0, 0), regras["fuso"])
            dia_inteiro = True
        else:
            return None
    except (ValueError, AttributeError):
        return None

    return {
        "id": bruto["id"],
        "titulo": titulo,
        "inicio": data,
        "dia_inteiro": dia_inteiro,
        "local": bruto.get("location"),
        "link": bruto.get("hangoutLink"),
        "origem": bruto.get("origem", "google"),
    }


def em_silencio(agora, regras):
    inicio = regras["silencio_inicio"]
    fim = regras["silencio_fim"]
    if inicio is None:
        return False
    hora = agora.time()
    if inicio < fim:
        return inicio <= hora < fim
    return hora >= inicio or hora < fim


def prioritario(evento, regras):
    return any(palavra in evento["titulo"].lower() for palavra in regras["prioridade"])


def tempo_restante(minutos):
    if minutos < 60:
        return f"{minutos} min"
    horas, resto = divmod(minutos, 60)
    if resto == 0:
        return f"{horas}h"
    return f"{horas}h{resto:02d}"


def data_curta(momento):
    return f"{DIAS_SEMANA[momento.weekday()]}, {momento:%d/%m}"


def mensagem_lembrete(evento, minutos, regras):
    linhas = []
    if prioritario(evento, regras):
        linhas.append("*IMPORTANTE*")
    linhas.append(f"*Em {tempo_restante(minutos)}:* {evento['titulo']}")
    linhas.append(f"Horário: {evento['inicio']:%H:%M} ({data_curta(evento['inicio'])})")
    if evento["local"]:
        linhas.append(f"Local: {evento['local']}")
    if evento["link"]:
        linhas.append(f"Link: {evento['link']}")
    return "\n".join(linhas)


def mensagem_resumo(eventos, hoje, titulo, regras):
    linhas = [f"*{titulo}* ({data_curta(hoje)})"]
    if not eventos:
        linhas.append("Nenhum compromisso.")
        return "\n".join(linhas)

    ordenados = sorted(eventos, key=lambda evento: (not evento["dia_inteiro"], evento["inicio"]))
    for evento in ordenados[:MAX_LINHAS_RESUMO]:
        horario = "Dia todo" if evento["dia_inteiro"] else f"{evento['inicio']:%H:%M}"
        destaque = " *(importante)*" if prioritario(evento, regras) else ""
        linhas.append(f"• {horario} {evento['titulo']}{destaque}")
    if len(ordenados) > MAX_LINHAS_RESUMO:
        linhas.append(f"… e mais {len(ordenados) - MAX_LINHAS_RESUMO} compromissos")
    return "\n".join(linhas)


def calcular_lembretes(eventos, agora, regras):
    avisos = []
    for evento in eventos:
        if evento["dia_inteiro"]:
            continue

        segundos = (evento["inicio"] - agora).total_seconds()
        if segundos < 0:
            continue

        minutos = math.ceil(segundos / 60)
        alcancados = [limite for limite in regras["lembretes"] if minutos <= limite]
        if not alcancados:
            continue

        if em_silencio(agora, regras) and not prioritario(evento, regras):
            continue

        avisos.append(
            {
                "chave": f"lembrete|{evento['id']}|{evento['inicio'].isoformat()}|{min(alcancados)}",
                "tipo": "lembrete",
                "evento_id": evento["id"],
                "mensagem": mensagem_lembrete(evento, minutos, regras),
            }
        )
    return avisos


def calcular_resumos(eventos, agora, regras, agendas, forcar=False):
    if not forcar and not regras["resumo_inicio"] <= agora.time() < regras["resumo_fim"]:
        return []

    resumos = []
    for agenda in agendas:
        do_dia = [e for e in eventos if e["origem"] == agenda and e["inicio"].date() == agora.date()]

        titulo = "Agenda de hoje"
        if len(agendas) > 1:
            titulo += f" · {NOMES_AGENDA[agenda]}"

        if forcar:
            chave = f"resumo-manual|{agora.isoformat(timespec='seconds')}|{agenda}"
        else:
            chave = f"resumo|{agora.date().isoformat()}|{agenda}"

        resumos.append(
            {
                "chave": chave,
                "tipo": "resumo",
                "evento_id": None,
                "mensagem": mensagem_resumo(do_dia, agora, titulo, regras),
            }
        )
    return resumos
