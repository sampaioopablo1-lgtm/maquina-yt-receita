import { createClient } from "npm:@supabase/supabase-js@2";

// Repõe o estoque de prospects de captação consultando a GeckoAPI, e só quando
// precisa. Custo medido: 1 crédito por página de 30 anúncios.
//
// v3 — pesquisa em vários portais, em paralelo (pedido do usuário em 13/08:
// "Precisa ser pesquisa assíncrona, em todos os portais"). Cada cidade/
// operação agora tem um cursor por PORTAL em `captacao_varredura` (coluna
// `target`), e os cursores da rodada são disparados em ondas concorrentes
// (Promise.all) em vez de um por vez — antes era um for-await sequencial.
//
// Portais cobertos e por quê:
//   zapimoveis.com.br  — advertiser.phoneNumbers/license na própria listagem.
//   vivareal.com.br    — mesmo parser da Grupo Zap (glue-api), mesmo shape.
//   chavesnamao.com.br — advertiser.phones.{cellphone,landline} e, melhor
//                         que os outros dois, advertiser.type ("PJ"/"PF"):
//                         sinal direto de pessoa física, sem depender só do
//                         regex de nome.
//   olx.com.br          — DENTRO desde 03/12/2026, mas NÃO pela GeckoAPI na
//                         listagem: ver "funil de custo" abaixo.
//
// v4 — FUNIL DE CUSTO (03/12/2026, pedido do usuário: "combinar com uso futuro
// do GeckoAPI, e assim gastar bem menos crédito"). Cada cursor tenta, nesta
// ordem, e só desce um degrau quando o de cima FALHA:
//   1. GRÁTIS — HTTP direto ao portal:
//        chavesnamao.com.br: listagem + página do anúncio abrem sem bloqueio
//          (medido: 1.004 anúncios + 1.004 detalhes com zero crédito);
//        zapimoveis/vivareal: glue-api direta, mesmo dado da GeckoAPI, mas dá
//          429 da Cloudflare sob volume — aí desce para a GeckoAPI.
//   2. SCRAPINGANT (plano gratuito, 10.000 créditos/mês, 1 req. por vez) —
//        só OLX, que bloqueia HTTP direto. `?f=p` na listagem devolve SÓ
//        particular; a página do anúncio dá o nome e, às vezes, o telefone
//        escrito no texto.
//   3. GECKOAPI — último caso: listagem dos portais quando o degrau 1 falhou,
//        e página (PDP) da OLX só para particular SEM telefone no texto, com
//        teto `maxGeckoPdp` por execução.
// O retorno separa os três custos (`custo.gratis`, `custo.scrapingant`,
// `custo.gecko`) para a economia ser medida, não suposta.

// businessType vai sempre minúsculo ("sale"/"rent") — a validação da
// GeckoAPI rejeita "RENTAL" com 400; "SALE" maiúsculo passa por coincidência,
// "rent" exige minúsculo exato.
//
// Economia, na ordem em que age:
//   1. se o estoque de particulares já cobre o alvo, devolve sem gastar nada;
//   2. cada cidade+portal tem cursor próprio, então nunca relemos a mesma página;
//   3. dispara em ondas de `concorrencia` cursores e reavalia o estoque entre
//      ondas — pára assim que atinge o alvo, em vez de gastar créditos à toa;
//   4. tudo o que chega é gravado — uma chamada alimenta várias rodadas.

const BASE = "https://api.geckoapi.com.br";

type Cursor = {
  id: number; cidade: string; uf: string; business_type: string; target: string;
  proxima_pagina: number; paginas_lidas: number; olx_caminho: string | null;
};

type Linha = Record<string, unknown> & { anuncio_id: string | null; telefone: string | null };
type Pagina = { linhas: Linha[]; proxima: number; total: number | null };
type Custo = { gratis: number; scrapingant: number; gecko: number };
type Ctx = {
  admin: any; geckoKey: string | null; antKey: string | null;
  custo: Custo; geckoPdpRestante: number; prazo: number;
};

const texto = (v: unknown): string | null => {
  const s = String(v ?? "").trim();
  return s ? s : null;
};

