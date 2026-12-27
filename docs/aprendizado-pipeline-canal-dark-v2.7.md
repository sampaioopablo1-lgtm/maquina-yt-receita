# O que o Pipeline Canal Dark (v2.7.0 e Mac 1.3.0) ensina, e o que falta na nossa máquina

Estudado em 27/12/2026, a partir dos dois zips que o dono enviou.

**Por licença, os arquivos do produto NÃO estão neste repositório.** A licença proíbe redistribuir o produto. Abaixo estão as regras de produção que o produto aplica, escritas com palavras nossas, comparadas com o que a máquina faz hoje.

**O motor dele não roda aqui.** O núcleo vem compilado só para Windows (`.pyd`) e para Mac arm64 (`.so`). A licença vale para 1 computador e controla as máquinas ativas no servidor dela. O que atravessa para a nossa máquina são as regras, não o código.

## 1. As regras de produção dele

### Roteiro (vídeo longo)
- **Fatos com fonte antes do texto.** A IA preenche uma ficha `FATOS.md` com uma linha por fato: o fato, a fonte (link) e a data da consulta. Fato que não está na ficha não entra na narração. Depois do roteiro pronto, ela faz uma segunda leitura frase a frase contra a ficha.
- **Duração:** cerca de 10 min, estimada a ~165 palavras por minuto. Isso dá uns 1.650 palavras e cerca de 3 blocos por minuto. É uma referência e gera só aviso.
- **Bloco** = 1 cena + 8 a 40 s de fala. No máximo 2 cenas do mesmo tipo seguidas, e no mínimo 3 capítulos.
- **Esqueleto do molde "explicativo"**, o mais próximo do labtreinamento:
  1. gancho de até 15 s com o resultado concreto;
  2. promessa dos 3 a 5 passos;
  3. pedido curto de inscrição;
  4. um passo por bloco, sempre **mostrando a tela** (chat de IA, navegador, terminal) em vez de só descrever;
  5. erros comuns só depois do caminho simples;
  6. recapitulação em checklist;
  7. o que fazer agora e a tela final.
- **Esqueleto do molde "documentário":** pelo menos 70% dos blocos com foto ou clipe de banco (Pexels/Pixabay, buscados por termos em inglês), com movimento lento de câmera. A cada 3 ou 4 imagens entra um respiro com número, citação ou fato. Duas telas de texto seguidas são proibidas.
- **Regras de texto:** números por extenso na narração e em algarismos na tela; nunca travessão; aspas simples; sem promessa que o vídeo não cumpre.
- **Publicação:** título de até 60 caracteres e 2 alternativas, resumo, tags, até 3 hashtags e comentário fixado com uma pergunta. Fontes e créditos das imagens vão na descrição. Imagem de IA realista leva `sintetico: true`.

### Originalidade (o motivo central do desenho dele)
- O produto parte da mesma regra que nós: desde jul/2025 o YouTube corta a monetização de conteúdo repetitivo ou feito em série.
- Por isso ele **compara cada roteiro com os anteriores do canal e reprova acima de 30% de trechos iguais**. Ele também varia abertura, ordem e fechamento.
- **A esteira dele produz no máximo 1 vídeo novo por dia**, e o dono aprova cada um.

### Visual
- 24 tipos de cena animada: título, pergunta, lista, checklist, passos, comparar, número, barras, linha do tempo, imagem, clipe, citação, card(s), destaques, fato, código, terminal, doc, inscreva, tela final, entre outros.
- A entrada de cada item é sincronizada com a **palavra falada** (`palavra`).
- *"Câmera andando não é animação"*: com imagem, troque a cada 3 a 5 s e intercale clipes em que algo se mexe.
- 4 temas visuais: `noite` (padrão), `mistério`, `papel` e `neon`. A nossa máquina já copiou esses temas em `fabrica/temas_do_dono.py`.

### Voz
- Ordem das vozes: voz realista local (VoxCPM2, só com GPU), depois a voz online do Edge, depois o Piper local, depois a voz do sistema. **Uma voz só por vídeo:** se a online cair no meio, ele refaz os blocos já feitos com a local.
- **Verificador de pronúncia:** o faster-whisper ouve cada bloco, confere o glossário (`pronuncia.json`), palavra comida e pausa longa, tenta outra grafia e gera de novo até 4 vezes.

