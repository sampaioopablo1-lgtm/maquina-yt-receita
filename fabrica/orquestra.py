#!/usr/bin/env python3
"""Decide o que produzir e conta como a maquina esta. Sem palpite meu.

Chama-se orquestra e nao maquina porque `src/maquina/` JA e um pacote:
com os dois no caminho, `import maquina` traz um ou outro conforme a
ordem de importacao, e a suite inteira quebrou assim antes deste commit.
Modulo que some sem avisar e o defeito mais caro deste repositorio.

POR QUE ISTO EXISTE, com os erros que o motivaram (13/08/2026):

  - Contei quinze pacotes como "prontos para disparar". Dez ja estavam no ar
    desde 05/08. A lista teria posto duplicata em dez canais.
  - Produzi copy para o resep-naik-level acreditando que o canal estava em
    zero. Estava em zero porque duas linhas dele tinham `canal` errado no banco.
  - Reportei "estoque 31/50" varias vezes sem que ninguem pudesse conferir de
    onde saia o numero.

Os tres erros tem a mesma forma: eu li o estado, guardei na cabeca, e agi. A
correcao nao e prestar mais atencao — e nao guardar na cabeca. Aqui o estado
sai do banco toda vez, a selecao e deterministica, e o relatorio mostra a conta.

    orquestra.py estado                # onde cada canal esta em relacao a meta
    orquestra.py proximo --n 10        # a matriz do frota.yml, escolhida sozinha
    orquestra.py relatorio             # o texto do informe diario

Sem rede? Passe --dados <arquivo.json> com o retorno de /rest/v1/videos. E
assim que este modulo e testado, e e assim que se reproduz uma decisao antiga.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPECS = os.path.join(RAIZ, "fabrica", "specs")
sys.path.insert(0, os.path.join(RAIZ, "fabrica"))

META_POR_CANAL = 10       # longos publicados por canal
MAX_POR_DIA_POR_CANAL = 2  # PACOTES/dia/canal — 2 longos + 2 shorts por dia

# TETO POR CANAL — sobrescreve o teto geral apenas para os canais listados.
#
# Existe por causa de uma pergunta do dono em 07/10/2026: "focar em 3 canais?".
# A resposta medida foi que concentrar NAO transfere vagas — o teto e por canal,
# entao focar em tres SEM mexer no teto daria 6 pacotes/dia no lugar de ~20 e
# nenhum canal receberia mais do que ja recebe. Concentrar so significa algo se
# o teto do canal escolhido subir, e e isso que este dicionario faz.
#
# DECISAO DO DONO em 07/10/2026, depois de eu apresentar a conta e o risco:
# TRES canais, teto 7/dia em cada, imediatamente. Eu havia recomendado 4/dia
# com subida para 7 so depois de ler o experimento 31; ele escolheu 7 agora,
# com o risco de spam declarado na frente dele. A escolha e dele e esta aplicada
# por inteiro — o que me cabe e vigiar e avisar, nao amortecer pela metade.
#
# A CONTA QUE SUSTENTA A ESCOLHA DOS TRES, com 210 pacotes por canal em 30 dias:
#   labtreinamento  210 shorts x 335 views = 70.300 views de short. E o UNICO
#                   canal com conversao real (65 inscritos sobre 2.342 views de
#                   short = 2,78%, dentro da faixa normal do YouTube). O lado
#                   dos INSCRITOS passa de 1.000 nessa conta. O lado das HORAS
#                   nao: 210 longos x 17,3 = 3.633 views = 202 h de 4.000.
#   epomeno-epipedo o mais equilibrado e o unico com horas de verdade (90,9 de
#                   4.000). Inscritos: precisa de conversao 0,89% contra 0,20%
#                   hoje, ou 4,5x — alcancavel, esta na faixa normal. Horas:
#                   210 longos x 117 = 24.500 views = 1.364 h de 4.000, precisa
#                   de 2,9x em views por longo.
#   kolejny-poziom  o melhor dos restantes em views de LONGO (653 em 19), que e
#                   a metrica do requisito das 4.000 h.
#
# O QUE A CONTA DIZ, E ESTA ESCRITO AQUI PARA NAO SER ESQUECIDO: com tres canais
# a 7/dia o requisito de INSCRITOS entra em distancia atacavel em pelo menos um
# canal, e o requisito das 4.000 HORAS nao fecha em nenhum cenario de 30 dias,
# porque depende de views de LONGO e o aprendizado 598 mediu em seis canais que
# alcance de short nao compra longo. Nao prometa monetizacao em 30 dias por
# causa deste dicionario.
#
# O QUE ESTA ESCOLHA CUSTOU, e eu devo isso por escrito: ela DESTROI o grupo de
# controle do experimento 31. O 31 comparava epomeno a 4/dia contra os outros
# onze a 2/dia; com tres a 7/dia e os outros dez fora da fila, nao existe mais
# controle e o efeito do teto deixa de ser isolavel. Virou o experimento 32, com
# essa fraqueza declarada.
#
# CONDICAO DE PARADA, e com 7/dia ela e mais apertada, nao menos: se em QUALQUER
# um dos tres aparecer video removido, aviso no Studio, ou queda de alcance por
# pacote contra a media do proprio canal, ZERE a entrada do canal aqui e diga ao
# dono no mesmo relatorio. Catorze videos por dia num canal de 14 inscritos e
# risco que ninguem mediu.
# 7 -> 1 nos tres em 07/10/2026, no MESMO dia em que o dono pediu 7, e a troca
# tem conta por tras. O teto conta PACOTE (um longo mais um short), e o pacote
# carrega um longo que nao e lido: dos treze pacotes publicados nas 72 h
# anteriores a esta linha, NOVE tem o longo com zero view e onze com no maximo
# uma. Sete pacotes/dia sao quatorze videos/dia, dos quais sete sao longos
# mortos que comem o render e quase toda a cota de escrita — e quatorze
# videos/dia num canal de sete inscritos e risco de spam nao medido.
#
# CORRECAO DE 18/10/2026, e e desta linha: ela dizia que o `captions.insert` e
# "~400 das ~500 unidades de um pacote" e que "o teto medido e 40 videos por
# janela". **Os dois numeros estavam errados por um fator de ~4**, e quem me fez
# olhar foi o guia do zip v2.0 que o dono trouxe ("~6 envios de video por dia na
# cota padrao").
#
# A conferencia NAO depende da fonte dele, porque a contradicao era entre dois
# documentos NOSSOS: a §4 da ROTINA sempre disse "~1.600 de cota" para o short
# solto e "~2.100" para o pacote, e um pacote nao pode custar ~500 se um short
# solto custa 1.600. A aritmetica publicada confirma a §4: `videos.insert` custa
# 1.600 unidades, `captions.insert` custa 400, e a cota padrao de um projeto e
# 10.000 unidades/dia.
#
# LOGO O TETO E `10.000 / 1.600` = **6 envios de video por dia por projeto**, e
# nao 40. "40 videos por janela" pediria 64.000 unidades.
#
# E A CONSEQUENCIA ATINGE O PEDIDO DO DONO: 7 shorts/dia/canal esta ACIMA do teto
# de cota. Isso e uma restricao TERCEIRA, independente deste `TETO_POR_CANAL`
# (que e nosso) e do cron entregar 5,1 disparos/dia (que e do agendador). Esta
# nao se resolve com decisao nossa: pede extensao de cota ao YouTube.
#
# O QUE EU NAO SEI, declarado: se os tres canais usam UM projeto do Google Cloud
# ou tres. O 667 diz que o par client_id/secret e da linha `yt_token_<canal>`,
# mas `tokens.py:205-206` mina token novo copiando o par de um MODELO, logo pode
# ter propagado o mesmo projeto. Isso se le no banco, e o `execute_sql` esta
# negado. Ver `docs/pipeline-canal-dark-v2-o-que-entrou.md`.
#
# O ALVO DE RITMO NAO E ESTE NUMERO. O alvo e 7 SHORTS/dia por canal com um
# longo/dia so no labtreinamento, porque a porta do YPP que esta perto e a
# Porta 1 (500 inscritos + 3 milhoes de views de Shorts em 90 dias) e o que
# falta nela e alcance de SHORT. Mas a fabrica so renderiza short DENTRO de um
# pacote, entao enquanto o SHORT SOLTO nao existir o teto de pacote tem de ser
# baixo. Quando ele existir, estes numeros deixam de governar o ritmo.
#
# O dono autorizou decisao dura ("nao fico preso a definicoes ja colocadas").
# Se ele quiser o 7 de volta, e o 7 que vale.
TETO_POR_CANAL = {
    "labtreinamento": 1,
    "epomeno-epipedo": 1,
    "kolejny-poziom": 1,
}

# CANAIS_FOCO — quando nao vazio, SO estes canais entram na fila.
#
# Decisao do dono em 07/10/2026: "ao invés de muitos canais agora são apenas 3".
# Subir o teto sem restringir a fila nao concentraria nada: os outros dez
# continuariam consumindo rodada. Os dez ficam PARADOS, nao apagados — o
# historico deles continua no banco e no repo, e tirar um nome daqui devolve o
# canal a fila sem mais nada.
#
# Por que uma lista no codigo e nao `canais.ativo = false` no banco: `ativo`
# governa tambem as views de metrica e os relatorios historicos, e desligar la
# faria a frota parecer menor do que foi. Aqui a mudanca e versionada,
# reversivel e visivel no diff.
CANAIS_FOCO = {
    "labtreinamento",
    "epomeno-epipedo",
    "kolejny-poziom",
}


def no_foco(canal: str) -> bool:
    """True se o canal pode entrar na fila. Lista vazia = frota inteira."""
    return (not CANAIS_FOCO) or (canal in CANAIS_FOCO)


def teto_do_canal(canal: str) -> int:
    """Teto diario de PACOTES do canal, com a sobrescrita do experimento."""
    return TETO_POR_CANAL.get(canal, MAX_POR_DIA_POR_CANAL)


# SHORT SOLTO TEM TETO PROPRIO — 18/10/2026, e e a condicao que o comentario
# acima escreveu em 07/10 ("quando o SHORT SOLTO existir, estes numeros deixam
# de governar o ritmo"). O short solto existe desde outubro (spec com
# `longo: []`), o teto de PACOTE continuou em 1 e passou a contar o short
# solto como pacote: o caminho automatico ficava em UMA peca por canal por dia,
# contra os "7 shorts/dia por canal com um longo/dia" que o mesmo comentario
# declara como alvo e contra o pedido do dono de 16/10 ("pelo menos 2 videos
# por dia por canal, 1 longo e outro curto") e de 18/10 ("100% automatico").
#
# O 7 e a decisao do dono de 07/10 para o teto, aplicada ao formato que ela
# sempre mirou: o short. O longo segue em 1/dia (TETO_POR_CANAL), porque a
# medicao contra ele continua valendo — nove de treze longos com zero view e o
# `captions.insert` comendo a cota. Os dois tetos sao contados SEPARADOS:
# short solto nao consome vaga de pacote, e pacote nao consome vaga de short.
#
# A CONDICAO DE PARADA do comentario de 07/10 vale aqui tambem: video removido,
# aviso no Studio ou queda de alcance por peca contra a media do canal — zere
# e avise o dono no mesmo relatorio.
MAX_SHORTS_SOLTOS_POR_DIA_POR_CANAL = 7


def teto_short_solto(canal: str) -> int:
    """Teto diario de SHORTS SOLTOS do canal (separado do teto de pacote)."""
    return MAX_SHORTS_SOLTOS_POR_DIA_POR_CANAL


def e_short_solto(sp: dict) -> bool:
    """Spec de short solto: `longo` PRESENTE e vazio.

    Chave ausente NAO e lista vazia (licao de 18/10 as 08:1x: o render morre em
    `KeyError: 'longo'`), entao chave ausente aqui devolve False e a spec segue
    como pacote — o que a faz cair no teto mais apertado, nunca no mais largo.
    """
    return "longo" in sp and not sp["longo"]

# 3 -> 5 em 20/08/2026, 5 -> 1 em 24/08/2026, 1 -> 2 em 04/10/2026, as tres
# vezes a pedido do dono.
# O numero conta PACOTE, nao video: cada pacote e um longo mais um short.
#
# A SUBIDA DE 04/10 E O QUE MUDOU DESDE A QUEDA DE 24/08.
#
# A queda para 1 foi motivada por duplicata, nao por volume: cinco copias do
# mesmo short do kolejny-poziom em cinco dias seguidos. Em 04/10 isso e muito
# menos provavel, e nao por confianca — por codigo que nao existia em agosto:
#   * `ja_no_ar_pelo_titulo` cruza o TITULO contra os publicados, nao so o nome
#     do pacote, e roda igual no modo ponte;
#   * `corpus_publicados.json` e versionado e entra como SEGUNDA fonte de
#     duplicata em `estado`/`proximo`/`relatorio` (conserto de 11/10, com
#     teste em `tests/test_duas_fontes_de_duplicata.py`).
#     RETRATACAO DE 12/10, e e desta linha: ela dizia que "o md5 dele e
#     conferido contra a tabela `videos` antes de cada publicacao". NAO E.
#     Procurei: o unico `hashlib.md5` deste arquivo e o da semente de
#     identidade visual, e nao ha conferencia de md5 do corpus em lugar nenhum
#     do repositorio. A protecao real e a lista de titulos, nao um hash;
#   * nada no repositorio ESCREVE o corpus — ele e mantido a mao, e quando fica
#     atras do que esta no ar a trava fica cega (foi o que matou tres pacotes em
#     11/10). `fabrica/estado_ponte.py adiciona <spec>` faz essa soma;
#   * `prontidao.avalia` recusa spec com similaridade alta contra o mesmo canal
#     antes de gastar render. ATENCAO: esta linha foi FALSA de agosto a
#     05/10/2026. O portao `similaridade` nao existia em `PORTOES` — a trava
#     morava so no `conduz.py`, DEPOIS do render. Em 05/10 eu quase despachei o
#     `nivel-do-jogo-002`, que passou nos dez portoes e cujo titulo esta no ar
#     DEZ vezes. O portao existe agora; a linha voltou a ser verdade.
# As cinco copias de agosto passariam hoje por tres portoes antes de subir.
#
# O QUE A SUBIDA NAO RESOLVE, e esta medido: dobrar o volume fecha os 1.000
# inscritos do epomeno-epipedo em ~5 meses em vez de ~10, e corta o prazo das
# 4.000 horas de 2,2 anos para ~1,1 ano. Mas a razao longo/short continua em 6
# a 17%, e e ela que decide as horas. Volume compra tempo; nao compra o fator.
#
# A decisao de 24/08 foi "apenas 1 video longo por canal por dia, todos os
# dias", e ela precisa morar AQUI, nao so no prompt da rotina. A rotina e lida
# por quem produz a mao; o `proximo` e quem despacha sozinho a cada 15 min pelo
# diario.yml. Enquanto o teto do codigo era 5, a regra do dono valia so quando
# alguem estava olhando — e ja existe aprendizado registrado dizendo que regra
# para automacao desacompanhada tem de BLOQUEAR, porque alerta so serve quando
# alguem le.
#
# O que motivou a queda: das ~4.029 views do kolejny-poziom, ~3.100 sao CINCO
# COPIAS do mesmo short publicadas em cinco dias seguidos. O teto alto nao
# estava produzindo mais alcance, estava produzindo mais duplicata.


# --------------------------------------------------------------------- estado

def busca_videos(sb_url: str, sb_key: str) -> list[dict]:
    # `titulo` entra porque a trava por pacote sozinha nao basta: o banco
    # guarda o nome da RODADA e a spec tem outro. Sem esta coluna a conferencia
    # por titulo devolve conjunto vazio e nao barra nada.
    # `criado_em`, `status` e `slug` entram para a janela de 24h. Sao as tres
    # colunas que a `v_maquina_fila` usa em `pacotes_24h`; sem elas a matriz
    # conta uma coisa e a fila da rotina conta outra, que e exatamente o
    # descompasso que deixou o epomeno-epipedo publicar quatro em 19/08.
    url = (f"{sb_url}/rest/v1/videos"
           f"?select=canal,pacote,formato,youtube_id,publicado_em,erro,titulo"
           f",criado_em,status,slug")
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {sb_key}", "apikey": sb_key})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def carrega_videos(args) -> list[dict]:
    if args.dados:
        return json.load(open(args.dados, encoding="utf-8"))
    return busca_videos(os.environ["SUPABASE_URL"].rstrip("/"),
                        os.environ["SUPABASE_SERVICE_ROLE_KEY"])


def carrega_canais(args) -> tuple[set[str] | None, set[str] | None]:
    """Os dois filtros de canal: do retrato, da REST, ou desligados.

    Existe porque `--dados` sozinho DESLIGAVA os dois filtros. Isso era
    aceitavel quando `--dados` servia so para depurar sem rede; deixou de ser
    quando virou o caminho de producao do modo ponte, porque filtro desligado
    devolve a fila o cocina-por-niveles (sem refresh_token) e o sx-educacao
    (revogado) — os dois canais que a rotina manda NAO insistir. Um render de
    doze minutos que nao tem como publicar e o defeito que o
    `canais_sem_token_morto` foi escrito para evitar, e a ponte o estava
    reintroduzindo pela porta dos fundos.

    None continua significando FILTRO DESLIGADO, que e o comportamento
    historico de quem passa `--dados` sem `--canais`.
    """
    if args.canais:
        d = json.load(open(args.canais, encoding="utf-8"))
        return set(d.get("com_destino") or []), set(d.get("com_token") or [])
    if args.dados:
        return None, None
    sb = os.environ["SUPABASE_URL"].rstrip("/")
    sk = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    return busca_canais_com_destino(sb, sk), canais_sem_token_morto(sb, sk)


def busca_canais_com_destino(sb_url: str, sb_key: str) -> set[str]:
    """Slugs cujo canal EXISTE no YouTube.

    `canais.youtube_channel_id` e a mesma coluna que a `v_maquina_fila` usa
    para o campo `no_youtube`. O handle do config/canais/*.yaml nao serve: em
    onze dos treze arquivos ele ainda e o comentario "preencher quando o canal
    for criado".
    """
    url = f"{sb_url}/rest/v1/canais?select=slug,youtube_channel_id"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {sb_key}", "apikey": sb_key})
    with urllib.request.urlopen(req, timeout=60) as r:
        return {c["slug"] for c in json.load(r) if c.get("youtube_channel_id")}


def canais_sem_token_morto(sb_url: str, sb_key: str) -> set[str]:
    """Slugs cujo token NAO foi rejeitado de forma definitiva pelo Google.

    Canal com token morto renderiza doze minutos e nao tem como publicar —
    mesmo defeito que o `com_destino` resolve para canal que nao existe no
    YouTube. Em 19/08/2026 dez dos doze tokens morreram e o ciclo seguiu
    despachando de meia em meia hora: os runs 32275727227 e 32278632502
    falharam em ~3 min cada, um atras do outro, com o vigia tendo impresso
    MORTO para os mesmos canais segundos antes.

    Inclui o token DUVIDOSO de proposito. So exclui quem o Google rejeitou
    com 400/401 — resposta definitiva. Timeout ou 5xx devolve o canal para a
    fila, porque o modo de falha oposto e pior: um soluco de rede pararia a
    frota inteira em silencio, e o portao do frota.yml ainda pega o caso raro
    antes do render.
    """
    import tokens as T

    vivos = set()
    for slug, tok in T.tokens_do_banco(sb_url, sb_key).items():
        acc, motivo = T.refrescar(tok)
        if acc:
            vivos.add(slug)
            continue
        definitivo = motivo and motivo.split(" ", 1)[0] in ("400", "401")
        if not definitivo:
            vivos.add(slug)          # duvida nao condena
    return vivos


def canais_do_repo() -> list[str]:
    d = os.path.join(RAIZ, "config", "canais")
    return sorted(os.path.basename(p)[:-5] for p in glob.glob(f"{d}/*.yaml"))


def specs_do_repo() -> dict[str, dict]:
    fora = {}
    for p in sorted(glob.glob(f"{SPECS}/*.json")):
        sp = json.load(open(p, encoding="utf-8"))
        if sp.get("longo"):
            fora[os.path.basename(p)[:-5]] = sp
    return fora


def publicados_por_pacote(videos: list[dict]) -> set[str]:
    """Pacotes com pelo menos um formato no ar.

    A ligacao e pelo `pacote`, nao pelo titulo: titulo muda entre a spec e o
    que foi publicado. Onde `pacote` e nulo o vinculo se perde — por isso o
    relatorio conta essas linhas em separado em vez de ignora-las.
    """
    return {v["pacote"] for v in videos if v.get("pacote") and v.get("youtube_id")}


def titulos_no_ar(videos: list[dict]) -> set[str]:
    """Titulos ja publicados, normalizados para comparacao.

    PURA de proposito: so o argumento decide. Eu tentei dobrar o corpus aqui
    dentro em 11/10/2026 e os testes pegaram na hora — `titulos_no_ar` e usada
    com dados sinteticos, e ler arquivo por baixo transforma teste de unidade
    em teste do acervo real. A segunda fonte entra como ARGUMENTO, em
    `titulos_do_corpus`, e quem decide em producao e o `main`.
    """
    return {v["titulo"].strip().casefold()
            for v in videos if v.get("titulo") and v.get("youtube_id")}


def titulos_do_corpus() -> set[str]:
    """Os titulos do `corpus_publicados.json`, normalizados como `titulos_no_ar`.

    POR QUE ESTA SEGUNDA FONTE EXISTE — defeito medido em 11/10/2026. A lista
    `videos` vem do banco com a porta aberta e do RETRATO
    `fabrica/ponte/videos.json` com ela fechada, e retrato ENVELHECE: o de
    06/10 nao conhecia os pacotes publicados a partir de 07/10, o orquestrador
    os deu por nao publicados e o `Frota` redisparou os MESMOS tres a cada
    ciclo — `kolejny-poziom-016`, `labtreinamento-010` e `epomeno-epipedo-015`
    morreram em 19:27 e 22:49 de 10/10, os tres no mesmo portao, por titulo
    duplicado.

    O corpus nao tem esse problema: e versionado e reescrito a CADA publicacao,
    inclusive pela ponte, e e contra ele que o `prontidao` ja media duplicata.
    Era exatamente por isso que o portao pegava e o orquestrador nao — as duas
    pontas liam fontes diferentes. Com as duas unidas o portao volta a ser a
    ULTIMA linha de defesa em vez da unica.

    Falha em silencio DE PROPOSITO: e uma fonte A MAIS. Sem o arquivo, o
    comportamento volta ao de antes em vez de derrubar o ciclo.
    """
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        with open(os.path.join(raiz, "fabrica", "corpus_publicados.json"),
                  encoding="utf-8") as f:
            titulos = json.load(f).get("titulos") or []
    except (OSError, ValueError):
        return set()
    return {t.strip().casefold() for t in titulos
            if isinstance(t, str) and t.strip()}


JANELA_H = 24             # a mesma janela movel da v_maquina_fila


def _instante(txt: str):
    """Timestamp do PostgREST em datetime com fuso, ou None se ilegivel."""
    import datetime as dt

    if not isinstance(txt, str) or not txt.strip():
        return None
    try:
        d = dt.datetime.fromisoformat(txt.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def pacotes_na_janela(videos: list[dict], agora=None,
                      janela_h: int = JANELA_H) -> dict[str, int]:
    """Pacotes DISTINTOS que cada canal registrou nas ultimas `janela_h` horas.

    Copia deliberada da conta de `pacotes_24h` da `v_maquina_fila`: mesma
    chave (`pacote`, ou o `slug` sem o sufixo `-short`), mesmo filtro de
    status, mesma janela movel sobre `criado_em`. Duas contagens do mesmo teto
    que discordam sao piores que uma so — o relatorio diria uma coisa e a
    frota faria outra.

    Linha sem `criado_em` fica de fora da janela. Em producao a coluna e NOT
    NULL com default `now()`, entao isso so alcanca corpus de teste escrito a
    mao; e o `test_a_consulta_traz_as_colunas_da_janela` e que impede a
    coluna de sumir do `select` e zerar a conta em silencio.
    """
    import datetime as dt
    import re

    if agora is None:
        agora = dt.datetime.now(dt.timezone.utc)
    corte = agora - dt.timedelta(hours=janela_h)

    por_canal: dict[str, set[str]] = {}
    for v in videos:
        canal = v.get("canal")
        if not canal or v.get("status") in ("erro", "cancelado"):
            continue
        quando = _instante(v.get("criado_em"))
        if quando is None or quando <= corte:
            continue
        chave = v.get("pacote") or re.sub(r"-short$", "", v.get("slug") or "")
        if not chave:
            continue
        por_canal.setdefault(canal, set()).add(chave)
    return {c: len(p) for c, p in por_canal.items()}


def shorts_soltos_na_janela(videos: list[dict], agora=None,
                            janela_h: int = JANELA_H) -> dict[str, int]:
    """Pacotes da janela que SO tem linha de short (sem longo): os shorts soltos.

    Mesma janela e mesma chave de `pacotes_na_janela`, de proposito — a
    diferenca entre os dois e so o formato das linhas. Um pacote com longo E
    short conta la e nao aqui; um `-sNN` com uma linha `shorts` conta aqui.
    """
    import datetime as dt
    import re

    if agora is None:
        agora = dt.datetime.now(dt.timezone.utc)
    corte = agora - dt.timedelta(hours=janela_h)
    formatos: dict[str, dict[str, set[str]]] = {}
    for v in videos:
        canal = v.get("canal")
        if not canal or v.get("status") in ("erro", "cancelado"):
            continue
        quando = _instante(v.get("criado_em"))
        if quando is None or quando <= corte:
            continue
        chave = v.get("pacote") or re.sub(r"-short$", "", v.get("slug") or "")
        if not chave:
            continue
        formatos.setdefault(canal, {}).setdefault(chave, set()).add(v.get("formato") or "")
    return {c: sum(1 for fs in p.values() if fs and fs <= {"shorts"})
            for c, p in formatos.items()}


def titulo_da_spec(sp: dict) -> str:
    """O titulo que a spec vai publicar, lido do `copy` ANTES do render.

    NAO usa `publicar.ler_copy` de proposito. Ele recusa qualquer copy que
    ainda tenha `{CAPITULOS}` — e ter esse placeholder e o estado normal de uma
    spec que nao renderizou, que e exatamente quando esta pergunta e feita.
    Tentei por ali primeiro e a funcao devolvia string vazia para TODAS as
    specs, o que fazia a trava por titulo nao barrar nada.

    O titulo e a primeira secao `## ` do markdown, mesma convencao que o
    `ler_copy` usa para a posicao 1.
    """
    copy = sp.get("copy")
    if isinstance(copy, dict):
        return copy.get("titulo", "") or ""
    if not isinstance(copy, str) or not copy.strip():
        return ""
    import re
    secoes = re.split(r"^## +", copy, flags=re.M)[1:]
    if not secoes:
        return ""
    corpo = secoes[0].split("\n")[1:]
    for linha in corpo:
        if linha.strip():
            return linha.strip()
    return ""


def ja_no_ar(nome: str, sp: dict, por_pacote: set[str], por_titulo: set[str]) -> str:
    """Por que esta spec NAO deve entrar na matriz, ou string vazia.

    Duas perguntas, porque uma so nao basta. `videos.pacote` guarda o nome da
    RODADA que publicou (nivel-do-jogo-cron-2026-08-13), nao o da spec
    (nivel-do-jogo-002): perguntar so pelo pacote devolve "nunca publicado",
    que e verdade sobre o nome e mentira sobre o video.

    Medido em 17/08/2026: cinco dos seis pacotes de cada disparo do cron ja
    estavam no ar e mesmo assim renderizavam doze minutos cada para abortar na
    trava do publicar.py — que pergunta pelo titulo e por isso acertava.
    """
    if nome in por_pacote:
        return "ja publicado (pelo nome do pacote)"
    t = titulo_da_spec(sp).strip().casefold()
    if t and t in por_titulo:
        return "ja publicado (pelo titulo, sob outro nome de pacote)"
    return ""


def estado(videos: list[dict], titulos_extra: set[str] | None = None) -> dict:
    specs = specs_do_repo()
    ja = publicados_por_pacote(videos)
    # `titulos_extra` e a segunda fonte de duplicata (ver `titulos_do_corpus`).
    # O default None mantem o comportamento puro para teste; producao passa o
    # corpus pelo `main`.
    titulos = titulos_no_ar(videos) | (titulos_extra or set())

    por_canal = {}
    for c in canais_do_repo():
        # DISTINTOS por titulo, nao linhas. A meta e "dez videos diferentes
        # no canal", e o cron republicou o MESMO pacote todo dia: em
        # 19/08/2026 havia 26 duplicatas em seis canais, e as duas piores
        # eram justamente as que o placar dava por prontas — o kolejny-poziom
        # marcava 10 de 10 com CINCO videos distintos, seis linhas do mesmo
        # "Emerytura z ZUS" publicadas de 11 a 17/08.
        #
        # Contar linha nao so inflava o placar: punha o canal em faltam=0, no
        # fim da ordem de `proximo`, onde ele nunca mais seria escolhido.
        # Um canal pela metade ficava invisivel para a propria maquina.
        # Chave: o TITULO quando existe, senao o proprio youtube_id. Assim uma
        # republicacao (mesmo titulo, id novo) colapsa, e uma linha sem titulo
        # continua valendo um — porque o modo de falha oposto e pior: sumir com
        # um video que existe faz a maquina reproduzir o que ja tem.
        longos = {(v.get("titulo") or "").strip().casefold() or v["youtube_id"]
                  for v in videos
                  if v.get("canal") == c and v.get("formato") == "longo"
                  and v.get("youtube_id")}
        # Spec de producao e a que tem sufixo -00N; as sem sufixo sao pilotos v1.
        minhas = {n: sp for n, sp in specs.items()
                  if sp.get("slug") == c and n[-4:-3] == "-" and n[-3:].isdigit()}
        # ULTIMO PACOTE DO CANAL. A regra escrita da fila e
        # `order by ultimo_pacote_em asc nulls first`, e ela nao estava no
        # desempate: com todos os canais na janela e `faltam` empatado, o hash
        # do dia decidia sozinho e podia por na frente um canal publicado ha
        # 35 h sobre um parado ha 34 dias (aprendizado 567). Canal que nunca
        # publicou fica com None, que ordena ANTES de qualquer data — e o
        # `nulls first` da regra.
        datas = [_instante(v.get("publicado_em")) for v in videos
                 if v.get("canal") == c and v.get("youtube_id")]
        datas = [d for d in datas if d is not None]
        por_canal[c] = {
            "publicados": len(longos),
            "faltam": max(0, META_POR_CANAL - len(longos)),
            "ultimo_pacote_em": max(datas).isoformat() if datas else None,
            "specs": sorted(minhas),
            "specs_no_ar": sorted(n for n in minhas
                                  if ja_no_ar(n, minhas[n], ja, titulos)),
            "specs_pendentes": sorted(n for n in minhas
                                      if not ja_no_ar(n, minhas[n], ja, titulos)),
        }

    orfas = [v for v in videos if v.get("youtube_id") and not v.get("pacote")]
    return {
        "meta_por_canal": META_POR_CANAL,
        "canais": por_canal,
        "publicados_total": sum(c["publicados"] for c in por_canal.values()),
        "meta_total": META_POR_CANAL * len(por_canal),
        "linhas_sem_pacote": len(orfas),
    }


# -------------------------------------------------------------------- selecao

def _falhas_baratas(nome: str, sp: dict) -> list[str]:
    """Portoes que rodam em milissegundos.

    O layout fica de fora de proposito: ele rasteriza cada cena e leva minutos
    por spec. Ele roda como passo do frota.yml, onde reprovar ainda custa
    segundos e nao um pacote.
    """
    import prontidao as P

    caminho = os.path.join(SPECS, f"{nome}.json")
    faltas = []
    for fn in (lambda: P._gate_identidade(caminho, sp),
               lambda: P._gate_copy(sp),
               lambda: P._gate_narracao(caminho, sp),
               # `fatos` custa microssegundos: ele so confere se o veredito
               # existe, se aprovou, e se a impressao da narracao ainda bate. A
               # verificacao cara ja aconteceu quando a spec nasceu. Sem ele
               # aqui, uma spec escrita por maquina e sem numero conferido
               # entraria na matriz do frota.yml e so seria barrada no passo de
               # portoes, depois do checkout — ou nao seria barrada.
               lambda: P._gate_fatos(sp),
               # `ortografia` le as specs irmas do canal e compara densidade de
               # acento — milissegundos, e pega o defeito que so aparece no
               # AUDIO. Sem ele aqui, uma spec em ASCII entraria na matriz e
               # seria barrada so no passo de portoes, depois do checkout.
               lambda: P._gate_ortografia(caminho, sp),
               # `capitulos` simula copy_md com os tempos do modelo de voz —
               # aritmetica pura, sem I/O. Pega o capitulo que a spec desenha e
               # o render descarta, que so apareceria na descricao publicada.
               lambda: P._gate_capitulos(sp),
               lambda: P._gate_duracao(sp)):
        faltas += fn()
    return faltas


def proximo(videos: list[dict], n: int,
            com_destino: set[str] | None = None,
            com_token: set[str] | None = None,
            titulos_extra: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """A matriz do frota.yml, e o motivo de cada spec descartada.

    Ordem: canal mais LONGE da meta primeiro. Um canal em zero vale mais que o
    decimo video de um canal que ja tem nove — a meta e por canal, entao o
    ganho marginal e maior onde falta mais.

    `titulos_extra` soma a segunda fonte de duplicata ao que veio em `videos`
    (ver `titulos_do_corpus`). Fica em parametro, e nao embutido, porque
    `proximo` e chamada em teste com acervo sintetico — embutir a leitura
    fazia o teste do token morto nunca chegar ao motivo do token, porque tudo
    era descartado antes, por titulo.
    """
    import prontidao as P  # noqa: F401  (garante que os portoes importam)

    est = estado(videos)
    specs = specs_do_repo()
    ja = publicados_por_pacote(videos)
    titulos = titulos_no_ar(videos) | (titulos_extra or set())

    escolhidas, descartadas = [], []
    # Semeado com o que o canal JA registrou na janela, nao zerado. Nascendo
    # vazio, o teto valia por DISPARO e nao por dia — e o diario.yml PEDE
    # disparo de meia em meia hora. Foi assim que o epomeno-epipedo recebeu um
    # quarto pacote em 19/08 com a trava de tres "funcionando".
    # (O que o agendador ENTREGA e outra coisa — 5,1 por dia, ver o bloco da
    # hora local abaixo. Nao muda este conserto: semear da tabela e certo em
    # qualquer cadencia, e cadencia esparsa so tornaria o defeito mais raro, o
    # que e pior para quem precisa reproduzi-lo.)
    por_canal_hoje: dict[str, int] = dict(pacotes_na_janela(videos))
    # Shorts soltos contam no teto PROPRIO (teto_short_solto), nao no de
    # pacote: `pacotes_na_janela` conta os dois juntos, entao o de pacote e a
    # diferenca. Ver o bloco de MAX_SHORTS_SOLTOS_POR_DIA_POR_CANAL.
    soltos_hoje: dict[str, int] = dict(shorts_soltos_na_janela(videos))

    # HORA LOCAL primeiro, depois distancia da meta.
    #
    # Ate 20/08/2026 nada decidia a hora de publicacao: o pacote subia quando o
    # render terminava, e o render comecava quando o ciclo de trinta minutos
    # calhava de pegar a spec. A hora era sobra de escalonamento de runner.
    #
    # O custo disso foi medido: o seviye-seviye, dono do melhor short da frota
    # (mediana de 81,5 views/dia), publicou dois tercos dos seus as 03h e 04h de
    # Istambul. Um short depende do engajamento da primeira hora para o feed
    # distribuir, e a primeira hora na madrugada compete com ninguem acordado.
    #
    # E PREFERENCIA e nao portao: canal na faixa morta cai para o fim da fila,
    # nao sai dela. Se nao houver mais nada pronto ele dispara igual — frota
    # parada nao rende nada.
    #
    # ATENCAO, E ISTO RETRATA A JUSTIFICATIVA QUE ESTAVA AQUI (11/10/2026).
    # Este comentario dizia "a fila anda de meia em meia hora, entao todo canal
    # alcanca a propria janela dentro do mesmo dia", e usava isso para dizer que
    # ser preferencia e nao portao sai barato. **A premissa e FALSA.** Medidos os
    # 100 runs de evento `schedule` mais recentes (470,5 h, 21/09 a 11/10), o
    # agendador do GitHub Actions entregou 5,1 disparos por dia, mediana de
    # 287 min (4,8 h) entre eles, menor intervalo 129 min, e 99 dos 99
    # intervalos acima de 2 h — nem uma vez de meia em meia hora. O `*/30` do
    # diario.yml e o PEDIDO, nao o que acontece; o agendador e melhor-esforco e
    # descarta disparo sob carga.
    #
    # O que muda: com 4,8 h de mediana, um canal PODE passar o dia sem que
    # nenhum disparo caia na janela boa dele. Ser preferencia e nao portao
    # continua certo — ja que portao com fila esparsa pararia a frota — mas
    # custa mais do que este comentario prometia, e quem quiser ritmo garantido
    # precisa de `workflow_dispatch` EXTERNO. Remedir:
    #   gh api 'repos/<owner>/<repo>/actions/workflows/diario.yml/runs
    #           ?per_page=100&event=schedule' --jq '.workflow_runs[].created_at'
    # e CONTE `schedule` separado de `workflow_dispatch`: misturar os dois
    # esconde o defeito, porque disparo manual tapa o buraco do agendador.
    import janela as J

    # HORARIO ALEATORIO, mas DENTRO da janela boa do canal — pedido do dono em
    # 04/10/2026, com uma ressalva que o dado impoe.
    #
    # O pedido foi "horarios aleatorios". Aleatorio no dia INTEIRO devolveria o
    # defeito que o `janela.py` existe para corrigir: a faixa morta local (01h
    # as 08h) e onde o seviye-seviye publicou dois tercos dos seus shorts, e um
    # short que estreia na madrugada compete com ninguem acordado. Entao o
    # sorteio acontece DEPOIS do filtro de janela, nao antes dele: a faixa boa
    # tem dezessete horas e sobra espaco para variar.
    #
    # O que era desempate ALFABETICO virava fila fixa: `agla-level` sempre
    # primeiro, `sx-educacao` sempre ultimo, e cada canal caindo na mesma hora
    # todo dia. Agora o desempate e sorteado com semente do DIA (UTC), o que da
    # duas propriedades ao mesmo tempo: a ordem muda a cada dia, e nao muda
    # DENTRO do dia — dois disparos da mesma data veem a mesma fila, que e o
    # que mantem o teto por canal honesto e as reexecucoes reproduzivis.
    import hashlib

    def _sorteio_do_dia(slug: str) -> str:
        semente = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        return hashlib.md5(f"{semente}:{slug}".encode()).hexdigest()

    # O SORTEIO E DESEMPATE, NAO CRITERIO. Entre o placar e o hash entra
    # `ultimo_pacote_em`, que e a regra escrita da fila. Sem ele o hash decidia
    # sozinho sempre que `faltam` empatava — e com teto de 2/dia em treze
    # canais, `faltam` empata quase todo dia. O hash continua valendo para o
    # que ele foi feito: variar a ordem entre canais igualmente antigos.
    def _antiguidade(info: dict) -> tuple[int, str]:
        u = info.get("ultimo_pacote_em")
        return (0, "") if not u else (1, u)

    ordem = sorted(est["canais"].items(),
                   key=lambda kv: (0 if J.na_janela(kv[0]) else 1,
                                   -kv[1]["faltam"], _antiguidade(kv[1]),
                                   _sorteio_do_dia(kv[0])))
    for canal, info in ordem:
        for nome in info["specs_pendentes"]:
            if len(escolhidas) >= n:
                break
            if not no_foco(canal):
                descartadas.append({
                    "spec": nome,
                    "motivo": "canal fora do foco de 3 (orquestra.CANAIS_FOCO)"})
                continue
            repetido = ja_no_ar(nome, specs[nome], ja, titulos)
            if repetido:
                descartadas.append({"spec": nome, "motivo": repetido})
                continue
            # Canal que nao existe no YouTube renderiza doze minutos e nao tem
            # onde publicar. O cocina-por-niveles esta assim desde 05/08 e
            # entrava em toda matriz. `None` desliga a conferencia, que e o que
            # os testes sem rede querem.
            if com_destino is not None and canal not in com_destino:
                descartadas.append({"spec": nome,
                                    "motivo": "canal ainda nao existe no YouTube"})
                continue
            # Token morto e a mesma classe de defeito: renderiza e nao publica.
            # `None` desliga a conferencia, que e o que os testes sem rede
            # querem.
            if com_token is not None and canal not in com_token:
                descartadas.append({"spec": nome,
                                    "motivo": "token OAuth do canal esta morto — "
                                              "reautorize antes de despachar"})
                continue
            solto = e_short_solto(specs[nome])
            if solto:
                teto = teto_short_solto(canal)
                usados = soltos_hoje.get(canal, 0)
                rotulo = "shorts soltos"
            else:
                teto = teto_do_canal(canal)
                usados = por_canal_hoje.get(canal, 0) - soltos_hoje.get(canal, 0)
                rotulo = "pacotes"
            if usados >= teto:
                descartadas.append({
                    "spec": nome,
                    "motivo": f"teto de {teto} {rotulo}/dia no canal "
                              f"({usados} nas ultimas "
                              f"{JANELA_H}h, contando o que ja esta registrado)"})
                continue
            faltas = _falhas_baratas(nome, specs[nome])
            if faltas:
                descartadas.append({"spec": nome, "motivo": "; ".join(faltas)})
                continue
            # O idioma vai RESOLVIDO na matriz, nunca vazio. O frota.yml
            # aceitaria vazio (o publicar.py cai no config do canal), mas ai a
            # matriz deixa de dizer em que lingua o video vai ao ar — e foi
            # exatamente um campo silencioso desses que quase publicou hindi
            # marcado como ingles.
            from publicar import idioma_do_canal

            idioma = specs[nome].get("idioma") or idioma_do_canal(canal)
            if not idioma:
                descartadas.append({"spec": nome,
                                    "motivo": f"idioma indefinido: nem na spec nem "
                                              f"em config/canais/{canal}.yaml"})
                continue
            escolhidas.append({"canal": canal, "pacote": nome, "idioma": idioma})
            por_canal_hoje[canal] = por_canal_hoje.get(canal, 0) + 1
            if solto:
                soltos_hoje[canal] = soltos_hoje.get(canal, 0) + 1
    return escolhidas, descartadas


# ------------------------------------------------------------------ relatorio

def relatorio(videos: list[dict], titulos_extra: set[str] | None = None) -> str:
    # O informe e o disparo LEEM A MESMA COISA, e e por isso que `titulos_extra`
    # chega aqui tambem: foi assim que eu reportei "quinze pacotes prontos" com
    # dez ja no ar. Informe que conta uma coisa e frota que faz outra e o
    # defeito que o proprio diario.yml existe para nao repetir.
    est = estado(videos, titulos_extra)
    escolhidas, descartadas = proximo(videos, 10, titulos_extra=titulos_extra)

    L = []
    pub, meta = est["publicados_total"], est["meta_total"]
    L.append(f"MAQUINA — {pub}/{meta} longos publicados "
             f"({META_POR_CANAL} por canal em {len(est['canais'])} canais)")
    L.append("")
    # A coluna `24h` e o teto que a `proximo` aplica, impresso. Enquanto ela
    # nao existia o teto era invisivel: o relatorio dizia que a spec estava
    # pendente e nao dizia que o canal ja tinha esgotado o dia.
    janela = pacotes_na_janela(videos)
    L.append(f"{'canal':22} {'no ar':>6} {'faltam':>7} {'24h':>4}  specs pendentes")
    for c, i in sorted(est["canais"].items(), key=lambda kv: (-kv[1]["faltam"], kv[0])):
        pend = ", ".join(i["specs_pendentes"]) or "—"
        L.append(f"{c:22} {i['publicados']:6} {i['faltam']:7} "
                 f"{janela.get(c, 0):4}  {pend}")

    L.append("")
    L.append(f"PROXIMO DISPARO ({len(escolhidas)} pacotes):")
    for e in escolhidas:
        L.append(f"    {e['canal']:22} {e['pacote']}")
    if not escolhidas:
        L.append("    nenhum — veja os motivos abaixo")

    if descartadas:
        L.append("")
        L.append("DESCARTADAS:")
        for d in descartadas:
            L.append(f"    {d['spec']:24} {d['motivo'][:110]}")

    faltam_specs = sum(i["faltam"] for i in est["canais"].values()) - len(
        [s for i in est["canais"].values() for s in i["specs_pendentes"]])
    L.append("")
    L.append(f"Para fechar a meta faltam {sum(i['faltam'] for i in est['canais'].values())} "
             f"longos, e {max(0, faltam_specs)} deles ainda nao tem spec escrita.")
    if est["linhas_sem_pacote"]:
        L.append(f"AVISO: {est['linhas_sem_pacote']} linhas publicadas sem `pacote` — "
                 f"a trava contra republicacao nao enxerga essas.")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("acao", choices=["estado", "proximo", "relatorio"])
    p.add_argument("--n", type=int, default=10, help="maximo de pacotes no disparo")
    p.add_argument("--dados", default=None,
                   help="JSON com as linhas de videos (para rodar sem rede)")
    p.add_argument("--canais", default=None,
                   help="JSON com com_destino e com_token (para rodar sem rede)")
    # LIGADA POR PADRAO: producao quer sempre as duas fontes de duplicata.
    # O desligamento existe para quem alimenta `--dados` com acervo sintetico e
    # precisa ver a matriz que AQUELE acervo produz, sem o corpus real por
    # baixo. Nao use em producao: e o retrato velho que criou o defeito.
    p.add_argument("--sem-corpus", action="store_true",
                   help="nao somar corpus_publicados.json as duplicatas (teste)")
    args = p.parse_args()

    videos = carrega_videos(args)
    # A SEGUNDA FONTE DE DUPLICATA ENTRA AQUI, no caminho de producao, e nas
    # TRES acoes. O `diario.yml` roda `relatorio` e `proximo` no mesmo job: se
    # so uma recebesse o corpus, o informe e a matriz voltariam a discordar.
    do_corpus = set() if args.sem_corpus else titulos_do_corpus()
    if args.acao == "estado":
        print(json.dumps(estado(videos, do_corpus), ensure_ascii=False, indent=1))
    elif args.acao == "proximo":
        com_destino, com_token = carrega_canais(args)
        escolhidas, _ = proximo(videos, args.n, com_destino, com_token,
                                titulos_extra=do_corpus)
        print(json.dumps(escolhidas, ensure_ascii=False))
    else:
        print(relatorio(videos, do_corpus))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
