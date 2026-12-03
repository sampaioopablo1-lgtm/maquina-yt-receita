-- 03/12/2026 — Funil de custo da captação: grátis primeiro, GeckoAPI por último.
--
-- Pedido do usuário: "combinar com uso futuro do GeckoAPI, e assim gastar bem
-- menos crédito". Medido na sessão de 03/12, para galpões em SJC, Jacareí,
-- Caçapava e Taubaté:
--   * chavesnamao.com.br — listagem e página do anúncio abrem por HTTP direto,
--     sem bloqueio: 1.004 anúncios + 1.004 detalhes (telefone, PF/PJ) com
--     ZERO crédito. Na GeckoAPI isso teria custado ~34 créditos;
--   * glue-api da Grupo Zap (zap/vivareal) — abre por HTTP direto e traz
--     telefone, CRECI e contractType (OWNER/REAL_ESTATE), mas dá 429 da
--     Cloudflare sob volume. Quando der 429, a função cai para a GeckoAPI;
--   * olx.com.br — bloqueia HTTP direto (Cloudflare 403). Pelo ScrapingAnt
--     (plano gratuito: 10.000 créditos/mês, 1 requisição por vez) a listagem
--     com `?f=p` devolve SÓ anúncio de particular. Telefone só aparece quando
--     o dono escreve no texto; sem ele, a página do anúncio vai para a
--     GeckoAPI (PDP, 1 crédito por imóvel) — e só ela.
--
-- O que esta migração faz:
--   1. `captacao_varredura.olx_caminho` — o trecho de URL da OLX por cidade
--      (a OLX não deriva o caminho do nome: "jacarei" sob a sub-região
--      vale-do-paraiba cai na busca do Brasil inteiro, medido). Cursor da OLX
--      sem caminho fica desligado em vez de varrer o país;
--   2. cursores olx.com.br para as cidades já ativas, ligados só onde o
--      caminho foi medido (SJC e Jacareí);
--   3. o classificador passa a respeitar o SINAL DIRETO do portal quando
--      existe (`dados->>'sinal_particular'`): OLX `professionalAd=false`,
--      Zap `contractType=OWNER`, Chaves na Mão `type=PF` → particular; o
--      contrário → empresa. O sinal do portal vale mais que o regex de nome
--      (que dava 43% de "particular" com CRECI vazio, ver README).
--
-- NÃO entra aqui: a chave do ScrapingAnt. Ela vai em
-- `integracao_credenciais` (chave = 'scrapingant_api_key') pelo SQL Editor,
-- como a da GeckoAPI — nunca em arquivo versionado.

alter table public.captacao_varredura
  add column if not exists olx_caminho text;

insert into public.captacao_varredura (cidade, uf, business_type, target, ativa, proxima_pagina, paginas_lidas)
select distinct cidade, uf, business_type, 'olx.com.br', false, 1, 0
from public.captacao_varredura
where target = 'zapimoveis.com.br' and ativa
on conflict (cidade, uf, business_type, target) do nothing;

update public.captacao_varredura
set olx_caminho = case
      when lower(unaccent_safe) = 'sao jose dos campos' then 'vale-do-paraiba-e-litoral-norte/sao-jose-dos-campos'
      when lower(unaccent_safe) = 'jacarei' then 'vale-do-paraiba-e-litoral-norte/jacarei'
    end
from (select id as vid, translate(cidade, 'áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ', 'aaaaeeioooucAAAAEEIOOOUC') as unaccent_safe
      from public.captacao_varredura where target = 'olx.com.br') t
where captacao_varredura.id = t.vid;

update public.captacao_varredura
set ativa = (olx_caminho is not null)
where target = 'olx.com.br';

create or replace function public.fn_captacao_classificar()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v jsonb;
  re_empresa text := '(?i)(ltda|s/?a\.?$|eireli|\yme\y|\ymei\y|\yepp\y|im[oó]v[eé]|imobili|corretor|corretag|'
                  || 'consultor|assessor|administrador|construtor|construç|incorporad|empreendim|urbanism|'
                  || 'loteador|realty|broker|invest|neg[oó]cio|patrim|holding|participa|\yspe\y|'
                  || 're/?max|century|coelho da fonseca|\ylopes\y|bossa|keller|engel|'
                  || 'imobili[aá]ria|\ygrupo\y|\ycia\y|& cia|assoc|servi[çc]os|solu[çc][oõ]es|'
                  || 'engenharia|arquitet|\yhome\y|\yhomes\y|\yhouse\y|\yprime\y|\yelite\y|\yvip\y|'
                  || '\ymaster\y|\yplan\y|\yplanej\y|\yventures?\y|\ycorp\y|\ygroup\y)';
  re_fone_falso text := '^\d{2}(\d)\1{7,}$';
begin
  update public.captacao_prospects p set
    perfil = case
      when p.telefone is null or p.telefone ~ re_fone_falso then 'descartar'
      when p.tem_creci then 'empresa'
      when p.dados->>'sinal_particular' = 'false' then 'empresa'
      when coalesce(p.anunciante,'') ~ re_empresa then 'empresa'
      when p.dados->>'sinal_particular' = 'true' then 'particular'
      when array_length(regexp_split_to_array(btrim(coalesce(p.anunciante,'')), '\s+'), 1) >= 2 then 'particular'
      else 'indefinido'
    end,
    motivo_perfil = case
      when p.telefone is null or p.telefone ~ re_fone_falso then 'telefone ausente ou genérico'
      when p.tem_creci then 'CRECI informado no anúncio'
      when p.dados->>'sinal_particular' = 'false' then 'portal marca o anunciante como profissional'
      when coalesce(p.anunciante,'') ~ re_empresa then 'nome com marca de empresa'
      when p.dados->>'sinal_particular' = 'true' then 'portal marca o anunciante como particular'
      when array_length(regexp_split_to_array(btrim(coalesce(p.anunciante,'')), '\s+'), 1) >= 2 then 'nome de pessoa, sem CRECI'
      else 'nome de uma palavra — não dá pra afirmar'
    end;

  select jsonb_build_object(
    'particular', count(*) filter (where perfil='particular'),
    'empresa', count(*) filter (where perfil='empresa'),
    'indefinido', count(*) filter (where perfil='indefinido'),
    'descartar', count(*) filter (where perfil='descartar')) into v
  from public.captacao_prospects;
  return v;
end;
$$;

revoke all on function public.fn_captacao_classificar() from public, anon;
