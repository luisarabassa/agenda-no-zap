import hmac
import logging
from datetime import datetime, timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from waitress import serve
from werkzeug.exceptions import HTTPException

from motor.banco import Banco
from motor.config import ConfigInvalida, ler_ambiente, ler_regras
from motor.icloud import FalhaICloud, buscar_eventos_icloud
from motor.regras import calcular_lembretes, calcular_resumos, ler_evento

TIPOS = ["automatico", "lembrete", "resumo"]
TIPOS_ENVIO = ["lembrete", "resumo", "alerta"]
DIAS_HISTORICO = 30

log = logging.getLogger("motor")


def agora(fuso):
    return datetime.now(fuso)


def resposta_erro(status, codigo, mensagem):
    return jsonify(erro=codigo, mensagem=mensagem), status


def ler_json():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        raise ValueError("o corpo deve ser um objeto JSON")
    return dados


def ler_texto(dados, campo, obrigatorio=True, limite=2000):
    valor = dados.get(campo)
    if valor is None and not obrigatorio:
        return None
    if not isinstance(valor, str) or not valor.strip() or len(valor) > limite:
        raise ValueError(f"campo '{campo}' ausente ou inválido")
    return valor


def criar_app(ambiente):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    app.json.ensure_ascii = False
    banco = Banco(ambiente["banco"])
    ler_regras(ambiente["regras"])

    # roda antes de todas as rotas e barra quem n mandar a X-API-Key certa
    # so a /saude fica aberta pro healthcheck do docker
    @app.before_request
    def verificar_chave():
        if request.path == "/saude":
            return None
        chave = request.headers.get("X-API-Key", "")
        # compare_digest compara sempre no mesmo tempo pra n dar pista de quantos caracteres acertou
        if not hmac.compare_digest(chave.encode(), ambiente["api_key"].encode()):
            return resposta_erro(401, "nao_autorizado", "X-API-Key ausente ou inválida")
        return None

    @app.after_request
    def cabecalhos_seguranca(resposta):
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        resposta.headers["Cache-Control"] = "no-store"
        return resposta

    @app.get("/saude")
    def saude():
        return jsonify(status="ok")

    @app.post("/processar")
    def processar():
        try:
            dados = ler_json()
        except ValueError as falha:
            return resposta_erro(400, "entrada_invalida", str(falha))
        tipo = dados.get("tipo", "automatico")
        forcar = tipo == "resumo" and dados.get("forcar") is True
        eventos_brutos = dados.get("eventos", [])
        if tipo not in TIPOS or not isinstance(eventos_brutos, list) or len(eventos_brutos) > 500:
            return resposta_erro(400, "entrada_invalida", "envie tipo válido e uma lista 'eventos' (máx. 500)")

        # le o yaml de novo a cada chamada entao mudar uma regra vale no proximo ciclo sem reiniciar
        regras = ler_regras(ambiente["regras"])
        momento = agora(regras["fuso"])
        banco.apagar_antigos(DIAS_HISTORICO)

        # os eventos do google chegam do n8n e os do icloud o motor busca sozinho
        # se o icloud cair os lembretes do google continuam e vai um alerta no lugar
        agendas = ["google"]
        avisos = []
        if ambiente["icloud_usuario"]:
            inicio_do_dia = momento.replace(hour=0, minute=0, second=0, microsecond=0)
            try:
                eventos_brutos = eventos_brutos + buscar_eventos_icloud(
                    ambiente["icloud_url"],
                    ambiente["icloud_usuario"],
                    ambiente["icloud_senha"],
                    inicio_do_dia,
                    momento + timedelta(hours=24),
                    regras["fuso"],
                )
                agendas.append("icloud")
            except FalhaICloud as falha:
                log.error("iCloud indisponível: %s", falha)
                banco.registrar_erro("motor: iCloud", "buscar_eventos_icloud", str(falha))
                avisos.append(
                    {
                        "chave": f"alerta|icloud|{momento:%Y-%m-%dT%H}",
                        "tipo": "alerta",
                        "evento_id": None,
                        "mensagem": f"⚠️ *Problema no iCloud:* {falha}.\nOs lembretes do Google continuam normais.",
                    }
                )

        eventos = []
        for bruto in eventos_brutos:
            evento = ler_evento(bruto, regras)
            if evento:
                eventos.append(evento)

        if tipo in ["automatico", "resumo"]:
            avisos += calcular_resumos(eventos, momento, regras, agendas, forcar)
        if tipo in ["automatico", "lembrete"]:
            avisos += calcular_lembretes(eventos, momento, regras)

        # so devolve o q ainda n foi enviado
        # o aviso so entra no banco depois q o n8n confirma pelo /confirmar
        novos = [aviso for aviso in avisos if not banco.ja_enviada(aviso["chave"])]
        log.info("processar tipo=%s eventos=%d avisos=%d", tipo, len(eventos), len(novos))
        return jsonify(notificacoes=novos, total_eventos=len(eventos))

    @app.post("/confirmar")
    def confirmar():
        try:
            dados = ler_json()
            chave = ler_texto(dados, "chave")
            tipo = ler_texto(dados, "tipo")
            mensagem = ler_texto(dados, "mensagem", limite=10000)
            evento_id = ler_texto(dados, "evento_id", obrigatorio=False)
        except ValueError as falha:
            return resposta_erro(400, "entrada_invalida", str(falha))
        if tipo not in TIPOS_ENVIO:
            return resposta_erro(400, "entrada_invalida", f"tipo deve ser um de {TIPOS_ENVIO}")
        registrado = banco.marcar_enviada(chave, tipo, evento_id, mensagem)
        return jsonify(registrado=registrado, chave=chave)

    @app.post("/erros")
    def registrar_erro():
        try:
            dados = ler_json()
            origem = ler_texto(dados, "origem")
            mensagem = ler_texto(dados, "mensagem")
            no = ler_texto(dados, "no", obrigatorio=False)
        except ValueError as falha:
            return resposta_erro(400, "entrada_invalida", str(falha))
        log.error("erro registrado origem=%s no=%s", origem, no)
        return jsonify(id=banco.registrar_erro(origem, no, mensagem)), 201

    @app.get("/historico")
    def historico():
        limite = request.args.get("limite", default=20, type=int)
        return jsonify(banco.historico(max(1, min(limite, 100))))

    @app.errorhandler(ConfigInvalida)
    def config_invalida(falha):
        log.error("configuração inválida: %s", falha)
        return resposta_erro(500, "config_invalida", str(falha))

    @app.errorhandler(HTTPException)
    def erro_http(falha):
        return resposta_erro(falha.code, "erro_http", falha.description)

    # erro inesperado vai pro log e quem chamou recebe so uma mensagem generica sem detalhes internos
    @app.errorhandler(Exception)
    def erro_inesperado(falha):
        log.exception("erro inesperado")
        return resposta_erro(500, "erro_interno", "erro inesperado no motor; veja o log")

    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    try:
        ambiente = ler_ambiente()
        app = criar_app(ambiente)
    except ConfigInvalida as falha:
        raise SystemExit(f"motor não iniciou: {falha}") from falha
    log.info("motor ouvindo em http://%s:%d", ambiente["host"], ambiente["porta"])
    serve(app, host=ambiente["host"], port=ambiente["porta"])


if __name__ == "__main__":
    main()
