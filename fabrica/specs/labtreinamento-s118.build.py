# -*- coding: utf-8 -*-
import json, os, sys
sys.path.insert(0, 'fabrica')
import temas_do_dono as TD
import guardas_do_construtor as GC
import layouts_do_short as LS

PAC = "labtreinamento-s118"
CANAL = "labtreinamento"
SOND = set(LS.desenham())

short = [
 {"layout": "titulo", "kicker": "Pressão não é só volume", "sub": "é quem manda no ritmo",
  "nar": "A pressão não é só a quantidade de trabalho."},
 {"layout": "item", "kicker": "É o controle do ritmo", "sub": "o quanto você decide",
  "nar": "É também quanto você manda no seu ritmo."},
 {"layout": "lista", "kicker": "Onde ela aparece", "itens": ["Cada minuto medido", "Pausa com justificativa", "Hora extra virando regra"],
  "nar": "Minuto medido e pausa que pede justificativa."},
 {"layout": "barras", "kicker": "Menos controle, mais desgaste",
  "barras": [{"rot": "Controle do ritmo", "v": 30}, {"rot": "Desgaste", "v": 90}],
  "nar": "Menos controle no ritmo, mais desgaste."},
 {"layout": "titulo", "kicker": "Não é fraqueza", "sub": "é o desenho do trabalho",
  "nar": "Não é falta de força, é o desenho do trabalho."},
 {"layout": "item", "kicker": "Anote a situação", "sub": "o fato e de onde veio",
  "nar": "Anote o fato, de onde soube e a data."},
 {"layout": "cta", "kicker": "LabTreinamento", "sub": "inscreva-se",
  "nar": "Segue pra entender a pressão sem se culpar."},
]

for i, c in enumerate(short):
    assert c["layout"] in SOND, (i, c["layout"], "FORA do conjunto SONDADO")

sp = {
 "slug": PAC, "pacote": PAC, "idioma": "pt-BR",
 "voz": "pt-BR-ThalitaMultilingualNeural",
 "trilha": "Inspired", "longo_existente": "StQNFMdpGdk", "longo": [],
 "thumb": {"l1": "Pressão é", "l2": "controle"},
 "paleta": TD.paleta_do_canal(CANAL),
 "short": short,
}
AQUI = os.path.dirname(os.path.abspath(__file__))
cp = os.path.join(AQUI, "copy_s118.md")
if os.path.exists(cp):
    sp["copy"] = open(cp, encoding="utf-8").read()
GC.exige(sp)
dest = sys.argv[1] if len(sys.argv) > 1 else "fabrica/specs/%s.json" % PAC
json.dump(sp, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok", dest, "cenas", len(short), "media chars",
      round(sum(len(c["nar"]) for c in short) / float(len(short)), 2))
for c in short: print("  %2d %s" % (len(c["nar"]), c["nar"]))