### Áudio, legenda e Shorts
- Volume normalizado a -14 LUFS, sem silêncio longo, legenda `.srt` do vídeo longo.
- **Os Shorts saem DO longo:** até 3 trechos de 15 a 58 s, sem misturar capítulos, com título-gancho e legenda palavra por palavra.
- 3 opções de thumbnail e uma prancha para escolher.

### Checagens que reprovam
Volume fora do alvo, silêncio longo, falha de voz, cópia de outro roteiro, termo proibido, travessão, promessa de renda, mídia quebrada, resolução errada e kit ausente.

## 2. Comparação com a nossa máquina

| Regra do Pipeline | Nossa máquina hoje | Lacuna |
|---|---|---|
| Ficha de fatos com fonte, qualquer fonte confiável | Regra 600: duas fontes **institucionais**. O proxy bloqueia os quatro hosts, e isso travou o longo com número do mundo | **alta** |
| Similaridade do **roteiro** inteiro (30%) | O portão `similaridade` compara **título** (≤0,65) | **alta** |
| 1 vídeo novo/dia, com aprovação | Pedido do dono: 7/dia/canal. Chegamos a 25 envios/janela | **alta**: é risco de "conteúdo inautêntico" |
| Shorts recortados do longo | Short solto escrito a partir de capítulo de longo antigo | média |
| 70% de blocos com imagem/clipe de banco (documentário) | Só SVG com texto: zero b-roll | **alta**: é a queixa do dono de 19/10 ("mesma dinâmica") |
| Sincronia item a item pela palavra falada | Legenda em grupos de 4 palavras; cenas não sincronizam por palavra | média |
| Verificador de pronúncia (whisper) | Não existe | média |
| Uma voz só por vídeo | edge com 3 tentativas e depois Piper, **cena a cena**: o vídeo pode misturar vozes | média |
| -14 LUFS, sem silêncio | Já medimos LUFS e silêncio no `::notice:: SOM` | ok |
| Título ≤60, comentário com pergunta, ≤3 hashtags | O portão `copy` cobre parte; o comentário fixado nunca é postado | baixa |
| Gancho ≤15 s com o resultado | Gancho ≤12 palavras (`variedade`) | ok |
| Mostrar a tela da ferramenta (molde explicativo) | Layouts `formula`, `erro` e `comparar` existem; chat, navegador e terminal não | média |

## 3. Ordem de execução proposta (menos ação humana)

1. **Religar a máquina do YouTube.** A tarefa agendada `trig_01Y6Zvws…` está **desativada desde 26/10** e não há envio desde 23/10. Não sei quem a desligou, por isso isto depende do sim do dono.
2. **Baixar o volume e subir a qualidade:** no máximo 1 longo de ~8 a 10 min por dia num canal só (`labtreinamento`, o mais perto dos 500), mais os 3 Shorts recortados dele. É a regra de originalidade do produto e ataca horas assistidas, que Shorts não somam.
3. **Portão de similaridade do roteiro:** comparar a narração com as anteriores do canal e reprovar acima de 30%. É conta local, sem rede.
4. **Ficha de fatos** com uma fonte confiável por fato, para destravar o longo. A pesquisa precisa de rede: o Composio tem busca na web.
5. **B-roll de banco grátis** (Pexels/Pixabay), escolhido pelo termo de busca de cada bloco. Depende de liberar os hosts no proxy, que é uma tela do dono, e de uma chave de API grátis, criada por ele.
6. Uma voz só por vídeo e verificador de pronúncia (`faster-whisper` roda no runner).

## 4. O que nada disso resolve
Em 19/10 a frota tinha 68 / 22 / 9 inscritos e ganhava menos de 1 inscrito/dia somando os três canais. A meta de monetizar até jan/2027 exige ~12 inscritos/dia num canal só. Qualidade e originalidade tiram a máquina do risco de desmonetização e melhoram a retenção. **Elas não fazem o salto de ordem de grandeza em 5 semanas.** Só distribuição (tráfego pago, decisão de dinheiro do dono) ou um vídeo que viralize fazem isso.
