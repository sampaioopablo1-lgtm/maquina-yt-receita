#!/usr/bin/env python3
"""Quantos pacotes a frota dispara AGORA, e o que falta em cada um dos outros.

Existe porque a pergunta "quantos pacotes estao prontos?" vinha sendo respondida
de cabeca, e a resposta mudava. Cada spec passa por sete portoes, cada um com
um custo de descoberta diferente:

  identidade   `pacote` e `idioma` presentes e coerentes com config/canais/.
               Custo de descobrir tarde: o render escreve num diretorio e a
               entrega procura noutro; ou o video sobe marcado na lingua errada.
  copy         >= 2 secoes reconheciveis, tags dentro do orcamento de 480, e a
               descricao acima das 200 palavras que a rotina pede. Custo tarde:
               o publicar.py aborta DEPOIS do render.
  idioma       a narracao inteira na lingua da VOZ. Custo tarde: o pacote —
               um roteiro meio virado passa nos outros seis e nao tem conserto
               parcial, o roteiro se reescreve.
  narracao     0 erros duros (planilha falada, slop). Custo tarde: o video sai
               com uma cena que ninguem consegue ouvir.
  layout       0 cenas com texto na borda. Custo tarde: 17 min de render e uma
               vaga de publicacao, medido no nivel-do-jogo-002.

O portao `copy` roda contra o `copy` da spec, nao contra o copy.md do render —
entao ele valida a ESTRUTURA e as tags, e nao os capitulos cronometrados, que so
existem depois dos clipes. E o suficiente para separar spec publicavel de spec
que vai abortar.

Uso:
    python3 fabrica/prontidao.py            # todas as specs
    python3 fabrica/prontidao.py <spec.json>
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "fabrica"))

MIN_PALAVRAS_DESCRICAO = 200


def _gate_identidade(caminho, sp):
    # O CANAL sai do `canal.da_spec`, nunca de `sp["slug"]`. Medido em 23/10 as
    # 15:3x, na suite: este portao lia o `slug` CRU como se fosse o canal, e
    # desde 19/10 as 05:2x o slug e o PACOTE — logo `idioma_do_canal` e
    # `trilha_do_canal_config` devolviam "" e as DUAS conferencias de baixo,
    # guardadas por `do_canal and`, deixavam de rodar. **O portao parou de
    # conferir e nao reprovou nada**, que e a falha PERMISSIVA da mira de
    # 19/10 — aqui num PORTAO, que e pior, porque o da mira informa e este
    # autoriza. Medido no disco: 120 das 451 specs de video cegavam as duas.
    #
    # Reproduzido antes do conserto no `epomeno-epipedo-069`: a spec com a
    # trilha do KOLEJNY e a spec declarando `pl` num canal grego passavam as
    # duas LIMPAS. E a trilha e justamente o portao que existe porque o
    # `kolejny-poziom-005` foi ao ar com `Deliberate_Thought` num canal
    # `Wholesome`.
    #
    # O varredor por AST do arquivo da mira nao podia pegar isto: ele procura
    # quem DERIVA o canal errado (`rsplit("-s")`), e aqui ninguem deriva — le-se
    # o slug cru. O teste novo fecha esse vao.
    import canal as canal_mod
    from publicar import idioma_do_canal, trilha_do_canal_config

    faltas = []
    do_canal_slug = canal_mod.da_spec(sp)
    nome = os.path.basename(caminho)[:-5]
    # O `frota.yml` copia a spec para `spec.json` antes de rodar os portoes, de
    # proposito — e o nome que todos os passos do runner esperam. Comparar o
    # campo `pacote` com esse basename faz o portao reprovar TODO pacote no
    # runner: medido em 07/10/2026, o passo "Conferir glifos" imprimia
    # "TRAVADAS (1): identidade: pacote='labtreinamento-s001' != 'spec'" e o job
    # seguia verde, porque o `main()` devolvia 0 de qualquer jeito. Portao que
    # sempre reprova e nunca derruba nada ensina a ignorar o portao.
    # A comparacao vale no DISCO, onde o arquivo tem o nome do pacote.
    if nome not in ("spec", "spec.json") and sp.get("pacote") != nome:
        faltas.append(f"pacote={sp.get('pacote')!r} != {nome!r}")
    do_canal = idioma_do_canal(do_canal_slug)
    if sp.get("idioma"):
        if do_canal and sp["idioma"] != do_canal:
            faltas.append(f"idioma={sp['idioma']!r} mas canal e {do_canal!r}")
    elif not do_canal:
        faltas.append("sem idioma na spec e sem config/canais/")

    # A trilha e do CANAL, nunca do pacote: e a assinatura sonora que o
    # espectador reconhece antes de ler qualquer coisa. Trocar de faixa entre
    # videos do mesmo canal e o equivalente sonoro de trocar de logo.
    #
    # Este portao existe porque em 19/08/2026 o kolejny-poziom-005 foi ao ar
    # com Deliberate_Thought num canal registrado em Wholesome. Os sete
    # portoes passaram — nenhum lia a trilha do canal, que so existia no
    # banco. O unico que pegou foi um teste de repositorio, e ele so podia
    # pegar DEPOIS de uma segunda spec divergir da primeira.
    do_canal_trilha = trilha_do_canal_config(do_canal_slug)
    if do_canal_trilha and sp.get("trilha") and sp["trilha"] != do_canal_trilha:
        faltas.append(f"trilha={sp['trilha']!r} mas a identidade do canal e "
                      f"{do_canal_trilha!r} "
                      f"(config/canais/{do_canal_slug}.yaml)")
    return faltas


# Teto do `snippet.description` no YouTube. Acima disso o videos.insert
# devolve 400 e o upload nem comeca.
def _capitulos_plausiveis(sp) -> str:
    """O bloco de capitulos com o TAMANHO que o render vai produzir.

    Prefere a simulacao real (mesma de `_gate_capitulos`); se a voz nao tiver
    modelo medido, cai numa linha por `cap`, que erra o horario mas acerta a
    largura — e largura e o que este portao mede.
    """
    longo = sp.get("longo") or []
    nomes = [c["cap"] for c in longo if (c or {}).get("cap")] or ["abertura"]
    try:
        import copy_md
        from ensaio import GAP_CENA_S, MODELO_VOZ, duracao_cena

        voz = sp.get("voz", "")
        if voz in MODELO_VOZ:
            tempos = [duracao_cena((c or {}).get("nar") or "", voz) + GAP_CENA_S
                      for c in longo]
            reais = copy_md.capitulos(sp, tempos)
            if reais:
                return "\n".join(reais)
    except Exception:
        pass
    return "\n".join(f"{i}:00 {nome}" for i, nome in enumerate(nomes))


MAX_DESCRICAO = 5000
# O publicar.py acrescenta "\n\nVersao curta: https://youtube.com/shorts/<11>"
# na descricao do LONGO, depois de ler_copy. Sao 51 chars que o portao nao veria
# se olhasse so o que a spec escreve — e um roteiro a 4.990 passaria aqui para
# tomar 400 na API.
RESERVA_LINK_SHORT = 60


def _gate_copy(sp):
    """Le a copy da spec como o publicar.py leria, sem exigir o render."""
    import publicar as P

    bruto = sp.get("copy")
    if not isinstance(bruto, str) or len(bruto) < 200:
        return ["copy e bilhete, nao markdown — publicar.py aborta"]

    # ler_copy prefere o copy.md do workdir; aqui forcamos a spec passando um
    # diretorio que nao tem copy.md, e trocamos os placeholders por conteudo
    # plausivel para o _sem_placeholder nao reprovar o que o render preencheria.
    #
    # {CAPITULOS} ganha os capitulos SIMULADOS, e nao um "0:00 abertura" de
    # treze chars. Com dez capitulos o bloco real passa de 300, e a diferenca
    # e a conta inteira quando o que se mede e distancia para um teto: em
    # 25/08/2026 a kolejny-poziom-011 passou neste portao com folga e tomou 400
    # da API com 5.369 chars. Quando a voz nao tem modelo medido nao da para
    # simular tempo, entao vale uma linha por `cap` com largura tipica.
    falso = dict(sp)
    falso["copy"] = bruto.replace("{CAPITULOS}", _capitulos_plausiveis(sp)).replace(
        "{TRILHA}",
        "Music: Cipher2 by Kevin MacLeod (incompetech.com) — Licensed under "
        "Creative Commons: By Attribution 4.0\n"
        "http://creativecommons.org/licenses/by/4.0/"
    )
    try:
        cp = P.ler_copy(falso, os.path.join(RAIZ, "nao-existe"))
    except SystemExit as e:
        return [str(e)]

    faltas = []
    if not cp["titulo"] or len(cp["titulo"]) > 100:
        faltas.append(f"titulo com {len(cp['titulo'])} chars (limite 100)")
    palavras = len(cp["descricao"].split())
    if palavras < MIN_PALAVRAS_DESCRICAO:
        faltas.append(f"descricao com {palavras} palavras (minimo {MIN_PALAVRAS_DESCRICAO})")
    # O teto, que faltava. So havia PISO aqui, e o teto quem cobrava era a API
    # — depois do render, depois do upload do short, com o pacote ja meio no ar.
    cabe = MAX_DESCRICAO - RESERVA_LINK_SHORT
    if len(cp["descricao"]) > cabe:
        faltas.append(
            f"descricao com {len(cp['descricao'])} chars — o YouTube recusa "
            f"acima de {MAX_DESCRICAO} e o publicar.py ainda soma o link do "
            f"short, entao o limite util e {cabe}. Corte "
            f"{len(cp['descricao']) - cabe} chars"
        )
    if not cp["tags"]:
        faltas.append("sem tags")
    else:
        mantidas, total = P.orcamento_tags(cp["tags"])
        if len(mantidas) < len(cp["tags"]):
            faltas.append(
                f"orcamento de tags corta {len(cp['tags']) - len(mantidas)} de "
                f"{len(cp['tags'])} ({total} chars)"
            )
    if not cp.get("hashtags"):
        faltas.append("sem hashtags")
    if not cp.get("comentario"):
        faltas.append("sem comentario fixado")
    # E A LINHA ACIMA NAO PEGA A AUSENCIA DA SECAO, e eu NAO consegui fazer
    # com que pegasse — medido em 19/10 as 20:3x e RETRATADO as 20:5x. O
    # `comentario` do `ler_copy` e um balde PEGA-TUDO, logo sem a secao propria
    # o que vai ao ar como comentario fixado e a primeira secao que sobrou.
    # Eu liguei aqui uma conferencia por CABECALHO e a suite reprovou 47 testes:
    # o cabecalho TRADUZ (KOMENTARZ, ΣΧΟΛΙΟ, SABITLENEN YORUM, टिप्पणी) e a
    # minha medicao de "322 de 322" tinha filtrado por `## DESCRICAO`, isto e,
    # pelo cabecalho em portugues — amostra que nao podia conter contraexemplo.
    # As outras duas tentativas tambem falharam, e os numeros estao em
    # fabrica/copy_secoes.py. SEM discriminador com procedencia, nao ha portao.
    return faltas


def _gate_narracao(caminho, sp):
    """O `sp` vem do despachante, que ja o carregou.

    Ele RELIA o arquivo que acabara de receber — segundo dono do mesmo fato
    dentro de um portao —, e era isso que impedia o rascunho de ser conferido
    antes de a spec estar no disco (medido em 21/10 as 20:3x: DEZ dos DOZE
    portoes nunca abriram o arquivo).
    """
    import narracao

    erros, _avisos, _todas = narracao.analisa(sp, narracao.idioma_de(sp, None))
    return erros


def _gate_layout(sp):
    """Tinta na borda (o `layout.analisa`) E cena de short em BRANCO.

    O segundo entrou em 19/10 as 19:1x, por um defeito MEU que foi ao ar: o
    `epomeno-epipedo-s069` publicou uma cena `numero` num short, e o
    `svg_cena_retrato` desenha so `titulo`/`cta`, `item`, `lista` e `barras` —
    o resto volta como fundo vazio, SEM erro e SEM aviso. Medido: 146 bytes e
    zero `<text>` naquela cena, contra 600 a 1.500 nas outras.

    E ele entra como PORTAO, nao como aviso de suite, porque o argumento do
    `mira.py` nao se aplica: de 2.750 cenas de short no disco exatamente UMA
    reprova, e e a quebrada. Aviso que reprova o acervo deixa de avisar; este
    reprova so o defeito.
    """
    import layout
    import layouts_do_short as LS

    vazias = []
    try:
        vazias = LS.avisos(sp)
    except Exception as e:  # sonda do render nunca derruba o portao inteiro
        vazias = [f"AMBIENTE, nao a spec: a sonda do retrato falhou: {e}"]
    try:
        return list(layout.analisa(sp)) + vazias
    except RuntimeError as e:
        # `usar_fonte` aborta quando a fonte do canal nao esta na maquina — o
        # agla-level pede Noto Sans Devanagari. Isso e defeito do AMBIENTE, nao
        # da spec, e reprovar a spec por isso esconderia o que ela tem de bom.
        # (O frota.yml instala fonts-noto-core, que traz Devanagari; medido em
        # 13/08/2026 — quatro familias apos o apt-get.)
        return [f"AMBIENTE, nao a spec: {e}"] + vazias


_COBERTURA: dict[int, int] = {}


def _fontes_que_cobrem(cp: int) -> int:
    """Quantas fontes instaladas tem glifo para este codepoint."""
    import subprocess

    if cp not in _COBERTURA:
        r = subprocess.run(["fc-list", f":charset={cp:#x}"],
                           capture_output=True, text=True)
        _COBERTURA[cp] = len([l for l in r.stdout.splitlines() if l.strip()])
    return _COBERTURA[cp]


def _gate_glifos(sp):
    """Nenhum caractere de TELA pode cair em tofu.

    `usar_fonte` ja protege a spec que DECLARA fonte — ele aborta se a familia
    nao estiver instalada. O que ele nao cobre e a spec que NAO declara: ela usa
    o DejaVu Sans e o fontconfig escolhe um fallback sozinho. Se nenhuma fonte
    da maquina tiver o glifo, o resultado nao e vazio, e TOFU: o retangulo
    branco. Tofu tem tinta, entao passa no visual.py e no layout.py, e so
    aparece assistindo ao video.

    ATENCAO, e o que mais importa aqui: a resposta deste portao so vale na
    MAQUINA QUE VAI RENDERIZAR. O container desta sessao tem cobertura Noto
    muito mais larga que o runner do frota.yml, que instala apenas
    fonts-noto-core e fonts-noto-cjk — medido em 13/08/2026, aqui nao existe
    um so codepoint alfabetico com zero fontes, entao rodar isto aqui aprova
    coisa que o runner transformaria em tofu. Por isso o frota.yml chama este
    modulo ANTES do render, junto com o layout.py: la o resultado e verdadeiro.

    O corpus de hoje tem duas escritas nao latinas — grego (64 fontes aqui) e
    devanagari (13, e a agla-level-003 ainda declara a familia certa). Nenhuma
    corre risco agora; este portao existe para a proxima spec, nao para as de
    hoje.

    So o texto de TELA entra: kicker, sub, preco, itens, thumb, e o `nar` do
    short (que vira legenda queimada). O `nar` do longo vai para o .srt, que o
    YouTube renderiza com as fontes do espectador.
    """
    alvos = []
    for c in sp.get("longo") or []:
        for k in ("kicker", "sub", "preco"):
            if c.get(k):
                alvos.append(c[k])
        alvos.extend(c.get("itens") or [])
    for c in sp.get("short") or []:
        for k in ("kicker", "sub", "preco", "nar"):
            if c.get(k):
                alvos.append(c[k])
        alvos.extend(c.get("itens") or [])
    for k in ("l1", "l2"):
        if (sp.get("thumb") or {}).get(k):
            alvos.append(sp["thumb"][k])

    sem_glifo = sorted({
        ch for ch in "".join(alvos)
        if ch.isalpha() and _fontes_que_cobrem(ord(ch)) == 0
    })
    if not sem_glifo:
        return []
    amostra = " ".join(f"{ch!r} (U+{ord(ch):04X})" for ch in sem_glifo[:8])
    return [f"{len(sem_glifo)} caractere(s) sem fonte nesta maquina — sairiam "
            f"como tofu: {amostra}"]


# Caracteres que a lingua EXIGE e que o ASCII nao tem. Grego, hindi e as demais
# escritas nao latinas ficam de fora porque o portao de idioma ja as pega: la a
# falta de acento nao existe, o alfabeto inteiro seria outro.
DIACRITICOS = {
    "tr": "çğıöşüÇĞİÖŞÜâî",
    "pl": "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ",
    "pt": "áàâãéêíóôõúüçÁÀÂÃÉÊÍÓÔÕÚÇ",
    "es": "áéíóúñüÁÉÍÓÚÑ",
    # `el` ENTROU EM 19/10 as 22:3x, e a falta dele era o 725 DENTRO do portao:
    # a tabela cobria quatro idiomas e o portao era reportado como da frota. O
    # grego e 87 das specs de short — o SEGUNDO maior idioma — e o canal onde a
    # falha de acento de fato aconteceu (a descricao do `epomeno-epipedo-s068`
    # subiu sem tonos em 19/10 as 15:3x).
    #
    # MEDIDO antes de ligar, pelo discriminador de tirar os acentos de uma spec
    # e rodar o portao: pt-BR acusava (0,0% contra 4,5%), pl acusava (0,9%
    # contra 6,8%) e **el passava LIMPO**. Com a tabela, as 87 specs gregas
    # medem 11,34% a 15,36%, mediana 13,85%, e **ZERO** delas fica abaixo do
    # PISO_REFERENCIA de 2% — logo isto reprova a peca quebrada e NENHUMA do
    # acervo, que e a mesma conta que pos o cartao em branco no portao `layout`.
    #
    # Sao as vogais com tonos e com dialitika, nas duas caixas. O sigma final e
    # o acento agudo isolado NAO entram: eles nao sao diacriticos de vogal.
    "el": "άέήίόύώΆΈΉΊΌΎΏϊϋΐΰΪΫ",
}

# Abaixo disso o canal nao usa acento o bastante para servir de referencia.
PISO_REFERENCIA = 0.02


def _sem_numerais(txt: str, base: str) -> str:
    """O mesmo texto, sem as palavras que sao numero por extenso.

    NUMERAL POR EXTENSO NAO ACENTUA, e isso desloca a densidade para baixo sem
    que exista defeito nenhum. Medido em 14/09/2026 na nivel-do-jogo-003: o
    short fala "quatrocentos e quarenta e nove reais e noventa centavos" e
    "mil seiscentos e vinte e um", e 41% das palavras sao numeral. A densidade
    dava 1,89% contra um limite de 2,10% e o portao acusava — mas o texto esta
    inteiro certo: `e`, `minimo`, `propria`, `esta` e `video` acentuados onde
    devem. Tirando so os numerais, a mesma spec mede 3,07% e passa.

    Isto APERTA a medida, nao afrouxa o portao: o que ele existe para pegar e
    ASCII puro, e texto sem acento nenhum continua medindo 0% depois de tirar
    os numerais — nao ha como um defeito se esconder aqui. O que muda e que a
    spec numerosa para de ser confundida com a spec escrita sem acento.

    A lista de numerais e a MESMA que `narracao.conta_numeros` usa, por idioma,
    para nao existirem duas nocoes de "isto e um numero" no repositorio.
    """
    import re

    from narracao import NUMEROS, normaliza

    padrao = NUMEROS.get(base)
    if not padrao:
        return txt
    fica = []
    for tok in re.findall(r"\S+", txt):
        # casa no token NORMALIZADO (a lista e sem acento), mas guarda o
        # ORIGINAL: e nele que os acentos serao contados.
        alvo = tok if base == "hi" else normaliza(tok)
        if not re.search(padrao, alvo):
            fica.append(tok)
    return " ".join(fica)


def _densidade_diacritica(cenas, tabela: str, base: str = "") -> float | None:
    txt = "".join((c or {}).get("nar") or "" for c in cenas)
    if base:
        txt = _sem_numerais(txt, base)
    letras = sum(1 for ch in txt if ch.isalpha())
    if not letras:
        return None
    return sum(1 for ch in txt if ch in tabela) / letras


def _letras(cenas, base: str = "") -> int:
    txt = "".join((c or {}).get("nar") or "" for c in cenas)
    if base:
        txt = _sem_numerais(txt, base)
    return sum(1 for ch in txt if ch.isalpha())


# Quantas specs precisam acentuar para que a mediana delas vire referencia. Com
# duas, uma convencao pessoal de um canal so viraria lei para a lingua inteira.
MINIMO_REFERENCIA_IDIOMA = 3

# Abaixo disto a densidade e ruido: uma frase curta em portugues pode nao ter
# acento nenhum sem que nada esteja errado. Um short desta frota tem 30 a 43
# segundos de fala, que sao ~400 a 700 letras — folga grande sobre o piso.
MINIMO_LETRAS_MEDIDAS = 150


def _referencia_do_idioma(base: str, tabela: str, caminho: str) -> float:
    """Quanto acentua quem escreve esta lingua DIREITO, nos outros canais.

    So entram as specs acima do piso: a pergunta e "qual e a densidade de quem
    acentua", e uma spec em ASCII nao responde essa pergunta — ela e o caso que
    o portao existe para pegar. Deixar as zeradas na conta seria permitir que o
    defeito rebaixasse a barra que deveria acusa-lo.
    """
    import glob
    import statistics

    eu = os.path.basename(caminho)
    boas = []
    for outro in sorted(glob.glob(os.path.join(RAIZ, "fabrica/specs", "*.json"))):
        if os.path.basename(outro) == eu:
            continue
        try:
            o = json.load(open(outro, encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        idi = (o.get("idioma") or "").lower()
        outro_base = ("pt" if idi.startswith("pt") else
                      "es" if idi.startswith("es") else idi)
        if outro_base != base:
            continue
        d = _densidade_diacritica(o.get("longo") or [], tabela, base)
        if d is not None and d >= PISO_REFERENCIA:
            boas.append(d)
    if len(boas) < MINIMO_REFERENCIA_IDIOMA:
        return 0.0
    return statistics.median(boas)


def _gate_ortografia(caminho, sp):
    """A narracao usa os acentos que as OUTRAS specs deste canal usam?

    Nenhum dos sete portoes olhava para isto, e o defeito e mudo: turco sem
    acento continua parecendo turco, passa no portao de idioma, passa no de
    glifos (ASCII sempre tem fonte), e chega ao TTS — que pronuncia outra coisa.
    "acacagim" nao e "acacagim", e "sozlesme" nao e "sozlesme".

    Medido em 20/08/2026 sobre o corpus, densidade de acento por letra:

        tr  seviye-seviye-002/003    0,1270 e 0,1271     consistente
        pl  kolejny-poziom-006       0,0677
        pl  kolejny-poziom-003/004   0,0000              <- foram ao ar assim
        pt  varias                   0,0000              <- convencao mista

    Por isso o portao NAO afirma que toda lingua precisa de acento: ele afirma
    que uma spec nao pode divergir do PROPRIO CANAL. Onde as specs anteriores
    acentuam, a nova tem de acentuar; onde o canal nunca acentuou, nao ha
    referencia e o portao se cala. Assim ele pega a divergencia real sem
    inventar uma regra de ortografia que o corpus nao sustenta.

    Descoberto escrevendo a seviye-seviye-004: eu escrevi as 72 cenas em ASCII
    num canal cujas outras duas specs acentuam 12,7% das letras, e nada acusou.

    E O SHORT? Ate 25/08/2026 este portao lia so `sp["longo"]`, e por isso
    deixou passar metade do defeito que existe para pegar. Medido escrevendo a
    seja-mais-magra-006: escrevi as duas partes em ASCII, o portao acusou, eu
    consertei o longo — e o portao SE CALOU com o short ainda inteiro sem
    acento. So peguei relendo o texto na mao.

    Somar os dois blocos numa densidade so nao serve: o longo tem ~7.900
    caracteres e o short ~500, entao um short 100% em ASCII move a media menos
    de 4% e cabe folgado dentro da folga de metade. Cada bloco tem de ser
    medido por si — e e o short que recebe distribuicao.
    """
    import glob
    import statistics

    idi = (sp.get("idioma") or "").lower()
    base = ("pt" if idi.startswith("pt") else
            "es" if idi.startswith("es") else idi)
    tabela = DIACRITICOS.get(base)
    if not tabela:
        return []

    blocos = [("longo", sp.get("longo") or []), ("short", sp.get("short") or [])]
    blocos = [(nome, _densidade_diacritica(cenas, tabela, base), _letras(cenas, base))
              for nome, cenas in blocos]
    if all(d is None for _, d, _ in blocos):
        return []

    # O prefixo do glob e o CANAL, nao o `slug` cru (23/10 as 18:4x). Aqui a
    # cegueira NAO calava o portao: sem vizinhas a referencia cai abaixo do
    # piso e ele troca para a populacao do IDIOMA, que e o fallback escrito
    # abaixo. MEDIDO: nas 122 specs de slug novo o veredito sai IDENTICO nos
    # dois caminhos, 122 de 122 — logo isto e UM DONO, nao conserto de defeito
    # ativo, e vai dito assim em vez de vendido como conserto.
    import canal as _canal
    slug = _canal.da_spec(sp)
    eu = os.path.basename(caminho)
    vizinhas = []
    for outro in sorted(glob.glob(os.path.join(RAIZ, "fabrica/specs", f"{slug}-*.json"))):
        if os.path.basename(outro) == eu:
            continue
        try:
            o = json.load(open(outro, encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        d = _densidade_diacritica(o.get("longo") or [], tabela, base)
        if d is not None:
            vizinhas.append(d)

    # So as vizinhas que ACENTUAM entram na mediana do canal. A regra ja estava
    # escrita logo abaixo, para a populacao do idioma — "incluir as zeradas
    # seria deixar o defeito rebaixar a propria referencia" — mas nao valia
    # aqui, e o buraco apareceu em 26/08/2026: a labtreinamento tem duas specs
    # da fase ASCII (002 e 003, 0,00%) e tres que acentuam. Com tres vizinhas a
    # mediana dava 0,00%, o portao caia na referencia do idioma (4,10%) e
    # acusava o short da 004 a 1,57%. Bastou a 006 nascer para a mediana virar
    # 2,25% — a media aritmetica de um zero com um acerto — passar do piso e
    # baixar o limite para 1,12%: o mesmo defeito, agora aprovado, e por ter
    # escrito uma spec CERTA. Referencia se tira de quem escreve direito.
    acentuam = [d for d in vizinhas if d >= PISO_REFERENCIA]
    referencia = statistics.median(acentuam) if acentuam else 0.0
    if referencia < PISO_REFERENCIA:
        # O canal nao serve de referencia. Ate 20/08/2026 o portao parava aqui,
        # e esse era o buraco: um canal ERRADO POR INTEIRO tem referencia zero
        # e nunca acusa nada. O sx-educacao tem duas specs, as duas com 0,00%
        # de acento em portugues, e as duas ja no ar — o portao ficou calado
        # justamente onde havia mais o que dizer.
        #
        # A saida e trocar de populacao, nao de regra: pergunta-se quanto
        # acentua quem escreve ESTA LINGUA direito, olhando as specs dos OUTROS
        # canais do mesmo idioma. E so as que acentuam entram na conta — incluir
        # as zeradas seria deixar o defeito rebaixar a propria referencia. Em
        # pt a mediana das nove specs sai 1,85% (abaixo do piso, portao mudo de
        # novo); a mediana das que acentuam sai 4,10%, que e a resposta certa.
        referencia = _referencia_do_idioma(base, tabela, caminho)
    if referencia < PISO_REFERENCIA:
        return []          # nem o canal nem o idioma dao referencia

    de_onde = (f"nas outras specs de {slug} que acentuam" if acentuam
               and statistics.median(acentuam) >= PISO_REFERENCIA
               else f"nas specs de {base} que acentuam")

    # Metade da referencia e folga larga de proposito: texto varia, e o que
    # este portao procura e o caso de ASCII puro, nao a flutuacao normal.
    notas = []
    for nome, minha, letras in blocos:
        if minha is None or letras < MINIMO_LETRAS_MEDIDAS:
            continue
        if minha < referencia / 2:
            notas.append(
                f"acentuacao fora do padrao no {nome}: {minha:.1%} das letras "
                f"contra {referencia:.1%} {de_onde}. Em {base} isso muda a "
                f"pronuncia do TTS, e nenhum outro portao enxerga — o texto "
                f"continua parecendo a lingua certa")
    return notas


# Margem sobre o `MIN_CAP` do `copy_md`, exigida na ESTIMATIVA.
#
# 1,07 sai do maior desvio ja medido do modelo de voz — +4,9% na
# pt-BR-FranciscaNeural — arredondado para cima. Com MIN_CAP=60 isso da 64,2 s,
# que e a regra que o `ensaio.py` ja mandava em texto e que nada obrigava.
MARGEM_CAP = 1.07


def _capitulos_sem_margem(longo, tempos, min_cap):
    """Capitulos que abrem cedo demais para sobreviver ao desvio da voz."""
    fora, t, ultimo = [], 0.0, None
    for i, c in enumerate(longo):
        if c.get("cap"):
            if ultimo is not None:
                dt = t - ultimo[1]
                if min_cap <= dt < min_cap * MARGEM_CAP:
                    fora.append(f"{ultimo[0]!r} dura {dt:.1f}s")
            ultimo = (c["cap"], t)
        t += tempos[i]
    return fora


def _gate_capitulos(sp):
    """Capitulo que a spec desenha e o render nao produz some calado.

    `copy_md.capitulos` so trata como abertura de secao uma cena de layout
    `titulo` ou `broll` — a heuristica existe porque `cap` e usado SOLTO no
    acervo antigo (a cocina-por-niveles-002 tem 69 cenas com `cap`) e honrar
    todos viraria capitulo a cada minuto. Isso ja custou um pacote antes, com
    `broll`, e virou o aprendizado 311.

    O caso novo e o oposto: nas specs escritas com os ajudantes T/I/L/B/C o
    `cap` aparece UMA VEZ por capitulo, e e marcador de autor. Quando um deles
    abre com layout `item`, o render descarta e ninguem ve — a seviye-seviye-004
    desenhou 7 capitulos e publicou 6.

    Por isso o portao so opina quando o `cap` esta sendo usado como marcador:
    entre 6 e 12 ocorrencias. Fora dela ele se cala, porque ali quem manda e a
    heuristica de layout e mexer nisso quebraria o acervo.

    O TETO ERA 8, e 8 era o teto da faixa que a rotina pedia ATE 25/08/2026. A
    rotina mudou por medida — o longo de melhor retencao do kolejny-poziom tem
    NOVE capitulos, o de pior tem sete — e passou a pedir MAIS capitulos. No
    mesmo dia a kolejny-poziom-011 desenhou DEZ e produziria CINCO, e o portao
    ficou calado justamente porque dez estava acima do teto. Ou seja: ele se
    calava exatamente na faixa que a rotina agora considera boa.

    E a causa dos cinco perdidos nao foi layout, foi TEMPO: `copy_md.capitulos`
    so abre capitulo `MIN_CAP` segundos depois do anterior, e capitulo de 57 s
    some calado. Mais capitulos no mesmo video encurta cada um, entao a faixa
    nova e justamente onde este modo de falha aparece.

    Doze e o teto novo porque a heuristica antiga tem de continuar mandando no
    acervo solto: a cocina-por-niveles-002 usa `cap` em 69 cenas. Conferido em
    25/08/2026 contra as 50+ specs do diretorio: as unicas entre 9 e 12 sao as
    seis specs de CANAL (game-money-lab, kolejny-poziom, next-level-money,
    nivel-do-jogo, resep-naik-level, seviye-seviye), e as seis ja sao
    descartadas hoje pelo portao de `copy` — descricao abaixo de 200 palavras e
    sem hashtags. Ligar o portao nelas nao tira nada da frota.

    Os tempos sao estimados pelo modelo de voz, e nao pelos clipes: o portao
    roda ANTES do render.

    E AQUI ESTAVA ESCRITO QUE A CONTAGEM "nao muda por dois por cento". O dado
    derrubou isso em 01/09/2026, no setiap-level-014: oito capitulos
    desenhados, o portao passou LIMPO, e o render entregou SETE.

    A causa e aritmetica simples que o texto antigo nao fez. O capitulo 4 tinha
    60,8 s ESTIMADOS contra um `MIN_CAP` de 60 s — folga de 0,8 s, que e 1,3%.
    O desvio do modelo de voz e maior que isso: mediu +2,0% na id-ID-ArdiNeural
    e chega a +4,9% na pt-BR-FranciscaNeural, e ele NAO tem sinal fixo (a
    hi-IN-MadhurNeural sai em -0,2%). Quando o desvio joga para baixo, o
    capitulo cruza os 60 s e `copy_md` o engole calado — o capitulo seguinte
    desaparece da descricao e o portao ja tinha dito que estava tudo bem.

    Por isso o portao passou a exigir MARGEM_CAP, e nao `MIN_CAP` cru. Isso
    APERTA o portao, nao afrouxa: o que era 60 s vira 64,2 s, que e exatamente
    o "desenhe cada capitulo com ~64s NA ESTIMATIVA, nunca 60" que o docstring
    do `ensaio.py` ja mandava desde 31/08 sem nada obrigar.
    """
    import copy_md
    from ensaio import GAP_CENA_S, MODELO_VOZ, duracao_cena

    longo = sp.get("longo") or []
    voz = sp.get("voz", "")
    desenhados = sum(1 for c in longo if (c or {}).get("cap"))
    if not (6 <= desenhados <= 12) or voz not in MODELO_VOZ:
        return []

    tempos = [duracao_cena((c or {}).get("nar") or "", voz) + GAP_CENA_S
              for c in longo]
    try:
        produzidos = len(copy_md.capitulos(sp, tempos))
    except (KeyError, IndexError) as e:
        return [f"nao consegui simular os capitulos: {e}"]

    curtos_na_margem = _capitulos_sem_margem(longo, tempos, copy_md.MIN_CAP)
    if produzidos == desenhados and not curtos_na_margem:
        return []
    if produzidos == desenhados:
        return [f"{desenhados} capitulos e {produzidos} produzidos NA "
                f"ESTIMATIVA, mas sem margem para o desvio da voz: "
                f"{'; '.join(curtos_na_margem)}. O piso do `copy_md` e "
                f"{copy_md.MIN_CAP:.0f}s e o modelo de voz erra ate 4,9% nos "
                f"dois sentidos — capitulo que passa raspando na estimativa "
                f"some no render (setiap-level-014, 01/09/2026). Estique o "
                f"texto ate {copy_md.MIN_CAP * MARGEM_CAP:.0f}s estimados"]
    perdidos = [c.get("cap") for c in longo
                if c.get("cap") and c.get("layout") not in ("titulo", "broll")]
    if perdidos:
        return [f"{desenhados} capitulos desenhados e {produzidos} produzidos — "
                f"abre(m) em layout que o render ignora: {perdidos}. "
                f"Abertura de capitulo tem de ser layout `titulo` ou `broll`"]

    # Sobrou a outra causa, e ela precisa ser DITA: com as aberturas todas em
    # `titulo`, o que derruba capitulo e a distancia ate o anterior. Dizer
    # "tem de ser titulo" aqui manda o autor conferir o que ja esta certo — foi
    # o que quase aconteceu com a kolejny-poziom-011, dez desenhados e cinco
    # produzidos, todas as dez aberturas em `titulo`.
    curtos, t, ultimo = [], 0.0, None
    for i, c in enumerate(longo):
        if c.get("cap"):
            if ultimo is not None and t - ultimo[1] < copy_md.MIN_CAP:
                curtos.append(f"{ultimo[0]!r} dura {t - ultimo[1]:.0f}s")
            ultimo = (c["cap"], t)
        t += tempos[i]
    detalhe = f": {'; '.join(curtos)}" if curtos else ""
    return [f"{desenhados} capitulos desenhados e {produzidos} produzidos. As "
            f"aberturas estao no layout certo, entao o que derruba e a "
            f"DISTANCIA: `copy_md` so abre capitulo {copy_md.MIN_CAP:.0f}s "
            f"depois do anterior{detalhe}"]


PISO_LONGO_S = 480     # 8 min: piso duro da rotina
TETO_LONGO_S = 900     # 15 min, salvo canal escalonado
# O PISO DE 30 s ERA HABITO NOSSO, SEM PROCEDENCIA — baixado a 18 em 12/10.
#
# Ele estava aqui como constante nua, sem comentario e sem medicao, e NAO e
# regra do YouTube: Shorts aceita de ~1 s a 3 min. O teto de 45 (com o 43,1
# efetivo pela margem) SIM tem procedencia, porque e a faixa de elegibilidade de
# Short. O piso nao tinha nenhuma, e estava travando a unica coisa que as tres
# fontes de tendencia apontam e que nunca foi testada: peca curta.
#
# 18 e escolhido para dar folga a mira nova do labtreinamento (20 a 26 REAIS,
# que pedem 24,4 a 31,7 ESTIMADOS com o fator do Piper) sem abrir a porta para
# peca de cinco segundos entrar por descuido. Se alguem quiser ir abaixo de 18,
# tem de mexer aqui de proposito e escrever por que.
SHORT_MIN_S, SHORT_MAX_S = 18, 45
# Residuo do modelo de voz em SHORT, DEPOIS de corrigido o vies.
#
# Esta constante tem uma historia que vale mais que o numero. Ela mudou quatro
# vezes em dois dias — 3%, 5%, 7%, 7,5% — e as quatro pelo mesmo motivo: um
# short novo ia ao ar, eu media UM erro, ele estourava a margem, eu subia a
# margem para cobrir o pior caso ate ali. Isso nunca converge, porque o MAXIMO
# de uma amostra cresce com n. Era perseguicao, nao regra.
#
# O que encerrou a perseguicao nao foi estatistica melhor: foi descobrir que o
# dado ja estava no banco. A esteira grava `videos.duracao_s` com ffprobe do
# arquivo montado — a duracao REAL de todo short publicado esta la desde o
# primeiro dia. Eu media de um em um o que dava para medir de uma vez (a mesma
# classe do aprendizado 378: contar arquivo em vez de contar trabalho).
#
# Com as 30 medidas validas de uma vez, o diagnostico muda: 28 das 30 erram
# para CIMA, mediana +4,7%. Nao e dispersao em torno do certo, e VIES — e eu
# tinha declarado o contrario de manha, com nove medidas e tres delas mal
# pareadas. Margem de seguranca nao conserta vies: ela esconde, e cobra o preco
# de reprovar roteiro bom. Quem conserta e `ensaio.VIES_SHORT`, aplicado a
# PREVISAO. A margem fica so com o que sobra depois dele.
#
# Percentil 95 do residuo, nao o maximo: com n=30 o percentil e estimavel e o
# maximo continua sendo ruido. Os dois numeros saem de `calibra_short.py` e
# `test_calibra_short` cobra que eles batam com `medidas_short.tsv`.
MARGEM_SHORT = 0.043


def _faixa_do_short(sp):
    """Delega para `ensaio.faixa_do_short`, que e a FONTE UNICA da faixa.

    Esta funcao nasceu aqui em 16/10/2026 e durou uma rodada: o `etapas.py`
    tinha o MESMO limite cravado a mao, e o render morreu depois de montar o
    arquivo. Faixa de duracao do short se le de UM lugar.
    """
    from ensaio import faixa_do_short
    return faixa_do_short(sp)


def _gate_duracao(sp):
    """Duracao pelos DOIS termos medidos da voz: chars/R + frases*P.

    A versao anterior dividia por uma taxa unica e somava 0,5 s por CENA de
    respiracao. Os dois pedacos estavam errados, e no mesmo sentido.

    A taxa unica nao existe: medido em 14/08/2026, a id-ID-Gadis le a 15,19
    chars/s num texto de duas frases longas e a 8,19 no mesmo idioma com doze
    frases curtas. Mesma voz, 85% de diferenca. O que muda nao e a voz, e a
    quantidade de pontos finais — e cada ponto final custa silencio.

    E a respiracao nao e por cena: e por FRASE. O corpus tem 2,13 frases por
    cena na mediana, mas vai de 1,53 (agla-level-003) a 3,20 (nivel-do-jogo-002)
    — um fator de dois que o termo por cena nao enxergava.

    O short e o que mais importa aqui: em canal frio e ele que entrega, e a
    rotina exige 30 a 45 s. Abaixo de 30 nao e "curtinho", e fora do formato.
    """
    from ensaio import MODELO_VOZ, duracao_estimada, duracao_estimada_short

    voz = sp.get("voz", "")
    if voz not in MODELO_VOZ:
        return [f"voz {voz!r} sem modelo medido — meca antes de dimensionar"]

    faltas = []
    longo = sp.get("longo") or []
    if longo:
        d = duracao_estimada(longo, voz)
        if d < PISO_LONGO_S:
            faltas.append(f"longo com {d/60:.1f} min — abaixo do piso de 8 min")
        elif d > TETO_LONGO_S:
            faltas.append(f"longo com {d/60:.1f} min — acima de 15 min; so vale "
                          f"em canal escalonado, e o escalonamento vai no config")
    short = sp.get("short") or []
    if short:
        piso_s, teto_s = _faixa_do_short(sp)
        ds = duracao_estimada_short(short, voz)
        # `duracao_estimada_short` ja aplica `ensaio.VIES_SHORT`, o vies
        # medido do modelo em short. `ds` aqui e previsao CORRIGIDA — o que
        # sobra e o residuo, e e so ele que MARGEM_SHORT precisa cobrir.
        #
        # A conta e sobre a PREVISAO, nao sobre o teto: o erro vale
        # `ds x (1 + margem)`, entao o limite e `SHORT_MAX_S / (1 + margem)`.
        # A versao anterior escrevia `SHORT_MAX_S x (1 - margem)`, que e outra
        # coisa — mais apertada, e apertada por acidente e nao por decisao.
        #
        # A margem vale so no TETO. No piso o vies ja foi corrigido, e o que
        # sobra e simetrico: nao ha lado seguro para escolher.
        teto = teto_s / (1 + MARGEM_SHORT)
        if ds < piso_s:
            faltas.append(f"short com {ds:.0f} s — abaixo dos {piso_s} s "
                          f"que a faixa desta peca pede")
        elif ds > teto:
            faltas.append(f"short com {ds:.1f} s previstos (ja corrigidos do "
                          f"vies) — acima de {teto:.1f} s. O teto desta peca e "
                          f"{teto_s} s e o residuo do modelo chega a "
                          f"{MARGEM_SHORT:.1%}, entao {teto:.1f} previstos ja e "
                          f"o limite seguro")

        # E O PROVEDOR NAO E CONHECIDO NA HORA DE ESCREVER A SPEC. Aprendizado
        # 711: `MODELO_VOZ` e do edge-tts, e o Piper narra 10 a 20% mais rapido
        # (oito pecas, todas negativas, 1/256 sob a nula). Quem decide o
        # provedor e o RUNNER, depois das tres tentativas do edge — a spec
        # declara a voz do edge mesmo quando o Piper e que fala.
        #
        # Entao o `ds` acima julga UM dos dois mundos possiveis, e foi assim
        # que o `labtreinamento-s014` (`K-k8vT0IY2M`) foi ao ar com 29 s reais
        # contra um piso de 30: portao verde fabricando "esta tudo certo"
        # porque o instrumento media outra coisa.
        #
        # A peca tem de caber na faixa SEJA QUEM FOR que narre. Isto NAO e
        # limiar novo — `SHORT_MIN_S`/`SHORT_MAX_S` sao os mesmos, e o fator do
        # Piper e medido (`ensaio.FATOR_PIPER`). Medido em 13/10 antes de
        # ligar: das specs de short com voz modelada, ZERO passavam aqui com o
        # Piper fora da faixa, logo isto fecha um buraco LATENTE e nao reprova
        # nada que exista. Fechar antes de doer e o ponto.
        from ensaio import duracao_real_prevista
        for provedor in ("edge", "piper"):
            dr = duracao_real_prevista(short, voz, provedor)
            if dr < piso_s or dr > teto_s:
                faltas.append(
                    f"short com {dr:.1f} s REAIS previstos se quem narrar for "
                    f"o {provedor} — fora de {piso_s} a {teto_s} s. "
                    f"O provedor se decide no RUNNER (711), entao a peca tem "
                    f"de caber na faixa nos DOIS casos; o estimado de "
                    f"{ds:.1f} s sozinho nao garante isso.")
    return faltas


def _gate_idioma(sp):
    """A narracao INTEIRA na lingua da voz. Nenhum outro portao olha para isso.

    Custo de descobrir tarde: o pacote. Um roteiro meio indonesio e meio
    portugues passa nos outros seis — o ritmo e medido igual, o alfabeto e o
    mesmo, os caracteres contam igual — e produz um video que ninguem assiste,
    porque o TTS le portugues com fonemas indonesios.
    """
    import idioma

    return idioma.analisa(sp)


def _gate_fatos(sp):
    """Numero conferido contra fonte — mas so em spec escrita pela MAQUINA.

    O corte por `autoria` nao e concessao, e a fronteira exata do problema.
    Enquanto todo roteiro saia escrito a mao pela rotina horaria, as "duas
    fontes que batem" eram cumpridas na PESQUISA, antes de a spec existir, e
    ficavam registradas no cabecalho do `.build.py` — o labtreinamento-003 cita
    committee.iso.org e quatro certificadoras em doze linhas de docstring. Um
    portao que exigisse veredito dessas specs estaria pedindo que a maquina
    reconferisse trabalho ja conferido, e o preco seria alto: nenhuma das 50
    specs do diretorio tem `fatos`, entao ligar isto para todas travaria a
    frota inteira no proximo ciclo de trinta minutos.

    O que muda com o gerador e QUEM garante. Texto escrito por modelo afirma
    com a mesma fluencia sendo verdade ou nao, e nenhum dos outros sete portoes
    olha para o mundo. Entao a regra e: quem se declara `autoria: maquina`
    passa pelo `fatos.py`; quem nao se declara continua respondendo pela
    pesquisa que ja fez.

    Spec de maquina sem o campo nao existe: o `autor.py` grava os dois juntos.
    """
    if sp.get("autoria") != "maquina":
        return []
    import fatos

    return fatos.conferir(sp)


# --------------------------------------------------------------- a similaridade

DUPLICATA_DURA = 0.90


def _titulo_do_copy(sp) -> str:
    """O titulo que VAI AO AR, e as duas geracoes de copy nao o guardam igual.

    Nas specs antigas (nivel-do-jogo-002) a primeira linha `# ` e o proprio
    titulo publicado. Nas novas (next-level-money-009) a linha `# ` e uma
    descricao de trabalho e o titulo real mora na secao `## TITULO` — foi
    exatamente isso que fez a primeira versao deste portao aprovar um pacote
    cujo titulo ja estava no corpus: ela leu a descricao, comparou a descricao,
    e nao achou nada. Entao `## TITULO` vem primeiro e o `# ` e so o resto.
    """
    for t in _titulos_do_copy(sp):
        return t
    return ""


def _titulos_do_copy(sp) -> list[str]:
    """TODOS os titulos que esta spec poria no ar, o do SHORT primeiro.

    MEDIDO em 15/10 as 08:2x, e e a MESMA classe de erro que o docstring acima
    descreve, uma camada adiante. O `_titulo_do_copy` devolvia o `## TITULO`
    LONGO — e o `corpus_publicados.json` guarda o `## TITULO SHORT`, que e o que
    o YouTube recebe (nota de 13/10 no `CLAUDE.md`). Logo a trava de titulo
    IDENTICO comparava uma forma contra um corpus da OUTRA forma, e **nao podia
    casar nunca** em short solto.

    O custo foi medido e e exatamente UM: o `labtreinamento-s051`
    (`iRSJ6w03lj0`) foi ao ar com o MESMO `## TITULO SHORT` do
    `labtreinamento-s038` (`EgcUqRhx9IY`) — "Conclusao nao e situacao" — e com a
    mesma familia de entrada errada. Varrendo as specs, essa e a UNICA colisao de
    titulo curto da frota inteira.

    E a mesma causa cegava um SEGUNDO portao: o `_titulos_do_canal` decide de
    qual canal um titulo e cruzando specs com o corpus, tambem pelo titulo longo
    — media em ZERO specs deste canal, logo a similaridade contra o MESMO canal
    comparava so titulos de geracao antiga (a linha `# `), nao os cinquenta
    shorts que de fato estao no ar.

    Por isso a funcao devolve LISTA: o portao compara tudo que vai ao ar, e o
    SHORT vem primeiro porque e ele que o espectador le.
    """
    copy = sp.get("copy") or ""
    saida = []
    for padrao in (r"^##\s*TITULO SHORT\s*$\n+(.+)$",
                   r"^##\s*TITULO\s*$\n+(.+)$",
                   r"^#\s*(.+)$"):
        m = re.search(padrao, copy, re.M)
        if m:
            v = m.group(1).strip()
            if v and v not in saida:
                saida.append(v)
    return saida


def _titulos_do_corpus(raiz: str) -> list[str]:
    caminho = os.path.join(raiz, "fabrica/corpus_publicados.json")
    try:
        with open(caminho, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    t = d.get("titulos") if isinstance(d, dict) else d
    return [x for x in (t or []) if isinstance(x, str) and x.strip()]


def _titulos_do_canal(raiz: str, canal: str, corpus: set[str]) -> list[str]:
    """Titulos JA no ar deste canal, montados das specs do disco.

    O `autor.titulos_publicados` resolveria isto numa consulta, mas ele fala
    com a REST do Supabase, que devolve 402 desde 25/08 — um portao que depende
    dela nao roda exatamente nas rodadas em que mais faz falta. Entao a fonte e
    o par (specs do disco, corpus): a spec diz de qual canal o titulo e, e o
    corpus diz se ele ja foi ao ar.
    """
    fora = []
    for caminho in glob.glob(os.path.join(raiz, "fabrica/specs/*.json")):
        try:
            with open(caminho, encoding="utf-8") as f:
                outra = json.load(f)
        except (OSError, ValueError):
            continue
        # O CANAL sai do `canal.da_spec` nos DOIS lados. Ver o conserto de
        # 23/10 as 18:4x no `_gate_similaridade`.
        import canal as _canal
        if _canal.da_spec(outra) != canal:
            continue
        t = next((x for x in _titulos_do_copy(outra) if x in corpus), "")
        if t:
            fora.append(t)
    return fora


def _outra_spec_com_o_titulo(raiz: str, sp, titulo: str) -> str:
    """Qual OUTRA spec poria no ar este mesmo titulo? "" se nenhuma.

    O corpus e uma lista NUA de titulos: ele diz que o titulo esta no ar e nao
    diz de QUEM. Sem isso, cobrar "titulo no corpus" reprovaria toda spec ja
    publicada contra a propria publicacao dela — e portao que reprova sempre
    deixa de avisar, que e o mesmo argumento pelo qual o `mira.py` nao virou
    portao. Entao quem acusa e a COLISAO entre duas specs, que e local e
    verificavel.

    PONTO CEGO DECLARADO: spec NOVA que copie o titulo de uma peca ANTIGA sem
    spec no disco passa, porque nao existe segunda spec para apontar. Isso vai
    dito em vez de resolvido com criterio inventado — o caso que de fato ocorreu
    (15/10, `s051` contra `s038`) tem as DUAS specs.
    """
    meu = sp.get("pacote") or sp.get("slug") or ""
    for caminho in sorted(glob.glob(os.path.join(raiz, "fabrica/specs/*.json"))):
        try:
            with open(caminho, encoding="utf-8") as f:
                outra = json.load(f)
        except (OSError, ValueError):
            continue
        if (outra.get("pacote") or outra.get("slug") or "") == meu:
            continue
        if titulo in _titulos_do_copy(outra):
            return os.path.basename(caminho)
    return ""


def _gate_similaridade(caminho, sp):
    """O titulo ja foi ao ar? O portao que faltava ANTES do render.

    Em 05/10/2026 eu quase despachei o `nivel-do-jogo-002` como segundo pacote
    da rodada: ele passou nos dez portoes, e o titulo dele esta publicado DEZ
    vezes — cinco datas do cron de agosto, dois formatos cada, e e parte das 44
    duplicatas que o dono tem de apagar. A trava de similaridade existe, mas
    mora no `conduz.py`, isto e, DEPOIS do render. O comentario da linha 59 do
    `orquestra.py` afirmava que `prontidao.avalia` recusava similaridade alta;
    nao recusava. Um portao que a rotina manda rodar "ANTES de gastar render"
    nao olhava para a unica coisa que desperdiça o render inteiro.

    Dois cortes, e eles medem coisas diferentes:

    * contra o MESMO canal, o 0,65 da rotina (`autor.SIMILARIDADE_MAX`). E o
      numero que o `autor.py` ja usa para descartar pauta, e aqui ele vale para
      a spec pronta.
    * contra QUALQUER canal, 0,90. Estrutura de titulo se copia de proposito
      entre canais — a rotina pede que o titulo modele a estrutura do outlier —
      e com oito idiomas a razao cruzada e naturalmente baixa. Mas 0,90 nao e
      estrutura parecida: e o mesmo titulo. Republicar isso e a duplicata de
      24/08 voltando com outro nome.

    Spec cujo titulo ainda nao esta no corpus passa sem consulta nenhuma.
    """
    import autor as A

    titulo = _titulo_do_copy(sp)
    if not titulo:
        return ["nao achei o titulo na copy (nem `## TITULO` nem a linha `# `) "
                "— sem titulo nao da para afirmar que o pacote e inedito, e "
                "silencio aqui seria passe livre para a duplicata"]

    raiz = RAIZ
    corpus = _titulos_do_corpus(raiz)
    if not corpus:
        return ["corpus_publicados.json ausente ou vazio — sem base para medir "
                "similaridade; nao posso afirmar que o titulo e inedito"]

    # Os titulos que ESTA spec ja pos no ar nao servem de comparador contra ela
    # mesma: eles dariam 1,00 por identidade e o portao reprovaria toda peca
    # publicada. So saem do jogo os que NENHUMA outra spec carrega — se outra
    # carrega, a trava de identidade acima ja devolveu.
    proprios = {c for c in _titulos_do_copy(sp)
                if not _outra_spec_com_o_titulo(raiz, sp, c)}
    corpus = [x for x in corpus if x not in proprios]
    jogo = set(corpus)
    falhas = []

    for cand in _titulos_do_copy(sp):
        if cand not in jogo:
            continue
        outra = _outra_spec_com_o_titulo(raiz, sp, cand)
        if outra:
            return [f"titulo JA PUBLICADO, identico: {cand!r} — tambem esta na "
                    f"spec {outra!r}. Nao e similaridade alta, e o mesmo pacote "
                    f"indo ao ar de novo."]

    # O CANAL sai do `canal.da_spec`, nunca do `slug` CRU — MEDIDO em 23/10 as
    # 18:4x. Com o slug cru, 122 das 364 specs da frota com short recebiam
    # `do_canal` VAZIO e a conferencia abaixo, guardada por `if do_canal`,
    # simplesmente NAO RODAVA: o portao parava de comparar contra o proprio
    # canal e nao reprovava nada. Falha PERMISSIVA, a mesma classe do
    # `identidade` de 15:3x — e aqui tambem num PORTAO.
    import canal as _canal
    do_canal = _titulos_do_canal(raiz, _canal.da_spec(sp), jogo)
    if do_canal:
        passa, pior, contra = A.inedita(titulo, do_canal)
        if not passa:
            falhas.append(
                f"similaridade {pior:.2f} contra o MESMO canal (teto "
                f"{A.SIMILARIDADE_MAX}): {contra!r}")

    pior_geral, contra_geral = 0.0, ""
    for t in corpus:
        v = A.similaridade(titulo, t)
        if v > pior_geral:
            pior_geral, contra_geral = v, t
    if pior_geral >= DUPLICATA_DURA:
        falhas.append(
            f"similaridade {pior_geral:.2f} contra um titulo ja no ar (corte "
            f"duro {DUPLICATA_DURA}): {contra_geral!r}")

    return falhas


AVISOS: dict[str, list[str]] = {}


def _gate_variedade(caminho, sp):
    """O portao de conteudo INAUTENTICO. Ver `fabrica/variedade.py`.

    Guarda os avisos em `AVISOS` em vez de devolver: aviso que reprova e
    reprovacao, e o `esqueleto` nao reprova de proposito — a trava do
    experimento 33 e o motivo, e esta escrita no modulo.
    """
    import variedade

    erros, avisos = variedade.analisa(sp, RAIZ, os.path.basename(caminho))
    if avisos:
        AVISOS[os.path.basename(caminho)[:-5]] = avisos
    return erros


PORTOES = (
    ("identidade", lambda c, s: _gate_identidade(c, s)),
    ("fatos", lambda c, s: _gate_fatos(s)),
    ("copy", lambda c, s: _gate_copy(s)),
    ("narracao", lambda c, s: _gate_narracao(c, s)),
    ("idioma", lambda c, s: _gate_idioma(s)),
    ("glifos", lambda c, s: _gate_glifos(s)),
    ("ortografia", lambda c, s: _gate_ortografia(c, s)),
    ("capitulos", lambda c, s: _gate_capitulos(s)),
    ("duracao", lambda c, s: _gate_duracao(s)),
    ("layout", lambda c, s: _gate_layout(s)),
    ("similaridade", lambda c, s: _gate_similaridade(c, s)),
    ("variedade", lambda c, s: _gate_variedade(c, s)),
)


# Portoes que SO fazem sentido com longo. Numa spec de short solto eles nao
# falham: eles passam em silencio, porque nao ha capitulo para medir nem piso de
# oito minutos para cobrar. Ficam de fora da lista para que o relatorio nao diga
# "capitulos ok" sobre um pacote que nao tem capitulo — portao que aprova o que
# nao olhou ensina a confiar no que ele nao verificou.
PORTOES_SO_DO_LONGO = {"capitulos"}


def avalia(caminho, spec: dict | None = None):
    """Roda os portoes. Devolve None so quando a spec nao tem NENHUM formato.

    ATE 07/10/2026 a linha era `if not sp.get("longo"): return None`, e isso
    fazia uma spec de SHORT SOLTO desaparecer sem aviso: o `main()` pula o
    None, entao ela nao entrava em PRONTAS nem em TRAVADAS — sumia da lista.
    Era o pior desfecho possivel, porque silencio aqui tem a mesma cara de
    aprovacao. Achado ao construir o short solto.

    O `duracao` continua cobrando o teto do short com o longo vazio (medido:
    short de 77,3 s previstos e recusado), e o `capitulos` sai da lista em vez
    de aprovar em silencio.
    """
    import rascunho
    sp = rascunho.spec_de(caminho, spec)
    if caminho is None:
        raise ValueError(
            "os DOZE portoes recebem o `caminho` e dez deles o usam como NOME: "
            "o `identidade` compara o `pacote` com o nome do arquivo e o "
            "`similaridade` e o `variedade` varrem o disco com ele. Passe o "
            "caminho PRETENDIDO (que e nome, nao arquivo) junto com a `spec` do "
            "rascunho, como o `antes_do_render` faz. Afrouxar um PORTAO por "
            "conveniencia de chamada seria o avesso do trabalho (22/10, 04:4x)")
    tem_longo = bool(sp.get("longo"))
    if not tem_longo and not sp.get("short"):
        return None
    portoes = [(n, f) for n, f in PORTOES
               if tem_longo or n not in PORTOES_SO_DO_LONGO]
    return {nome: fn(caminho, sp) for nome, fn in portoes}


def main() -> int:
    alvos = sys.argv[1:] or sorted(glob.glob(os.path.join(RAIZ, "fabrica/specs/*.json")))
    prontas, travadas = [], []

    for caminho in alvos:
        r = avalia(caminho)
        if r is None:
            continue
        nome = os.path.basename(caminho)[:-5]
        falhas = {g: f for g, f in r.items() if f}
        if falhas:
            travadas.append((nome, falhas))
        else:
            prontas.append(nome)

    print(f"PRONTAS ({len(prontas)}):")
    for n in prontas:
        print("   ", n)
    print(f"\nTRAVADAS ({len(travadas)}):")
    for n, falhas in travadas:
        print(f"    {n}")
        for portao, itens in falhas.items():
            print(f"        {portao}: {len(itens)} problema(s)")
            for i in itens[:3]:
                print(f"          - {i[:150]}")
            if len(itens) > 3:
                print(f"          ... e mais {len(itens) - 3}")

    if AVISOS:
        print(f"\nAVISOS ({len(AVISOS)}) — nao reprovam:")
        for n, itens in AVISOS.items():
            print(f"    {n}")
            for i in itens:
                print(f"          ~ {i}")

    total = len(prontas) + len(travadas)
    print(f"\n-> {len(prontas)}/{total} specs disparam a frota hoje")
    # Devolvia 0 SEMPRE, inclusive com tudo travado. No runner, onde o passo
    # roda com UMA spec, isso fazia o portao ser decorativo: imprimia a falha e
    # deixava o render seguir. Com UM alvo explicito, spec travada derruba o
    # passo — que e a razao de o passo existir. Varredura do diretorio inteiro
    # (sem argumento) continua devolvendo 0: ali travada e inventario, nao
    # bloqueio, e derrubar o comando esconderia o relatorio.
    if travadas and len(sys.argv) > 1:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
