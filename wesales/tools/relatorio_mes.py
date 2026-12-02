#!/usr/bin/env python3
"""Relatório comercial do mês: ligações, oportunidades por etapa e funil.

Pedido do dono em 02/12/2026 (relatório de novembro). Lê a conta pela API pública
(GHL_PIT) e imprime SÓ AGREGADOS — o repositório é público, então nenhum nome,
telefone ou e-mail de lead sai no log. Usuários da equipe aparecem pelo userId; o
nome vem do `equipe.json` quando existe.

    python relatorio_mes.py 2026-11

Saída: um `::notice::` por bloco (a rodada lê pelas anotações do job) e o JSON
completo em `relatorio_mes.json`.

O que cada número significa:
  * ligações: mensagens TYPE_CALL com data no mês, por direção e por usuário;
    "conectou" = chamada completada com 20 s ou mais (o mesmo critério do
    `analises_semanais.py`).
  * oportunidades por etapa: retrato de HOJE, todas as oportunidades de cada
    pipeline por etapa atual e status. A API não guarda o histórico de etapa, logo
    "quantas estavam na etapa X em 30/11" não é medível aqui.
  * coorte do mês: oportunidades CRIADAS no mês, por etapa atual e status.
  * ganhas/perdidas no mês: pela data da última mudança de status.
  * funil por marco: contatos que entraram no mês, cumulativo até o marco mais
    longe que cada um alcançou (mesma regra do `analises_semanais.py`).
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import sys

from campos_bant import ghl, LOC

# A sub-conta dos robôs (campos_bant.LOC) foi desativada em nov/2026; o relatório aceita
# outra pelo ambiente, sem mexer na constante que os robôs usam.
LOC = (os.environ.get("GHL_LOCATION") or "").strip() or LOC
from analises_semanais import F, ETAPAS, TESTE, num

BRT = dt.timezone(dt.timedelta(hours=-3))


def janela(mes: str):
    a, m = (int(x) for x in mes.split("-"))
    ini = dt.datetime(a, m, 1, tzinfo=BRT)
    fim = dt.datetime(a + (m == 12), m % 12 + 1, 1, tzinfo=BRT)
    return ini, fim


def quando(s):
    if not s:
        return None
    if isinstance(s, (int, float)):
        return dt.datetime.fromtimestamp(s / 1000, tz=dt.timezone.utc)
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def nomes_equipe():
    aqui = os.path.dirname(os.path.abspath(__file__))
    try:
        e = json.load(open(os.path.join(aqui, "..", "equipe.json"), encoding="utf-8"))
    except OSError:
        return {}
    out = {}
    for grupo in ("sdrs", "closers"):
        for p in e.get(grupo) or []:
            if p.get("userId"):
                out[p["userId"]] = p["nome"]
    return out


def pipelines():
    st, r = ghl("GET", "/opportunities/pipelines?locationId=%s" % LOC)
    return r.get("pipelines") or []


def oportunidades():
    out, vistos, pagina = [], set(), 1
    while pagina < 200:
        st, r = ghl("GET", "/opportunities/search?location_id=%s&status=all&limit=100&page=%d" % (LOC, pagina))
        lote = r.get("opportunities") or []
        novos = [o for o in lote if o["id"] not in vistos]
        for o in novos:
            vistos.add(o["id"])
        out += novos
        if len(lote) < 100 or not novos:
            return out
        pagina += 1
    return out


def ligacoes(ini, fim):
    convs, cur = {}, None
    for _ in range(100):
        q = "/conversations/search?locationId=%s&limit=100&sort=desc&sortBy=last_message_date" % LOC
        if cur:
            q += "&startAfterDate=%s" % cur
        st, r = ghl("GET", q)
        cs = r.get("conversations") or []
        novas = [x for x in cs if x["id"] not in convs]
        for x in novas:
            convs[x["id"]] = x
        if len(cs) < 100 or not novas or (cs[-1].get("lastMessageDate") or 0) / 1000 < ini.timestamp():
            break
        cur = cs[-1]["lastMessageDate"]
    chamadas = []
    for x in convs.values():
        if (x.get("lastMessageDate") or 0) / 1000 < ini.timestamp():
            continue
        ultimo = None
        for _ in range(30):
            q = "/conversations/%s/messages?limit=100" % x["id"]
            if ultimo:
                q += "&lastMessageId=%s" % ultimo
            st, m = ghl("GET", q)
            bloco = m.get("messages") or {}
            msgs = bloco.get("messages") or []
            antigo = False
            for msg in msgs:
                d = quando(msg.get("dateAdded"))
                if d and d < ini:
                    antigo = True
                if msg.get("messageType") != "TYPE_CALL" or not d or not (ini <= d < fim):
                    continue
                call = (msg.get("meta") or {}).get("call") or {}
                chamadas.append({
                    "data": d.astimezone(BRT),
                    "direcao": msg.get("direction") or "?",
                    "status": call.get("status") or "?",
                    "duracao": call.get("duration") or 0,
                    "usuario": msg.get("userId") or "sem usuario",
                })
            if antigo or not bloco.get("nextPage") or not msgs:
                break
            ultimo = bloco.get("lastMessageId") or msgs[-1].get("id")
    return chamadas


def bloco_ligacoes(ch, equipe):
    conectou = lambda c: c["status"] == "completed" and c["duracao"] >= 20
    out = {"total": len(ch), "por_direcao": collections.Counter(c["direcao"] for c in ch),
           "por_status": collections.Counter(c["status"] for c in ch),
           "conectadas_20s": sum(conectou(c) for c in ch),
           "minutos_falados": round(sum(c["duracao"] for c in ch if c["status"] == "completed") / 60, 1)}
    sai = [c for c in ch if c["direcao"] == "outbound"]
    out["saida_total"] = len(sai)
    out["saida_conectadas_20s"] = sum(conectou(c) for c in sai)
    out["taxa_conexao_saida"] = round(out["saida_conectadas_20s"] / len(sai), 3) if sai else None
    dur = sorted(c["duracao"] for c in ch if conectou(c))
    out["duracao_mediana_conectadas_s"] = dur[len(dur) // 2] if dur else None
    por_u = collections.defaultdict(lambda: collections.Counter())
    for c in ch:
        u = equipe.get(c["usuario"], c["usuario"])
        por_u[u]["ligacoes"] += 1
        por_u[u]["saida"] += c["direcao"] == "outbound"
        por_u[u]["conectadas_20s"] += conectou(c)
        por_u[u]["segundos"] += c["duracao"] if c["status"] == "completed" else 0
    out["por_usuario"] = {k: dict(v) for k, v in por_u.items()}
    sem = collections.Counter(c["data"].isocalendar()[1] for c in ch)
    out["por_semana_iso"] = {str(k): v for k, v in sorted(sem.items())}
    hora = collections.defaultdict(lambda: [0, 0])
    for c in sai:
        hora[c["data"].hour][0] += 1
        hora[c["data"].hour][1] += conectou(c)
    out["saida_por_hora"] = {str(h): {"ligacoes": a, "conectadas": b} for h, (a, b) in sorted(hora.items())}
    out["por_direcao"] = dict(out["por_direcao"]); out["por_status"] = dict(out["por_status"])
    return out


def bloco_oportunidades(pls, ops, ini, fim, equipe):
    etapa_nome = {}
    ordem = {}
    for p in pls:
        for i, s in enumerate(sorted(p.get("stages") or [], key=lambda s: s.get("position", 0))):
            etapa_nome[s["id"]] = s["name"]
            ordem[s["id"]] = (p["name"], i)
    out = {}
    for p in pls:
        nome = p["name"]
        do_p = [o for o in ops if o.get("pipelineId") == p["id"]]
        cria = [o for o in do_p if (lambda d: d and ini <= d < fim)(quando(o.get("createdAt")))]
        etapas = []
        for s in sorted(p.get("stages") or [], key=lambda s: s.get("position", 0)):
            hoje = [o for o in do_p if o.get("pipelineStageId") == s["id"]]
            coorte = [o for o in cria if o.get("pipelineStageId") == s["id"]]
            etapas.append({
                "etapa": s["name"],
                "hoje_total": len(hoje),
                "hoje_por_status": dict(collections.Counter(o.get("status") for o in hoje)),
                "hoje_valor": round(sum(num(o.get("monetaryValue")) for o in hoje), 2),
                "criadas_no_mes": len(coorte),
                "criadas_no_mes_por_status": dict(collections.Counter(o.get("status") for o in coorte)),
            })
        mudou = [o for o in do_p if (lambda d: d and ini <= d < fim)(quando(o.get("lastStatusChangeAt")))]
        ganhas = [o for o in mudou if o.get("status") == "won"]
        perdidas = [o for o in mudou if o.get("status") == "lost"]
        out[nome] = {
            "total_hoje": len(do_p),
            "criadas_no_mes": len(cria),
            "criadas_no_mes_por_status": dict(collections.Counter(o.get("status") for o in cria)),
            "etapas": etapas,
            "ganhas_no_mes": len(ganhas),
            "valor_ganho_no_mes": round(sum(num(o.get("monetaryValue")) for o in ganhas), 2),
            "perdidas_no_mes": len(perdidas),
            "abandonadas_no_mes": sum(o.get("status") == "abandoned" for o in mudou),
            "perdidas_por_motivo_id": dict(collections.Counter(o.get("lostReasonId") or "sem motivo" for o in perdidas)),
            "criadas_no_mes_por_responsavel": dict(collections.Counter(
                equipe.get(o.get("assignedTo"), o.get("assignedTo") or "sem responsavel") for o in cria)),
            "criadas_no_mes_por_origem": dict(collections.Counter(
                (o.get("source") or "sem origem")[:40] for o in cria).most_common(10)),
        }
    return out


def contatos_do_mes(ini, fim):
    out, depois = [], None
    while True:
        corpo = {"locationId": LOC, "pageLimit": 100,
                 "filters": [{"field": "dateAdded", "operator": "range",
                              "value": {"gte": ini.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                        "lte": fim.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}}]}
        if depois:
            corpo["searchAfter"] = depois
        st, r = ghl("POST", "/contacts/search", corpo)
        lote = r.get("contacts") or []
        out += lote
        if len(lote) < 100 or not lote[-1].get("searchAfter"):
            break
        depois = lote[-1]["searchAfter"]
    return [c for c in out if (lambda d: d and ini <= d < fim)(quando(c.get("dateAdded")))
            and not any(t in (c.get("contactName") or c.get("firstName") or "").lower() for t in TESTE)]


def bloco_funil(cs, ops):
    won = {o.get("contactId") for o in ops if o.get("status") == "won"}
    funil = collections.Counter()
    for c in cs:
        v = {f["id"]: f.get("value") for f in c.get("customFields", [])}
        qualif = bool(v.get(F["budget"])) and bool(v.get(F["decisor"]))
        tentado = (num(v.get(F["total_lig"])) + num(v.get(F["tel"])) + num(v.get(F["wa"]))) > 0
        conectou = bool(v.get(F["conectado"])) or num(v.get(F["conexoes"])) > 0
        marcos = [True, tentado, conectou, qualif, bool(v.get(F["agendado"])), bool(v.get(F["compareceu"])), c["id"] in won]
        nivel = max(i for i, m in enumerate(marcos) if m)
        for i, nome in enumerate(ETAPAS):
            funil[nome] += i <= nivel
    return {"contatos_no_mes": len(cs), "etapas": [{"marco": e, "contatos": funil[e]} for e in ETAPAS]}


def main():
    mes = sys.argv[1] if len(sys.argv) > 1 else (dt.datetime.now(BRT).replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
    ini, fim = janela(mes)
    equipe = nomes_equipe()
    try:
        pls = pipelines()
        ops = oportunidades()
    except BaseException as e:
        print("::error title=OPORTUNIDADES::%s: %s" % (type(e).__name__, str(e)[:400]))
        pls, ops = [], []
    rel = {"mes": mes, "inicio": ini.isoformat(), "fim": fim.isoformat(),
           "gerado_em": dt.datetime.now(BRT).isoformat(timespec="seconds"),
           "oportunidades_lidas": len(ops)}
    blocos = {"oportunidades": lambda: bloco_oportunidades(pls, ops, ini, fim, equipe),
              "ligacoes": lambda: bloco_ligacoes(ligacoes(ini, fim), equipe),
              "funil_por_marco": lambda: bloco_funil(contatos_do_mes(ini, fim), ops)}
    for nome, f in blocos.items():
        try:
            rel[nome] = f()
        except BaseException as e:   # SystemExit do ghl() inclusive: um bloco nao derruba os outros
            rel[nome] = {"erro": "%s: %s" % (type(e).__name__, str(e)[:400])}
            print("::error title=BLOCO %s::%s" % (nome, rel[nome]["erro"]))
    with open("relatorio_mes.json", "w", encoding="utf-8") as f:
        json.dump(rel, f, ensure_ascii=False, indent=1)
    print("::notice title=LIGACOES %s::%s" % (mes, json.dumps(rel["ligacoes"], ensure_ascii=False)))
    print("::notice title=FUNIL %s::%s" % (mes, json.dumps(rel["funil_por_marco"], ensure_ascii=False)))
    for nome, p in (rel["oportunidades"].items() if "erro" not in rel["oportunidades"] else []):
        print("::notice title=PIPELINE %s::%s" % (nome[:60], json.dumps(p, ensure_ascii=False)))
    print("::notice title=META %s::%s" % (mes, json.dumps({k: rel[k] for k in ("gerado_em", "oportunidades_lidas")})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