const numero = (v: unknown): number | null => {
  const n = Number(Array.isArray(v) ? v[0] : v);
  return Number.isFinite(n) && n > 0 ? n : null;
};

// Normalizar em dígitos evita o mesmo proprietário entrar duas vezes na fila.
const fone = (v: unknown): string | null => {
  const d = String(v ?? "").replace(/\D/g, "");
  if (d.length < 10 || d.length > 13) return null;
  return d.startsWith("55") && d.length > 11 ? d.slice(2) : d;
};

// zapimoveis e vivareal usam o mesmo parser (glue-api da Grupo Zap):
// advertiser.{name,license,phoneNumbers,whatsAppNumber}, address.{city,
// neighborhood,street}, attributes.{usableAreas,bedrooms,parkingSpaces},
// prices tanto como objeto {mainValue} (zap) quanto array [{value}] (vivareal).
function extrairGrupoZap(itens: any[], target: string, cidadeFallback: string) {
  return itens.map((it) => {
    const ad = it?.advertiser ?? {};
    const end = it?.address ?? {};
    const creci = texto(ad.license);
    const preco = numero(it?.prices?.mainValue) ??
      numero(Array.isArray(it?.prices) ? it.prices[0]?.value : null);
    const businessRaw = String(it?.business ?? it?.businessType ??
      (Array.isArray(it?.prices) ? it.prices[0]?.businessType : "") ?? "").toUpperCase();
    return {
      fonte: target,
      anuncio_id: texto(it?.id),
      url: texto(it?.url),
      titulo: texto(it?.title)?.slice(0, 180) ?? null,
      tipo: texto(it?.listingType ?? it?.business),
      tipo_operacao: businessRaw.startsWith("RENT") ? "rent" : "sale",
      cidade: texto(end?.city) ?? cidadeFallback,
      bairro: texto(end?.neighborhood),
      endereco: texto(end?.street),
      preco,
      area: numero(it?.attributes?.usableAreas),
      quartos: numero(it?.attributes?.bedrooms),
      vagas: numero(it?.attributes?.parkingSpaces),
      anunciante: texto(ad.name),
      telefone: fone((ad.phoneNumbers ?? [])[0]) ?? fone(ad.whatsAppNumber),
      whatsapp: fone(ad.whatsAppNumber),
      tem_creci: creci !== null,
      creci,
      dados: { advertiser: ad, extraido_em: undefined },
    };
  }).filter((l) => l.anuncio_id !== null && l.telefone !== null);
}

// chavesnamao.com.br: advertiser.phones.{cellphone,landline}, advertiser.type
// ("PJ"/"PF" — guardado em dados pra um futuro ajuste do classificador),
// prices.rawPrice, counts.{bedrooms,garages}.count, area.total.
function extrairChavesNaMao(itens: any[], cidadeFallback: string) {
  return itens.map((it) => {
    const ad = it?.advertiser ?? {};
    const end = it?.address ?? {};
    const fones = ad?.phones ?? {};
    const creci = texto(ad.creci);
    const businessRaw = String(it?.businessType ?? it?.transaction ?? "").toUpperCase();
    return {
      fonte: "chavesnamao.com.br",
      anuncio_id: texto(it?.id),
      url: texto(it?.url),
      titulo: texto(it?.title)?.slice(0, 180) ?? null,
      tipo: texto(it?.transaction),
      tipo_operacao: businessRaw.startsWith("RENT") ? "rent" : "sale",
      cidade: texto(end?.city) ?? cidadeFallback,
      bairro: texto(end?.neighborhood),
      endereco: texto(end?.street),
      preco: numero(it?.prices?.rawPrice),
      area: numero(it?.area?.total),
      quartos: numero(it?.counts?.bedrooms?.count),
      vagas: numero(it?.counts?.garages?.count),
      anunciante: texto(ad.name),
      telefone: fone(fones.cellphone) ?? fone(fones.landline),
      whatsapp: fone(fones.cellphone),
      tem_creci: creci !== null,
      creci,
      dados: { advertiser_type: texto(ad.type) },
    };
  }).filter((l) => l.anuncio_id !== null && l.telefone !== null);
}

