# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, 'fabrica')
import temas_do_dono as TD
import guardas_do_construtor as GC
import layouts_do_short as LS

PAC = "labtreinamento-s119"
CANAL = "labtreinamento"
SOND = set(LS.desenham())

short = [
 {"layout": "titulo", "kicker": "Quem erra fica sozinho?", "sub": "o teste do apoio",
  "nar": "Onde você trabalha, quem erra fica sozinho?"},
 {"layout": "item", "kicker": "Uma pergunta só", "sub": "mede o apoio da chefia",
  "nar": "Esse é o teste mais simples de apoio."},
 {"layout": "barras", "kicker": "Duas respostas possíveis",
  "barras": [{"rot": "O time resolve", "v": 100}, {"rot": "Fica sozinho", "v": 100}],
  "nar": "Ou o time resolve, ou alguém carrega sozinho."},
 {"layout": "lista", "kicker": "Onde olhar", "itens": ["O último erro", "Quem ajudou", "Quem ficou com ele"],
  "nar": "Lembre do último erro e de quem ficou com ele."},
 {"layout": "titulo", "kicker": "Isso é risco", "sub": "não é o seu temperamento",
  "nar": "Falta de apoio é risco, não é temperamento."},
 {"layout": "item", "kicker": "Vira linha no inventário", "sub": "com situação e fonte",
  "nar": "Ela entra no inventário como situação."},
 {"layout": "cta", "kicker": "LabTreinamento", "sub": "inscreva-se",
  "nar": "Segue pra mais sobre pressão no trabalho."},
]

for i, c in enumerate(short):
    assert c["layout"] in SOND, (i, c["layout"], "FORA do conjunto SONDADO")

sp = {
 "slug": PAC, "pacote": PAC, "idioma": "pt-BR",
 "voz": "pt-BR-ThalitaMultilingualNeural",
 "trilha": "Inspired", "longo_existente": "StQNFMdpGdk", "longo": [],
 "thumb": {"l1": "Quem erra", "l2": "fica sozinho?"},
 "paleta": TD.paleta_do_canal(CANAL),
 "short": short,
}
AQUI = os.path.dirname(os.path.abspath(__file__))
cp = os.path.join(AQUI, "copy_s119.md")
if os.path.exists(cp):
    sp["copy"] = open(cp, encoding="utf-8").read()
GC.exige(sp)
dest = sys.argv[1] if len(sys.argv) > 1 else "fabrica/specs/%s.json" % PAC
json.dump(sp, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok", dest, "cenas", len(short), "media chars",
      round(sum(len(c["nar"]) for c in short) / float(len(short)), 2))
for c in short: print("  %2d %s" % (len(c["nar"]), c["nar"]))