function extrair(target: string, itens: any[], cidadeFallback: string) {
  if (target === "chavesnamao.com.br") return extrairChavesNaMao(itens, cidadeFallback);
  return extrairGrupoZap(itens, target, cidadeFallback);
}

function businessTypeParaApi(bt: string): string {
  const t = String(bt ?? "").trim().toLowerCase();
  return t.startsWith("rent") || t === "aluguel" || t === "locação" ? "rent" : "sale";
}

// ---------------------------------------------------------------- utilidades

const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36";
const UF_NOME: Record<string, string> = { SP: "São Paulo", RJ: "Rio de Janeiro", MG: "Minas Gerais", PR: "Paraná" };

const semAcento = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "");
const slug = (s: string) => semAcento(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const ehAluguel = (bt: string) => businessTypeParaApi(bt) === "rent";
const mesmaCidade = (a: unknown, b: string) => slug(String(a ?? "")) === slug(b);

// Telefone escrito no texto do anúncio ("12 99615-6050", "12 991 11 14 06").
// Exige DDD + 8/9 dígitos e descarta sequência repetida — é o mesmo critério
// de `re_fone_falso` do classificador, aplicado antes de gastar crédito.
function foneNoTexto(t: string): string | null {
  for (const m of t.matchAll(/\(?\b(\d{2})\)?[\s.-]*(9?[\s.-]*\d(?:[\s.-]*\d){7})\b/g)) {
    const d = fone(m[1] + m[2]);
    if (d && !/^\d{2}(\d)\1{7,}$/.test(d)) return d;
  }
  return null;
}

async function getTexto(url: string, headers: Record<string, string> = {}, ms = 25000) {
  const res = await fetch(url, { headers: { "User-Agent": UA, "Accept-Language": "pt-BR", ...headers },
    signal: AbortSignal.timeout(ms) });
  return { status: res.status, texto: res.ok ? await res.text() : "" };
}

async function emLotes<T, R>(itens: T[], n: number, f: (x: T) => Promise<R>): Promise<R[]> {
  const out: R[] = [];
  for (let i = 0; i < itens.length; i += n) out.push(...await Promise.all(itens.slice(i, i + n).map(f)));
  return out;
}

// Não gastar crédito duas vezes com o mesmo anúncio: quem já está em
// captacao_prospects não vai de novo para a página do anúncio.
async function jaConhecidos(admin: any, fonte: string, ids: string[]): Promise<Set<string>> {
  if (ids.length === 0) return new Set();
  const { data } = await admin.from("captacao_prospects").select("anuncio_id")
    .eq("fonte", fonte).in("anuncio_id", ids);
  return new Set((data ?? []).map((r: any) => String(r.anuncio_id)));
}

// ------------------------------------------------- degrau 1: grátis, direto

// Chaves na Mão: a listagem embute um `listingPreview` por anúncio (sem
// telefone); o anunciante (`publisher`, com PF/PJ e telefones) vem da página
// do anúncio — que também abre sem bloqueio.
async function chavesNaMaoGratis(ctx: Ctx, c: Cursor): Promise<Pagina | null> {
  const base = `https://www.chavesnamao.com.br/${ehAluguel(c.business_type) ? "imoveis-para-alugar" : "imoveis-a-venda"}/${slug(c.uf)}-${slug(c.cidade)}/`;
  const { status, texto: html } = await getTexto(base + (c.proxima_pagina > 1 ? `?pg=${c.proxima_pagina}` : ""));
  if (status !== 200 || !html) return null;
  ctx.custo.gratis++;
  const u = html.replaceAll('\\"', '"');
  const total = Number((u.match(/"offerCount":\s*(\d+)/) ?? [])[1] ?? 0) || null;
  const previews = new Map<string, any>();
  for (const m of u.matchAll(/"listingPreview":(\{.*?\}),"singleProperty"/g)) {
    try { const p = JSON.parse(m[1]); previews.set(String(p.id), p); } catch (_e) { /* card quebrado */ }
  }
  if (previews.size === 0) return { linhas: [], proxima: c.proxima_pagina, total: 0 };
  const novos = [...previews.values()];
  const conhecidos = await jaConhecidos(ctx.admin, "chavesnamao.com.br", novos.map((p) => String(p.id)));
  const detalhes = await emLotes(novos.filter((p) => !conhecidos.has(String(p.id))), 6, async (p) => {
    try {
      const r = await getTexto("https://www.chavesnamao.com.br" + p.url);
      if (r.status !== 200) return null;
      ctx.custo.gratis++;
      const s = r.texto.replaceAll('\\"', '"');
      const k = s.indexOf(`"url":"${p.url}","prices"`);
      if (k < 0) return null;
      const blk = s.slice(Math.max(0, k - 6000), k);
      const pub = blk.slice(blk.lastIndexOf('"publisher"'));
      const g = (re: RegExp, t = pub) => (t.match(re) ?? [])[1] ?? null;
      const tipo = g(/"type":"([^"]*)"/);
      const creci = g(/"creci":"([^"]+)"/);
      const cel = fone(g(/"cellphone":\{"number":"([^"]*)"/));
      const fixo = fone(g(/"landline":\{"number":"([^"]*)"/));
      return {
        fonte: "chavesnamao.com.br", anuncio_id: String(p.id), url: "https://www.chavesnamao.com.br" + p.url,
        titulo: texto(p.title)?.slice(0, 180) ?? null, tipo: texto(p.transaction),
        tipo_operacao: ehAluguel(c.business_type) ? "rent" : "sale",
        cidade: c.cidade, bairro: texto(String(p.location ?? "").split(",")[0]),
        endereco: texto(p.street), preco: numero(p.price), area: numero(p.area),
        quartos: numero(p.bedrooms), vagas: numero(p.garages),
        anunciante: texto(g(/"name":"([^"]*)"/)), telefone: cel ?? fixo, whatsapp: cel,
        tem_creci: creci !== null && creci !== "null", creci: creci === "null" ? null : creci,
        dados: { advertiser_type: tipo, sinal_particular: tipo === "PF" ? true : tipo === "PJ" ? false : null, via: "direto" },
      } as Linha;
    } catch (_e) { return null; }
  });
  return { linhas: detalhes.filter((l): l is Linha => l !== null && l.anuncio_id !== null),
           proxima: c.proxima_pagina + 1, total };
}

// Grupo Zap (zapimoveis/vivareal): a glue-api pública — o mesmo dado que a
// GeckoAPI revende — com telefone, CRECI e contractType ("OWNER" = dono).
// 24 por página; offset acima de ~1.300 devolve 404. 429 = Cloudflare
// limitou: devolve null e o cursor desce para a GeckoAPI.
async function grupoZapGratis(ctx: Ctx, c: Cursor): Promise<Pagina | null> {
  const zap = c.target === "zapimoveis.com.br";
  const host = zap ? "glue-api.zapimoveis.com.br" : "glue-api.vivareal.com";
  const dominio = zap ? ".zapimoveis.com.br" : ".vivareal.com.br";
  const site = zap ? "https://www.zapimoveis.com.br" : "https://www.vivareal.com.br";
  const from = (c.proxima_pagina - 1) * 24;
  if (from > 1300) return { linhas: [], proxima: c.proxima_pagina, total: 0 };
  const q = new URLSearchParams({
    business: ehAluguel(c.business_type) ? "RENTAL" : "SALE", addressCity: c.cidade,
    addressState: UF_NOME[c.uf] ?? c.uf, size: "24", from: String(from),
    categoryPage: "RESULT", listingType: "USED",
  });
  const { status, texto: t } = await getTexto(`https://${host}/v2/listings?${q}`,
    { "x-domain": dominio, Origin: site, Referer: site + "/" });
  if (status === 404) return { linhas: [], proxima: c.proxima_pagina, total: 0 };
  if (status !== 200 || !t) return null;
  ctx.custo.gratis++;
  const j = JSON.parse(t);
  const itens: any[] = j?.search?.result?.listings ?? [];
  const linhas = itens.map((x) => {
    const li = x?.listing ?? {}, a = li.address ?? {}, ac = x?.account ?? {}, pi = (li.pricingInfos ?? [])[0] ?? {};
    const tel = fone(ac?.phones?.mobile) ?? fone(ac?.phones?.primary);
    const creci = texto(ac.licenseNumber);
    return {
      fonte: c.target, anuncio_id: texto(li.id), url: x?.link?.href ? site + x.link.href : null,
      titulo: texto(x?.link?.name)?.slice(0, 180) ?? null, tipo: texto((li.unitTypes ?? [])[0]),
      tipo_operacao: ehAluguel(c.business_type) ? "rent" : "sale",
      cidade: texto(a.city) ?? c.cidade, bairro: texto(a.neighborhood),
      endereco: texto([a.street, a.streetNumber].filter(Boolean).join(" ")),
      preco: numero(pi.price), area: numero(li.usableAreas), quartos: numero(li.bedrooms),
      vagas: numero(li.parkingSpaces), anunciante: texto(ac.name), telefone: tel, whatsapp: fone(ac?.phones?.mobile),
      tem_creci: creci !== null, creci,
      dados: { contract_type: li.contractType ?? null,
               sinal_particular: li.contractType === "OWNER" ? true : li.contractType === "REAL_ESTATE" ? false : null,
               via: "direto" },
    } as Linha;
  }).filter((l) => l.anuncio_id !== null);
  const total = Number(j?.search?.totalCount ?? 0) || null;
  return { linhas, proxima: c.proxima_pagina + 1, total };
}

// ---------------------------------------- degrau 2: ScrapingAnt (só OLX)

async function scrapingAnt(ctx: Ctx, url: string): Promise<string | null> {
  if (!ctx.antKey) return null;
  const q = new URLSearchParams({ url, browser: "false" });
  // Plano gratuito aceita 1 requisição simultânea: as chamadas aqui são
  // sempre sequenciais, de propósito.
  const res = await fetch(`https://api.scrapingant.com/v2/general?${q}`,
    { headers: { "x-api-key": ctx.antKey }, signal: AbortSignal.timeout(60000) });
  if (!res.ok) return null;
  ctx.custo.scrapingant++;
  return await res.text();
}

// Cada card da OLX é um objeto `{"subject":...}` dentro do payload do Next;
// decodifica um a um porque o payload inteiro vem com aspas escapadas em
// níveis diferentes e um JSON.parse único quebra (medido).
function anunciosOlx(html: string): any[] {
  const u = html.replaceAll('\\\\"', "″").replaceAll('\\"', '"');
  const out: any[] = [];
  for (const m of u.matchAll(/\{"subject":/g)) {
    const s = u.slice(m.index!, m.index! + 8000);
    const lid = (s.match(/"listId":(\d+)/) ?? [])[1];
    if (!lid) continue;
    const g = (re: RegExp) => (s.match(re) ?? [])[1] ?? null;
    out.push({
      listId: lid, subject: g(/"subject":"(.*?)","/), url: g(/"url":"(https:\/\/[^"]+)"/),
      price: g(/"priceValue":"([^"]*)"/), profissional: /"professionalAd":true/.test(s.slice(0, 600)),
      cidade: g(/"municipality":"([^"]*)"/), bairro: g(/"neighbourhood":"([^"]*)"/),
      size: g(/"name":"size","value":"([^"]*)"/), vagas: g(/"name":"garage_spaces","value":"([^"]*)"/),
      quartos: g(/"name":"rooms","value":"([^"]*)"/),
    });
  }
  return out;
}

// ------------------------------------------- degrau 3: GeckoAPI (último)

async function geckoPlp(ctx: Ctx, c: Cursor): Promise<Pagina | { erro: string; pararTudo: boolean }> {
  if (!ctx.geckoKey) return { erro: "sem credencial geckoapi", pararTudo: false };
  const res = await fetch(`${BASE}/v1/extract`, {
    method: "POST",
    headers: { "X-API-Key": ctx.geckoKey, "Content-Type": "application/json" },
    body: JSON.stringify({
      target: c.target, type: "plp",
      city: c.cidade, state: c.uf, businessType: businessTypeParaApi(c.business_type),
      page: c.proxima_pagina,
    }),
    signal: AbortSignal.timeout(120000),
  });
  if (!res.ok) return { erro: `gecko HTTP ${res.status}`, pararTudo: res.status === 402 || res.status === 429 };
  ctx.custo.gecko++;
  const json = await res.json();
  const d = json?.data ?? {};
  const itens: any[] = Array.isArray(d.items) ? d.items : [];
  const linhas = extrair(c.target, itens, c.cidade).map((l) => ({ ...l, dados: { ...(l.dados as any), via: "gecko" } }));
  return { linhas, proxima: Number(d.nextPage ?? c.proxima_pagina + 1), total: Number(d.totalResults ?? 0) || null };
}

// PDP da OLX pela GeckoAPI. ATENÇÃO: o formato da resposta da PDP não foi
// medido nesta sessão (a credencial não foi lida) — por isso a leitura do
// telefone tenta os campos dos outros parsers e, se não achar nenhum, devolve
// null SEM quebrar. Medir na primeira execução real e ajustar aqui.
async function geckoPdpTelefone(ctx: Ctx, url: string): Promise<{ telefone: string | null; nome: string | null }> {
  if (!ctx.geckoKey || ctx.geckoPdpRestante <= 0) return { telefone: null, nome: null };
  ctx.geckoPdpRestante--;
  try {
    const res = await fetch(`${BASE}/v1/extract`, {
      method: "POST",
      headers: { "X-API-Key": ctx.geckoKey, "Content-Type": "application/json" },
      body: JSON.stringify({ target: "olx.com.br", type: "pdp", url }),
      signal: AbortSignal.timeout(60000),
    });
    if (!res.ok) return { telefone: null, nome: null };
    ctx.custo.gecko++;
    const d = (await res.json())?.data ?? {};
    const ad = d.advertiser ?? d.seller ?? d.user ?? {};
    const telefone = fone((ad.phoneNumbers ?? [])[0]) ?? fone(ad.phone) ?? fone(ad.whatsAppNumber) ??
      fone(ad?.phones?.cellphone) ?? fone(d.phone);
    return { telefone, nome: texto(ad.name) };
  } catch (_e) { return { telefone: null, nome: null }; }
}

// OLX: listagem com `?f=p` (só particular) pelo ScrapingAnt; para cada
// anúncio NOVO, a página dele pelo ScrapingAnt (nome do dono + telefone se
// estiver escrito no texto); sem telefone, a PDP vai para a GeckoAPI dentro
// do teto. Anúncio sem telefone ao fim também é gravado (o classificador o
// descarta), para nunca pagar a mesma página duas vezes.
async function olx(ctx: Ctx, c: Cursor): Promise<Pagina | { erro: string; pararTudo: boolean }> {
  if (!c.olx_caminho) return { erro: "cursor olx sem olx_caminho", pararTudo: false };
  if (!ctx.antKey) return { erro: "sem credencial scrapingant", pararTudo: false };
  const cat = ehAluguel(c.business_type) ? "aluguel" : "venda";
  const url = `https://www.olx.com.br/imoveis/${cat}/estado-${slug(c.uf)}/${c.olx_caminho}?f=p` +
    (c.proxima_pagina > 1 ? `&o=${c.proxima_pagina}` : "");
  const html = await scrapingAnt(ctx, url);
  if (!html) return { erro: "scrapingant falhou na listagem", pararTudo: false };
  const total = Number((html.replaceAll('\\"', '"').match(/"totalOfAds":(\d+)/) ?? [])[1] ?? 0) || null;
  // A OLX completa a página com cidades vizinhas: filtra pela cidade do cursor.
  const ads = anunciosOlx(html).filter((a) => !a.profissional && mesmaCidade(a.cidade, c.cidade));
  const conhecidos = await jaConhecidos(ctx.admin, "olx.com.br", ads.map((a) => a.listId));
  const linhas: Linha[] = [];
  for (const a of ads) {
    if (conhecidos.has(a.listId) || !a.url) continue;
    if (Date.now() > ctx.prazo) break;
    let nome: string | null = null, telefone: string | null = null, descricao = "";
    const pdp = await scrapingAnt(ctx, a.url);
    if (pdp) {
      descricao = (pdp.match(/name="description" content="([^"]*)"/) ?? [])[1] ?? "";
      telefone = foneNoTexto(descricao);
      const u = pdp.replaceAll('\\"', '"');
      nome = texto((u.match(/"sellerName":"([^"]+)"/) ?? u.match(/"user":\{[^}]*?"name":"([^"]+)"/) ?? [])[1]);
    }
    let via = "scrapingant";
    if (!telefone) {
      const g = await geckoPdpTelefone(ctx, a.url);
      if (g.telefone) { telefone = g.telefone; via = "gecko-pdp"; }
      nome = nome ?? g.nome;
    }
    linhas.push({
      fonte: "olx.com.br", anuncio_id: a.listId, url: a.url, titulo: texto(a.subject)?.slice(0, 180) ?? null,
      tipo: cat, tipo_operacao: cat === "aluguel" ? "rent" : "sale",
      cidade: texto(a.cidade) ?? c.cidade, bairro: texto(a.bairro), endereco: null,
      preco: numero(String(a.price ?? "").replace(/\D/g, "")), area: numero(String(a.size ?? "").replace(/\D/g, "")),
      quartos: numero(a.quartos), vagas: numero(String(a.vagas ?? "").replace(/\D/g, "")),
      anunciante: nome, telefone, whatsapp: telefone, tem_creci: false, creci: null,
      dados: { sinal_particular: true, via, descricao: descricao.slice(0, 500) },
    });
  }
  return { linhas, proxima: c.proxima_pagina + 1, total };
}

// --------------------------------------------------------------- o cursor

async function processarCursor(ctx: Ctx, c: Cursor) {
  let pagina: Pagina | { erro: string; pararTudo: boolean } | null = null;
  let degrau = "gratis";
  if (c.target === "olx.com.br") {
    pagina = await olx(ctx, c); degrau = "scrapingant";
  } else {
    try {
      pagina = c.target === "chavesnamao.com.br" ? await chavesNaMaoGratis(ctx, c) : await grupoZapGratis(ctx, c);
    } catch (_e) { pagina = null; }
    if (pagina === null) { pagina = await geckoPlp(ctx, c); degrau = "gecko"; }
  }
  if ("erro" in pagina) return { c, ok: false, erro: pagina.erro, pararTudo: pagina.pararTudo, degrau };

  let gravados = 0;
  if (pagina.linhas.length > 0) {
    const { error } = await ctx.admin.from("captacao_prospects")
      .upsert(pagina.linhas, { onConflict: "fonte,anuncio_id", ignoreDuplicates: true });
    if (error) return { c, ok: false, erro: `gravar: ${error.message}`, pararTudo: false, degrau };
    gravados = pagina.linhas.filter((l) => l.telefone !== null).length;
  }

  await ctx.admin.from("captacao_varredura").update({
    proxima_pagina: pagina.proxima,
    paginas_lidas: c.paginas_lidas + 1,
    total_resultados: pagina.total,
    ultima_coleta: new Date().toISOString(),
  }).eq("id", c.id);

  return { c, ok: true, gravados, degrau };
}

Deno.serve(async (req) => {
  const admin = createClient(
    Deno.env.get("SUPABASE_URL")!,
    Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
  );

  let alvo = 30;          // particulares desejados em estoque
  let maxPaginas = 8;      // cursores lidos por execução
  let concorrencia = 4;    // cursores disparados em paralelo por onda
  let maxGeckoPdp = 5;     // teto de PDPs da OLX pagas na GeckoAPI por execução
  let tempoMaxMs = 110000; // margem contra o limite de parede da Edge Function
  try {
    const b = await req.json();
    const a = Number(b?.alvo); if (Number.isFinite(a) && a > 0) alvo = Math.min(5000, Math.floor(a));
    const m = Number(b?.maxPaginas); if (Number.isFinite(m) && m > 0) maxPaginas = Math.min(40, Math.floor(m));
    const cc = Number(b?.concorrencia); if (Number.isFinite(cc) && cc > 0) concorrencia = Math.min(8, Math.floor(cc));
    const gp = Number(b?.maxGeckoPdp); if (Number.isFinite(gp) && gp >= 0) maxGeckoPdp = Math.min(50, Math.floor(gp));
    const tm = Number(b?.tempoMaxMs); if (Number.isFinite(tm) && tm > 10000) tempoMaxMs = Math.min(380000, Math.floor(tm));
  } catch (_e) { /* padrões */ }

  const { data: creds } = await admin.from("integracao_credenciais")
    .select("chave, valor").in("chave", ["geckoapi_api_key", "scrapingant_api_key"]);
  const cred = (k: string) => (creds ?? []).find((r: any) => r.chave === k)?.valor ?? null;
  const ctx: Ctx = {
    admin, geckoKey: cred("geckoapi_api_key"), antKey: cred("scrapingant_api_key"),
    custo: { gratis: 0, scrapingant: 0, gecko: 0 }, geckoPdpRestante: maxGeckoPdp,
    prazo: Date.now() + tempoMaxMs,
  };

  const { data: est0 } = await admin.rpc("fn_captacao_estoque");
  if (Number((est0 as any)?.particulares ?? 0) >= alvo) {
    return Response.json({ ok: true, creditos: 0, custo: ctx.custo, motivo: "estoque suficiente", estoque: est0 });
  }

  const { data: cursores } = await admin.from("captacao_varredura")
    .select("id, cidade, uf, business_type, target, proxima_pagina, paginas_lidas, olx_caminho")
    .eq("ativa", true)
    .order("paginas_lidas", { ascending: true })
    .order("cidade", { ascending: true })
    .limit(maxPaginas);

  const fila = (cursores ?? []) as Cursor[];
  if (fila.length === 0) {
    return Response.json({ ok: false, motivo: "nenhuma cidade ativa na varredura" }, { status: 500 });
  }

  let gravados = 0, erros = 0, ondas = 0;
  const falhas: string[] = [];
  const porCidade: Record<string, number> = {};
  const porPortal: Record<string, number> = {};
  const porDegrau: Record<string, number> = {};
  let pararTudo = false;

  // OLX vai em fila própria e sequencial (ScrapingAnt gratuito = 1 por vez);
  // os demais portais seguem em ondas concorrentes como antes.
  const olxFila = fila.filter((c) => c.target === "olx.com.br");
  const resto = fila.filter((c) => c.target !== "olx.com.br");
  const lotes: Cursor[][] = [];
  for (let i = 0; i < resto.length; i += concorrencia) lotes.push(resto.slice(i, i + concorrencia));
  for (const c of olxFila) lotes.push([c]);

  for (const onda of lotes) {
    if (pararTudo || Date.now() > ctx.prazo) break;
    ondas++;
    const resultados = await Promise.all(onda.map((c) => processarCursor(ctx, c)));
    for (const r of resultados) {
      porDegrau[r.degrau] = (porDegrau[r.degrau] ?? 0) + 1;
      if (!r.ok) {
        erros++;
        falhas.push(`${r.c.target} ${r.c.cidade} p${r.c.proxima_pagina} [${r.degrau}]: ${r.erro}`);
        if (r.pararTudo) pararTudo = true;
        continue;
      }
      gravados += r.gravados ?? 0;
      porCidade[r.c.cidade] = (porCidade[r.c.cidade] ?? 0) + (r.gravados ?? 0);
      porPortal[r.c.target] = (porPortal[r.c.target] ?? 0) + (r.gravados ?? 0);
    }
    await admin.rpc("fn_captacao_classificar");
    const { data: estAtual } = await admin.rpc("fn_captacao_estoque");
    if (Number((estAtual as any)?.particulares ?? 0) >= alvo) break;
  }

  await admin.rpc("fn_captacao_classificar");
  const { data: estFinal } = await admin.rpc("fn_captacao_estoque");

  return Response.json({
    ok: erros === 0,
    creditos: ctx.custo.gecko,          // compatível com quem já lia "creditos" (= GeckoAPI)
    custo: ctx.custo, por_degrau: porDegrau,
    gravados, erros, ondas, falhas: falhas.slice(0, 10),
    por_cidade: porCidade, por_portal: porPortal, estoque: estFinal,
  });
});
