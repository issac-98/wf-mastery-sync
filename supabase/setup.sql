-- =====================================================================
-- 워프레임 도우미: 커뮤니티 (빌드 · 질문·답변 · 공략·팁 · 버그 신고) + 댓글 + 추천 + 관리자 + 내 체크 저장 + 휴대폰(월드·커뮤니티) + 글 수정 기록 + 동반자·아크 빌드 + 닉네임 로그인 + 나눔 게시판 + 관리자 지정·이름 태그 + 건의함·자유게시판 + 휴대폰 알림(웹 푸시) + 같이 쓰는 빌드 + 대댓글 + 컬렉션 통계(모두 보기) + 관리자 사람 목록에 친구 통계 사람 + 버그 신고 해결 표시     [설정 v22]
-- Supabase → SQL Editor → New query → 이 파일 내용을 전부 붙여 넣기 → Run
-- 여러 번 실행해도 괜찮습니다. 예전(v1) 빌드·댓글·추천이 있으면 새 표로 옮겨 줍니다.
--
-- 구조
--  · 읽기: 누구나 (비밀 열은 못 읽음)
--  · 쓰기·지우기: 아래 wf_ 함수로만. 비밀값으로 '내 글'을 확인
--      - 처음엔 PC마다 무작위 비밀값 (이 PC 전용)
--      - [여러 PC에서 쓰기]를 하면 워프레임 계정 + 커뮤니티 비밀번호로 만든 비밀값으로 바뀌고,
--        그 PC에서 쓴 글·댓글·추천·관리자 권한이 함께 옮겨짐 (wf_link_account). 다른 PC에서도 같은 비밀번호면 같은 사람
--      - 워프레임 계정 하나에 비밀번호는 하나 (wf_accounts). 다른 비밀번호는 거절. 잊어버리면 관리자만 초기화
--  · 최고 관리자(v14): 프로그램에서 다른 사람을 관리자로 지정·해제. 관리자는 이름 옆 태그를 붙일 수 있음 (wf_tags)
--  · 관리자: wf_admins 에 등록된 사람은 아무 글·댓글이나 지우고, 공지로 고정하고, 남의 글도 고칠 수 있음 (v10, 기록이 남음)
--    (등록은 프로그램 메뉴 → 커뮤니티 관리자 등록 에서 나오는 한 줄을 이 SQL Editor 에서 실행)
-- =====================================================================

-- ---------------------------------------------------------------- 표
create table if not exists public.wf_admins (
  author_key  text primary key,
  created_at  timestamptz not null default now()
);
-- v14: 최고 관리자(owner) = 관리자를 지정·해제할 수 있는 사람. 처음엔 지금까지의 관리자(SQL로 등록한 사람)가 최고 관리자
alter table public.wf_admins add column if not exists owner boolean not null default false;
do $$ begin
  if not exists (select 1 from public.wf_admins where owner) then
    update public.wf_admins set owner = true;
  end if;
end $$;

-- v14: 이름 옆 태그 (관리자가 붙임). author_id = 글·댓글의 author_id 와 같은 값 (열쇠 앞 16글자)
create table if not exists public.wf_tags (
  author_key  text primary key,
  author_id   text not null,
  tag         text not null,
  color       text not null default 'blue',
  updated_at  timestamptz not null default now()
);

create table if not exists public.posts (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  board         text not null,                    -- build / qna / tips / bug / give(나눔, v11) / idea(건의함, v15) / free(자유, v15)
  author        text not null,                    -- 워프레임 닉네임
  author_mr     integer not null default 0,       -- 마스터리 랭크
  author_id     text not null,                    -- 공개용 짧은 ID
  author_key    text not null,                    -- 비밀값의 해시 (읽기 금지)
  is_admin      boolean not null default false,   -- 관리자가 쓴 글
  title         text not null,
  body          text not null default '',
  item_key      text not null default '',         -- 관련 워프레임·무기 (영문 소문자)
  item_name     text not null default '',
  slot          text not null default '',         -- warframe / primary / secondary / melee (+ v11: companion / companion_weapon / archwing / archweapon / archmelee)
  mods          jsonb not null default '[]'::jsonb,
  arcanes       jsonb not null default '[]'::jsonb,
  shards        jsonb not null default '[]'::jsonb,
  forma         integer not null default 0,
  link          text not null default '',
  likes         integer not null default 0,
  comment_count integer not null default 0,
  pinned        boolean not null default false,   -- 공지 고정
  solved        boolean not null default false    -- 질문 해결됨
);
create index if not exists posts_board_idx on public.posts (board, pinned desc, created_at desc);
create index if not exists posts_created_idx on public.posts (pinned desc, created_at desc);
create index if not exists posts_item_idx on public.posts (item_key, created_at desc);
create index if not exists posts_author_idx on public.posts (author_key, created_at desc);

create table if not exists public.post_comments (
  id          uuid primary key default gen_random_uuid(),
  post_id     uuid not null references public.posts (id) on delete cascade,
  created_at  timestamptz not null default now(),
  author      text not null,
  author_mr   integer not null default 0,
  author_id   text not null,
  author_key  text not null,
  is_admin    boolean not null default false,
  body        text not null,
  accepted    boolean not null default false      -- 질문에서 채택된 답
);
alter table public.post_comments add column if not exists parent_id uuid references public.post_comments (id) on delete set null;  -- v18 답글
create index if not exists post_comments_post_idx on public.post_comments (post_id, created_at);
create index if not exists post_comments_author_idx on public.post_comments (author_key, created_at desc);

create table if not exists public.post_likes (
  post_id     uuid not null references public.posts (id) on delete cascade,
  voter_id    text not null,
  voter_key   text not null,
  created_at  timestamptz not null default now(),
  primary key (post_id, voter_key)
);
create index if not exists post_likes_voter_idx on public.post_likes (voter_id);

-- 글에 붙인 이미지 (게임 화면 캡처 등). 프로그램이 줄여서(JPEG) base64 로 올린다. 글을 지우면 같이 지워짐
create table if not exists public.post_images (
  id          uuid primary key default gen_random_uuid(),
  post_id     uuid not null references public.posts (id) on delete cascade,
  idx         integer not null default 0,
  created_at  timestamptz not null default now(),
  mime        text not null default 'image/jpeg',
  data        text not null
);
create index if not exists post_images_post_idx on public.post_images (post_id, idx);
alter table public.posts add column if not exists image_count integer not null default 0;

-- 글에 붙인 파일 (버그 신고: 화면 읽기 기록·오류 기록 등 글자 파일). 글을 지우면 같이 지워짐
create table if not exists public.post_files (
  id          uuid primary key default gen_random_uuid(),
  post_id     uuid not null references public.posts (id) on delete cascade,
  idx         integer not null default 0,
  created_at  timestamptz not null default now(),
  name        text not null,
  mime        text not null default 'text/plain',
  data        text not null
);
create index if not exists post_files_post_idx on public.post_files (post_id, idx);
alter table public.posts add column if not exists file_count integer not null default 0;

-- 글 수정 기록 (v10): 누가·언제·어느 부분을 바꿨는지. 글을 고치면 posts 의 트리거가 알아서 남긴다 (예전 프로그램이 고쳐도)
--  changes = [{"f": "title"|"body"|"mods"|"arcanes"|"shards"|"forma"|"link"|"images", "op": "add"|"mod"|"del"}]
--  by_admin = 관리자가 남의 글을 고침 (글쓴이에게 알림)
create table if not exists public.post_edits (
  id          bigint generated always as identity primary key,
  post_id     uuid not null references public.posts (id) on delete cascade,
  created_at  timestamptz not null default now(),
  editor      text not null default '',     -- 고친 사람 워프레임 닉네임
  editor_mr   integer not null default 0,
  editor_id   text not null default '',     -- 공개용 짧은 ID (author_id 와 같은 방식)
  by_admin    boolean not null default false,
  changes     jsonb not null default '[]'::jsonb
);
create index if not exists post_edits_post_idx on public.post_edits (post_id, created_at);

-- 워프레임 계정마다 비밀번호 하나. 계정 번호는 저장하지 않고 프로그램이 만든 해시만. 비밀번호를 잊으면 관리자가 초기화
create table if not exists public.wf_accounts (
  account_hash  text primary key,          -- sha256('wf-mastery-sync/account/v1/' + 계정 번호)
  owner_key     text,                      -- 지금 비밀번호의 열쇠 (null = 관리자가 초기화함 → 다음에 정하는 비밀번호로)
  prev_key      text,                      -- 초기화 전 열쇠 (새 비밀번호를 정하면 그쪽 글·체크를 옮겨 옴)
  name          text not null default '',  -- 워프레임 닉네임 (관리자 화면에 보여 줄 이름)
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
alter table public.wf_accounts add column if not exists fail_count integer not null default 0;  -- 휴대폰 로그인 틀린 횟수
alter table public.wf_accounts add column if not exists fail_at timestamptz;
-- v12: 휴대폰 '게임 닉네임 + 비밀번호' 로그인. 닉네임으로 계정 번호(열쇠를 만드는 재료)를 찾는다.
--      계정 번호는 공개 프로필 주소에도 쓰이는 값이고, 비밀번호 없이는 열쇠를 못 만든다 (틀리면 wf_check_login 잠금 그대로)
alter table public.wf_accounts add column if not exists account_id text;  -- 24자리 계정 번호 (본인이 등록)
alter table public.wf_accounts add column if not exists login_name text;  -- 소문자 닉네임 (한 계정만)
create unique index if not exists wf_accounts_login_name_idx on public.wf_accounts (login_name) where login_name is not null;

-- 월드 상태 (휴대폰용): 켜져 있는 PC 중 아무나 받은 최신 월드(균열·중재·출격…)를 올려 두면 휴대폰이 읽는다. 한 줄만
create table if not exists public.world_cache (
  id          integer primary key default 1 check (id = 1),
  fetched_at  bigint not null default 0,    -- 워프레임 서버에서 받은 시각 (ms)
  updated_at  timestamptz not null default now(),
  data        jsonb not null default '{}'::jsonb
);

-- 내 체크 저장 (보유·헬민스·40랭크 체크, 숙제). '여러 PC에서 쓰기'(계정 + 비밀번호) 열쇠로만 읽고 쓴다. 남은 못 읽음
create table if not exists public.user_data (
  owner_key   text primary key,
  rev         integer not null default 0,
  updated_at  timestamptz not null default now(),
  data        jsonb not null default '{}'::jsonb
);

-- ---------------------------------------------------------------- 예전(v1) 빌드 옮기기 (딱 한 번만)
create table if not exists public.wf_meta (
  k text primary key,
  v text not null default ''
);
alter table public.wf_meta enable row level security;
revoke all on public.wf_meta from anon, authenticated;

do $$
begin
  if to_regclass('public.builds') is not null
     and not exists (select 1 from public.wf_meta where k = 'migrated_v1') then
    insert into public.posts (id, created_at, updated_at, board, author, author_mr, author_id, author_key, title, body,
                              item_key, item_name, slot, mods, arcanes, shards, forma, link, likes, comment_count)
    select id, created_at, updated_at, 'build', author, 0, author_id, author_key, title, description,
           item_key, item_name, slot, mods, arcanes, shards, forma, link, likes, comment_count
    from public.builds
    on conflict (id) do nothing;
    if to_regclass('public.build_comments') is not null then
      insert into public.post_comments (id, post_id, created_at, author, author_id, author_key, body)
      select c.id, c.build_id, c.created_at, c.author, c.author_id, c.author_key, c.body
      from public.build_comments c join public.posts p on p.id = c.build_id
      on conflict (id) do nothing;
    end if;
    if to_regclass('public.build_likes') is not null then
      insert into public.post_likes (post_id, voter_id, voter_key, created_at)
      select l.build_id, l.voter_id, l.voter_key, l.created_at
      from public.build_likes l join public.posts p on p.id = l.build_id
      on conflict do nothing;
    end if;
    insert into public.wf_meta (k, v) values ('migrated_v1', now()::text);
  end if;
end $$;

-- 예전 함수는 지운다 (예전 표는 기록으로 남겨 둠, 프로그램은 새 표만 씀)
drop function if exists public.wf_create_build(text, text, text, text, text, text, text, jsonb, jsonb, jsonb, integer, text);
drop function if exists public.wf_update_build(uuid, text, text, text, text, jsonb, jsonb, jsonb, integer, text);
drop function if exists public.wf_delete_build(uuid, text);
drop function if exists public.wf_add_comment(uuid, text, text, text);
drop function if exists public.wf_delete_comment(uuid, text);
drop function if exists public.wf_toggle_like(uuid, text);
drop function if exists public._wf_check_build(text, text, text, text, text, jsonb, jsonb, jsonb, integer, text);
do $$
begin
  if to_regclass('public.builds') is not null then
    revoke all on public.builds, public.build_comments, public.build_likes from anon, authenticated;
  end if;
end $$;

-- ---------------------------------------------------------------- 읽기 권한 (비밀 열 제외)
alter table public.wf_admins enable row level security;
alter table public.posts enable row level security;
alter table public.post_comments enable row level security;
alter table public.post_likes enable row level security;
alter table public.post_images enable row level security;
alter table public.post_files enable row level security;
alter table public.post_edits enable row level security;
alter table public.user_data enable row level security;  -- 정책 없음 = 직접은 아무도 못 읽음 (아래 함수로만)
alter table public.wf_accounts enable row level security;
alter table public.world_cache enable row level security;
alter table public.wf_tags enable row level security;
drop policy if exists wf_read on public.wf_tags;
create policy wf_read on public.wf_tags for select to anon, authenticated using (true);

drop policy if exists wf_read on public.posts;
create policy wf_read on public.posts for select to anon, authenticated using (true);
drop policy if exists wf_read on public.post_comments;
create policy wf_read on public.post_comments for select to anon, authenticated using (true);
drop policy if exists wf_read on public.post_likes;
create policy wf_read on public.post_likes for select to anon, authenticated using (true);
drop policy if exists wf_read on public.post_images;
create policy wf_read on public.post_images for select to anon, authenticated using (true);
drop policy if exists wf_read on public.post_files;
create policy wf_read on public.post_files for select to anon, authenticated using (true);
drop policy if exists wf_read on public.post_edits;
create policy wf_read on public.post_edits for select to anon, authenticated using (true);

revoke all on public.wf_admins, public.posts, public.post_comments, public.post_likes, public.post_images, public.post_files,
  public.post_edits, public.user_data, public.wf_accounts, public.world_cache, public.wf_tags from anon, authenticated;
grant select (author_id, tag, color) on public.wf_tags to anon, authenticated;
grant select (id, post_id, created_at, editor, editor_mr, editor_id, by_admin, changes) on public.post_edits to anon, authenticated;
grant select (id, created_at, updated_at, board, author, author_mr, author_id, is_admin, title, body, item_key, item_name,
              slot, mods, arcanes, shards, forma, link, likes, comment_count, pinned, solved, image_count, file_count)
  on public.posts to anon, authenticated;
grant select (id, post_id, idx, created_at, mime, data) on public.post_images to anon, authenticated;
grant select (id, post_id, idx, created_at, name, mime, data) on public.post_files to anon, authenticated;
grant select (id, post_id, created_at, author, author_mr, author_id, is_admin, body, accepted, parent_id)
  on public.post_comments to anon, authenticated;
grant select (post_id, voter_id) on public.post_likes to anon, authenticated;

-- ---------------------------------------------------------------- 도우미 함수 (밖에서 못 부름)
create or replace function public._wf_key(p_secret text) returns text
language sql immutable set search_path = '' as $$
  select encode(pg_catalog.sha256(pg_catalog.convert_to(p_secret, 'UTF8')), 'hex')
$$;

create or replace function public._wf_is_admin(p_key text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.wf_admins a where a.author_key = p_key)
$$;

drop function if exists public._wf_check_user(text, text);
create or replace function public._wf_check_user(p_secret text, p_author text, p_mr integer default 0) returns void
language plpgsql set search_path = '' as $$
begin
  if p_secret is null or length(p_secret) < 32 or length(p_secret) > 128 then
    raise exception '프로그램 정보가 올바르지 않습니다' using errcode = 'P0001';
  end if;
  if p_author is not null and (length(btrim(p_author)) < 1 or length(btrim(p_author)) > 40) then
    raise exception '워프레임 닉네임이 올바르지 않습니다' using errcode = 'P0001';
  end if;
  if coalesce(p_mr, 0) not between 0 and 99 then
    raise exception '마스터리 랭크가 올바르지 않습니다' using errcode = 'P0001';
  end if;
end $$;

create or replace function public._wf_check_post(
  p_board text, p_item_key text, p_item_name text, p_slot text, p_title text, p_body text,
  p_mods jsonb, p_arcanes jsonb, p_shards jsonb, p_forma integer, p_link text) returns void
language plpgsql set search_path = '' as $$
begin
  if p_board is null or p_board not in ('build', 'qna', 'tips', 'bug', 'give', 'idea', 'free') then  -- v11: give = 나눔, v15: idea = 건의함, free = 자유
    raise exception '알 수 없는 게시판입니다' using errcode = 'P0001';
  end if;
  if coalesce(p_slot, '') not in ('', 'warframe', 'primary', 'secondary', 'melee',
                                  'companion', 'companion_weapon', 'archwing', 'archweapon', 'archmelee') then  -- v11: 동반자·아크
    raise exception '알 수 없는 종류입니다' using errcode = 'P0001';
  end if;
  if p_board = 'build' and (coalesce(p_slot, '') = '' or coalesce(length(btrim(p_item_key)), 0) = 0) then
    raise exception '빌드는 워프레임이나 무기를 골라야 합니다' using errcode = 'P0001';
  end if;
  if coalesce(length(p_item_key), 0) > 80 or coalesce(length(p_item_name), 0) > 80 then
    raise exception '워프레임·무기 이름이 너무 깁니다' using errcode = 'P0001';
  end if;
  if coalesce(length(btrim(p_title)), 0) not between 1 and 80 then
    raise exception '제목은 1~80자로 해 주세요' using errcode = 'P0001';
  end if;
  if length(coalesce(p_body, '')) > 5000 then
    raise exception '내용은 5000자까지입니다' using errcode = 'P0001';
  end if;
  if p_board <> 'build' and (jsonb_array_length(coalesce(p_mods, '[]'::jsonb)) > 0
      or jsonb_array_length(coalesce(p_arcanes, '[]'::jsonb)) > 0 or jsonb_array_length(coalesce(p_shards, '[]'::jsonb)) > 0) then
    raise exception '모드·샤드는 빌드 게시판에서만 넣을 수 있습니다' using errcode = 'P0001';
  end if;
  if jsonb_typeof(coalesce(p_mods, '[]'::jsonb)) <> 'array' or jsonb_array_length(coalesce(p_mods, '[]'::jsonb)) > 12
     or length(coalesce(p_mods, '[]'::jsonb)::text) > 3000 then
    raise exception '모드는 12개까지입니다' using errcode = 'P0001';
  end if;
  if jsonb_typeof(coalesce(p_arcanes, '[]'::jsonb)) <> 'array' or jsonb_array_length(coalesce(p_arcanes, '[]'::jsonb)) > 2
     or length(coalesce(p_arcanes, '[]'::jsonb)::text) > 600 then
    raise exception '아케인은 2개까지입니다' using errcode = 'P0001';
  end if;
  if jsonb_typeof(coalesce(p_shards, '[]'::jsonb)) <> 'array' or jsonb_array_length(coalesce(p_shards, '[]'::jsonb)) > 5
     or length(coalesce(p_shards, '[]'::jsonb)::text) > 800 then
    raise exception '샤드는 5개까지입니다' using errcode = 'P0001';
  end if;
  if coalesce(p_forma, 0) not between 0 and 99 then
    raise exception '포르마 수가 올바르지 않습니다' using errcode = 'P0001';
  end if;
  if length(coalesce(p_link, '')) > 300 or (coalesce(p_link, '') <> '' and p_link !~ '^https://') then
    raise exception '링크는 https:// 로 시작하는 주소만 됩니다' using errcode = 'P0001';
  end if;
end $$;

-- ---------------------------------------------------------------- 나는 누구 (관리자인지)
create or replace function public.wf_whoami(p_secret text) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  return jsonb_build_object('admin', public._wf_is_admin(public._wf_key(p_secret)),
    'owner', exists (select 1 from public.wf_admins a where a.author_key = public._wf_key(p_secret) and a.owner));  -- v14
end $$;

-- ---------------------------------------------------------------- 글 쓰기 / 고치기 / 지우기
drop function if exists public.wf_create_post(text, text, integer, text, text, text, text, text, text, jsonb, jsonb, jsonb, integer, text);
create function public.wf_create_post(
  p_secret text, p_author text, p_mr integer, p_board text, p_title text, p_body text default '',
  p_item_key text default '', p_item_name text default '', p_slot text default '',
  p_mods jsonb default '[]'::jsonb, p_arcanes jsonb default '[]'::jsonb, p_shards jsonb default '[]'::jsonb,
  p_forma integer default 0, p_link text default '')
returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  new_id uuid;
begin
  perform public._wf_check_user(p_secret, p_author, p_mr);
  perform public._wf_check_post(p_board, p_item_key, p_item_name, p_slot, p_title, p_body,
                                p_mods, p_arcanes, p_shards, p_forma, p_link);
  -- (v11: 하루 글 수 제한 없앰 — 사용자 결정)
  insert into public.posts (board, author, author_mr, author_id, author_key, is_admin, title, body, item_key, item_name,
                            slot, mods, arcanes, shards, forma, link)
  values (p_board, btrim(p_author), coalesce(p_mr, 0), left(k, 16), k, public._wf_is_admin(k), btrim(p_title),
          coalesce(p_body, ''), lower(btrim(coalesce(p_item_key, ''))), btrim(coalesce(p_item_name, '')), coalesce(p_slot, ''),
          coalesce(p_mods, '[]'::jsonb), coalesce(p_arcanes, '[]'::jsonb), coalesce(p_shards, '[]'::jsonb),
          coalesce(p_forma, 0), coalesce(btrim(p_link), ''))
  returning id into new_id;
  return new_id;
end $$;

drop function if exists public.wf_update_post(uuid, text, text, integer, text, text, jsonb, jsonb, jsonb, integer, text);
create function public.wf_update_post(
  p_id uuid, p_secret text, p_author text, p_mr integer, p_title text, p_body text default '',
  p_mods jsonb default '[]'::jsonb, p_arcanes jsonb default '[]'::jsonb, p_shards jsonb default '[]'::jsonb,
  p_forma integer default 0, p_link text default '')
returns void
language plpgsql security definer set search_path = '' as $$
declare
  b public.posts%rowtype;
begin
  perform public._wf_check_user(p_secret, p_author, p_mr);
  select * into b from public.posts where id = p_id;
  if not found or b.author_key <> public._wf_key(p_secret) then
    raise exception '내가 쓴 글만 고칠 수 있습니다' using errcode = 'P0001';
  end if;
  perform public._wf_check_post(b.board, b.item_key, b.item_name, b.slot, p_title, p_body,
                                p_mods, p_arcanes, p_shards, p_forma, p_link);
  update public.posts set
    author = btrim(p_author), author_mr = coalesce(p_mr, 0), title = btrim(p_title), body = coalesce(p_body, ''),
    mods = coalesce(p_mods, '[]'::jsonb), arcanes = coalesce(p_arcanes, '[]'::jsonb),
    shards = coalesce(p_shards, '[]'::jsonb), forma = coalesce(p_forma, 0), link = coalesce(btrim(p_link), ''),
    updated_at = now()
  where id = p_id;
end $$;

-- ---------------------------------------------------------------- 글 수정 기록 (v10)
-- 두 값 비교 → null(같음) / 'add'(비어 있다가 생김) / 'del'(있다가 비움) / 'mod'(바뀜)
create or replace function public._wf_diff(a jsonb, b jsonb) returns text
language sql immutable set search_path = '' as $$
  select case
    when a is not distinct from b then null
    when a is null or a in ('null'::jsonb, '[]'::jsonb, '""'::jsonb, '0'::jsonb) then 'add'
    when b is null or b in ('null'::jsonb, '[]'::jsonb, '""'::jsonb, '0'::jsonb) then 'del'
    else 'mod' end
$$;

-- posts 가 바뀔 때: 내용(제목·내용·모드·아케인·샤드·포르마·링크)이 바뀌었으면 기록. 추천 수·댓글 수·공지 등은 기록 안 함
-- 고친 사람은 wf_edit_post 가 wf.editor 로 알려 줌. 없으면(예전 wf_update_post) 글쓴이 본인이 고친 것
create or replace function public._wf_log_edit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  ch jsonb := '[]'::jsonb;
  ed jsonb;
  f record;
begin
  for f in
    select x.name, public._wf_diff(x.a, x.b) as op from (values
      ('title', to_jsonb(old.title), to_jsonb(new.title)), ('body', to_jsonb(old.body), to_jsonb(new.body)),
      ('mods', old.mods, new.mods), ('arcanes', old.arcanes, new.arcanes), ('shards', old.shards, new.shards),
      ('forma', to_jsonb(old.forma), to_jsonb(new.forma)), ('link', to_jsonb(old.link), to_jsonb(new.link))
    ) as x(name, a, b)
  loop
    if f.op is not null then
      ch := ch || jsonb_build_array(jsonb_build_object('f', f.name, 'op', f.op));
    end if;
  end loop;
  if coalesce(current_setting('wf.edit_images', true), '') = '1' then
    ch := ch || jsonb_build_array(jsonb_build_object('f', 'images', 'op', 'mod'));
  end if;
  if jsonb_array_length(ch) = 0 then
    return new;
  end if;
  ed := nullif(coalesce(current_setting('wf.editor', true), ''), '')::jsonb;
  insert into public.post_edits (post_id, editor, editor_mr, editor_id, by_admin, changes)
  values (new.id, coalesce(ed->>'name', new.author), coalesce((ed->>'mr')::integer, new.author_mr),
          coalesce(ed->>'id', new.author_id), coalesce((ed->>'admin')::boolean, false), ch);
  return new;
end $$;
drop trigger if exists wf_log_edit on public.posts;
create trigger wf_log_edit after update on public.posts for each row execute function public._wf_log_edit();

-- 글 고치기 (v10): 글쓴이 본인 또는 관리자. 관리자가 남의 글을 고치면 글쓴이 이름·MR은 그대로 두고, 기록에 '관리자'로 남김
--  p_images = 이번에 사진도 바꿈 (사진은 이어서 wf_set_images 로 올림) → 기록에 '사진' 추가
--  예전 wf_update_post 는 그대로 둠 (예전 프로그램용, 본인만)
drop function if exists public.wf_edit_post(uuid, text, text, integer, text, text, jsonb, jsonb, jsonb, integer, text, boolean);
create function public.wf_edit_post(
  p_id uuid, p_secret text, p_author text, p_mr integer, p_title text, p_body text default '',
  p_mods jsonb default '[]'::jsonb, p_arcanes jsonb default '[]'::jsonb, p_shards jsonb default '[]'::jsonb,
  p_forma integer default 0, p_link text default '', p_images boolean default false)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  b public.posts%rowtype;
  is_mine boolean;
begin
  perform public._wf_check_user(p_secret, p_author, p_mr);
  select * into b from public.posts where id = p_id;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  is_mine := b.author_key = k;
  if not is_mine and not public._wf_is_admin(k) then
    raise exception '내가 쓴 글만 수정할 수 있습니다' using errcode = 'P0001';
  end if;
  perform public._wf_check_post(b.board, b.item_key, b.item_name, b.slot, p_title, p_body,
                                p_mods, p_arcanes, p_shards, p_forma, p_link);
  perform pg_catalog.set_config('wf.editor', jsonb_build_object('name', btrim(p_author), 'mr', coalesce(p_mr, 0),
                                'id', left(k, 16), 'admin', not is_mine)::text, true);
  perform pg_catalog.set_config('wf.edit_images', case when coalesce(p_images, false) then '1' else '' end, true);
  update public.posts set
    author = case when is_mine then btrim(p_author) else b.author end,
    author_mr = case when is_mine then coalesce(p_mr, 0) else b.author_mr end,
    title = btrim(p_title), body = coalesce(p_body, ''),
    mods = coalesce(p_mods, '[]'::jsonb), arcanes = coalesce(p_arcanes, '[]'::jsonb),
    shards = coalesce(p_shards, '[]'::jsonb), forma = coalesce(p_forma, 0), link = coalesce(btrim(p_link), ''),
    updated_at = now()
  where id = p_id;
  perform pg_catalog.set_config('wf.editor', '', true);
  perform pg_catalog.set_config('wf.edit_images', '', true);
  return jsonb_build_object('ok', true, 'by_admin', not is_mine);
end $$;

drop function if exists public.wf_delete_post(uuid, text);
create function public.wf_delete_post(p_id uuid, p_secret text) returns void
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
begin
  perform public._wf_check_user(p_secret, null);
  delete from public.posts where id = p_id and (author_key = k or public._wf_is_admin(k));
  if not found then
    raise exception '내가 쓴 글만 지울 수 있습니다' using errcode = 'P0001';
  end if;
end $$;

-- ---------------------------------------------------------------- 이미지 (글쓴이·관리자만, 4장까지, 장당 약 500KB까지)
drop function if exists public.wf_set_images(uuid, text, jsonb);
create function public.wf_set_images(p_id uuid, p_secret text, p_images jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  b public.posts%rowtype;
  img jsonb;
  n integer := 0;
begin
  perform public._wf_check_user(p_secret, null);
  select * into b from public.posts where id = p_id;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  if b.author_key <> k and not public._wf_is_admin(k) then
    raise exception '내가 쓴 글에만 이미지를 넣을 수 있습니다' using errcode = 'P0001';
  end if;
  if jsonb_typeof(coalesce(p_images, '[]'::jsonb)) <> 'array' or jsonb_array_length(coalesce(p_images, '[]'::jsonb)) > 4 then
    raise exception '이미지는 4장까지입니다' using errcode = 'P0001';
  end if;
  for img in select * from jsonb_array_elements(coalesce(p_images, '[]'::jsonb)) loop
    if coalesce(img->>'mime', '') not in ('image/jpeg', 'image/png', 'image/webp') then
      raise exception '이미지 형식이 올바르지 않습니다' using errcode = 'P0001';
    end if;
    if coalesce(length(img->>'data'), 0) not between 100 and 700000 or (img->>'data') !~ '^[A-Za-z0-9+/=]+$' then
      raise exception '이미지가 너무 크거나 올바르지 않습니다' using errcode = 'P0001';
    end if;
  end loop;
  delete from public.post_images where post_id = p_id;
  for img in select * from jsonb_array_elements(coalesce(p_images, '[]'::jsonb)) loop
    insert into public.post_images (post_id, idx, mime, data) values (p_id, n, img->>'mime', img->>'data');
    n := n + 1;
  end loop;
  update public.posts set image_count = n where id = p_id;
  return n;
end $$;

-- ---------------------------------------------------------------- 파일 (글쓴이·관리자만, 6개까지, 하나에 60만 자·모두 150만 자까지)
drop function if exists public.wf_set_files(uuid, text, jsonb);
create function public.wf_set_files(p_id uuid, p_secret text, p_files jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  b public.posts%rowtype;
  f jsonb;
  n integer := 0;
  total integer := 0;
begin
  perform public._wf_check_user(p_secret, null);
  select * into b from public.posts where id = p_id;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  if b.author_key <> k and not public._wf_is_admin(k) then
    raise exception '내가 쓴 글에만 파일을 넣을 수 있습니다' using errcode = 'P0001';
  end if;
  if jsonb_typeof(coalesce(p_files, '[]'::jsonb)) <> 'array' or jsonb_array_length(coalesce(p_files, '[]'::jsonb)) > 6 then
    raise exception '파일은 6개까지입니다' using errcode = 'P0001';
  end if;
  for f in select * from jsonb_array_elements(coalesce(p_files, '[]'::jsonb)) loop
    if coalesce(f->>'name', '') !~ '^[^/\\:*?"<>|]{1,100}$' then
      raise exception '파일 이름이 올바르지 않습니다' using errcode = 'P0001';
    end if;
    if coalesce(f->>'mime', '') not in ('text/plain', 'application/json') then
      raise exception '파일 형식이 올바르지 않습니다' using errcode = 'P0001';
    end if;
    if coalesce(length(f->>'data'), 0) > 600000 then
      raise exception '파일이 너무 큽니다' using errcode = 'P0001';
    end if;
    total := total + coalesce(length(f->>'data'), 0);
  end loop;
  if total > 1500000 then
    raise exception '파일이 모두 합쳐 너무 큽니다' using errcode = 'P0001';
  end if;
  delete from public.post_files where post_id = p_id;
  for f in select * from jsonb_array_elements(coalesce(p_files, '[]'::jsonb)) loop
    insert into public.post_files (post_id, idx, name, mime, data) values (p_id, n, f->>'name', f->>'mime', coalesce(f->>'data', ''));
    n := n + 1;
  end loop;
  update public.posts set file_count = n where id = p_id;
  return n;
end $$;

-- ---------------------------------------------------------------- 계정 비밀번호 확인 (계정 하나에 비밀번호 하나)
-- 등록이 없으면 지금 열쇠로 등록. 초기화됐거나 다른 비밀번호면 거절
create or replace function public._wf_account_ok(p_account text, p_key text, p_name text) returns void
language plpgsql security definer set search_path = '' as $$
declare
  a public.wf_accounts%rowtype;
begin
  if p_account is null or p_account !~ '^[0-9a-f]{64}$' then
    raise exception '워프레임 계정 정보가 올바르지 않습니다' using errcode = 'P0001';
  end if;
  select * into a from public.wf_accounts where account_hash = p_account;
  if not found then
    insert into public.wf_accounts (account_hash, owner_key, name) values (p_account, p_key, left(coalesce(p_name, ''), 40))
      on conflict (account_hash) do nothing;
    select * into a from public.wf_accounts where account_hash = p_account;
  end if;
  if a.owner_key is null then
    raise exception '관리자가 비밀번호를 초기화했습니다. 메뉴의 [여러 PC에서 쓰기]에서 비밀번호를 새로 정해 주세요.' using errcode = 'P0001';
  end if;
  if a.owner_key <> p_key then
    raise exception '이 계정의 비밀번호와 다릅니다. 메뉴의 [여러 PC에서 쓰기]에서 비밀번호를 다시 넣어 주세요.' using errcode = 'P0001';
  end if;
end $$;

-- ---------------------------------------------------------------- 내 체크 읽기·저장 (비밀값 주인만)
drop function if exists public.wf_load_data(text);
drop function if exists public.wf_save_data(text, integer, jsonb);
drop function if exists public.wf_load_data(text, text, text);
create function public.wf_load_data(p_secret text, p_account text, p_name text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  r public.user_data%rowtype;
begin
  perform public._wf_check_user(p_secret, null);
  perform public._wf_account_ok(p_account, public._wf_key(p_secret), p_name);
  select * into r from public.user_data where owner_key = public._wf_key(p_secret);
  if not found then
    return jsonb_build_object('rev', 0, 'data', null);
  end if;
  return jsonb_build_object('rev', r.rev, 'data', r.data, 'updated_at', r.updated_at);
end $$;

-- p_rev = 마지막으로 읽은 판. 그 사이 다른 PC가 먼저 저장했으면 저장하지 않고 지금 것을 돌려준다 (프로그램이 합쳐서 다시 저장)
drop function if exists public.wf_save_data(text, text, integer, jsonb);
create function public.wf_save_data(p_secret text, p_account text, p_rev integer, p_data jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  cur public.user_data%rowtype;
begin
  perform public._wf_check_user(p_secret, null);
  perform public._wf_account_ok(p_account, k, null);
  if p_data is null or jsonb_typeof(p_data) <> 'object' or length(p_data::text) > 500000 then
    raise exception '저장할 내용이 너무 크거나 올바르지 않습니다' using errcode = 'P0001';
  end if;
  select * into cur from public.user_data where owner_key = k for update;
  if not found then
    if coalesce(p_rev, 0) <> 0 then
      return jsonb_build_object('ok', false, 'rev', 0, 'data', null);
    end if;
    insert into public.user_data (owner_key, rev, data) values (k, 1, p_data)
      on conflict (owner_key) do nothing;
    if not found then
      select * into cur from public.user_data where owner_key = k;
      return jsonb_build_object('ok', false, 'rev', cur.rev, 'data', cur.data);
    end if;
    return jsonb_build_object('ok', true, 'rev', 1);
  end if;
  if cur.rev <> coalesce(p_rev, -1) then
    return jsonb_build_object('ok', false, 'rev', cur.rev, 'data', cur.data);
  end if;
  update public.user_data set rev = cur.rev + 1, data = p_data, updated_at = now() where owner_key = k;
  return jsonb_build_object('ok', true, 'rev', cur.rev + 1);
end $$;

-- ---------------------------------------------------------------- 휴대폰 로그인 확인 (등록은 하지 않음 — 비밀번호는 PC에서만 정함)
-- ok / wrong / none(아직 비밀번호를 안 정함) / reset(관리자가 초기화) / locked(10분 안에 10번 틀림) / bad
create or replace function public.wf_check_login(p_secret text, p_account text) returns text
language plpgsql security definer set search_path = '' as $$
declare
  a public.wf_accounts%rowtype;
begin
  if p_secret is null or length(p_secret) < 32 or length(p_secret) > 128 or coalesce(p_account, '') !~ '^[0-9a-f]{64}$' then
    return 'bad';
  end if;
  select * into a from public.wf_accounts where account_hash = p_account for update;
  if not found then
    return 'none';
  end if;
  if a.owner_key is null then
    return 'reset';
  end if;
  if a.fail_count >= 10 and a.fail_at > now() - interval '10 minutes' then
    return 'locked';
  end if;
  if a.owner_key = public._wf_key(p_secret) then
    if a.fail_count <> 0 then
      update public.wf_accounts set fail_count = 0 where account_hash = p_account;
    end if;
    return 'ok';
  end if;
  update public.wf_accounts
    set fail_count = case when a.fail_at > now() - interval '10 minutes' then a.fail_count + 1 else 1 end, fail_at = now()
    where account_hash = p_account;
  return 'wrong';
end $$;

-- ---------------------------------------------------------------- 닉네임 로그인 (v12)
-- 등록: 비밀번호를 정한 본인(열쇠가 맞음)만. 계정 번호가 그 계정 해시와 맞아야 함. 다른 계정이 쓰는 닉네임이면 거절(false)
create or replace function public.wf_set_login(p_secret text, p_account_id text, p_name text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  id text := lower(btrim(coalesce(p_account_id, '')));
  nm text := lower(btrim(coalesce(p_name, '')));
  acc text;
begin
  perform public._wf_check_user(p_secret, null);
  if id !~ '^[0-9a-f]{24}$' then
    raise exception '워프레임 계정 번호가 올바르지 않습니다' using errcode = 'P0001';
  end if;
  if length(nm) > 40 then
    nm := left(nm, 40);
  end if;
  acc := encode(pg_catalog.sha256(pg_catalog.convert_to('wf-mastery-sync/account/v1/' || id, 'UTF8')), 'hex');
  if not exists (select 1 from public.wf_accounts a where a.account_hash = acc and a.owner_key = public._wf_key(p_secret)) then
    raise exception '비밀번호를 정한 계정만 등록할 수 있습니다' using errcode = 'P0001';
  end if;
  if nm <> '' and exists (select 1 from public.wf_accounts a where a.login_name = nm and a.account_hash <> acc) then
    update public.wf_accounts set account_id = id where account_hash = acc;
    return false;  -- 다른 계정이 이미 쓰는 닉네임 (관리자에게)
  end if;
  update public.wf_accounts
    set account_id = id, login_name = coalesce(nullif(nm, ''), login_name),
        name = case when btrim(coalesce(p_name, '')) <> '' then left(btrim(p_name), 40) else name end
    where account_hash = acc;
  return true;
end $$;

-- 찾기: 닉네임 → 계정 번호 (없으면 null). 대소문자·앞뒤 빈칸 무시
create or replace function public.wf_find_login(p_name text) returns text
language sql stable security definer set search_path = '' as $$
  select a.account_id from public.wf_accounts a
  where a.login_name = lower(btrim(coalesce(p_name, ''))) and a.account_id is not null  -- 초기화된 계정은 wf_check_login 이 'reset'
  limit 1
$$;

-- ---------------------------------------------------------------- 월드 상태 올리기·읽기 (휴대폰용)
-- 올리기: '여러 PC에서 쓰기'로 비밀번호를 정한 PC만 (등록된 계정 + 맞는 열쇠). 더 새것일 때만 바꾼다
create or replace function public.wf_put_world(p_secret text, p_account text, p_fetched bigint, p_data jsonb) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  cur bigint;
begin
  perform public._wf_check_user(p_secret, null);
  if not exists (select 1 from public.wf_accounts a
                 where a.account_hash = p_account and a.owner_key = public._wf_key(p_secret)) then
    raise exception '여러 PC에서 쓰기로 비밀번호를 정한 PC만 올릴 수 있습니다' using errcode = 'P0001';
  end if;
  if p_data is null or jsonb_typeof(p_data) <> 'object' or length(p_data::text) > 300000 then
    raise exception '월드 정보가 너무 크거나 올바르지 않습니다' using errcode = 'P0001';
  end if;
  if p_fetched is null or p_fetched > (extract(epoch from now()) * 1000)::bigint + 600000 then
    raise exception '받은 시각이 올바르지 않습니다' using errcode = 'P0001';
  end if;
  select fetched_at into cur from public.world_cache where id = 1 for update;
  if not found then
    insert into public.world_cache (id, fetched_at, data) values (1, p_fetched, p_data);
    return true;
  end if;
  if p_fetched <= cur then
    return false;  -- 이미 더 새것이 있음
  end if;
  update public.world_cache set fetched_at = p_fetched, data = p_data, updated_at = now() where id = 1;
  return true;
end $$;

create or replace function public.wf_get_world() returns jsonb
language sql stable security definer set search_path = '' as $$
  select coalesce((select jsonb_build_object('fetched_at', w.fetched_at, 'data', w.data) from public.world_cache w where w.id = 1),
                  jsonb_build_object('fetched_at', 0, 'data', null))
$$;

-- ---------------------------------------------------------------- 관리자: 비밀번호 초기화 (잊어버린 친구)
create or replace function public.wf_list_accounts(p_secret text) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  if not public._wf_is_admin(public._wf_key(p_secret)) then
    raise exception '관리자만 할 수 있습니다' using errcode = 'P0001';
  end if;
  return coalesce((select jsonb_agg(jsonb_build_object(
      'account', a.account_hash, 'name', a.name, 'reset', a.owner_key is null, 'updated_at', a.updated_at,
      'posts', (select count(*) from public.posts p where p.author_key = coalesce(a.owner_key, a.prev_key)))
    order by a.name) from public.wf_accounts a), '[]'::jsonb);
end $$;

create or replace function public.wf_reset_account(p_secret text, p_account text) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  if not public._wf_is_admin(public._wf_key(p_secret)) then
    raise exception '관리자만 할 수 있습니다' using errcode = 'P0001';
  end if;
  update public.wf_accounts set prev_key = coalesce(owner_key, prev_key), owner_key = null, updated_at = now()
    where account_hash = p_account;
  return found;
end $$;

-- ---------------------------------------------------------------- 관리자: 공지 고정
drop function if exists public.wf_set_pinned(uuid, text, boolean);
create function public.wf_set_pinned(p_id uuid, p_secret text, p_on boolean) returns void
language plpgsql security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  if not public._wf_is_admin(public._wf_key(p_secret)) then
    raise exception '관리자만 할 수 있습니다' using errcode = 'P0001';
  end if;
  update public.posts set pinned = coalesce(p_on, false) where id = p_id;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
end $$;

-- ---------------------------------------------------------------- 질문: 해결됨 / 답 채택, 나눔: 나눔 완료 (v13)
drop function if exists public.wf_set_solved(uuid, text, boolean, uuid);
create function public.wf_set_solved(p_id uuid, p_secret text, p_on boolean, p_comment_id uuid default null) returns void
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  b public.posts%rowtype;
begin
  perform public._wf_check_user(p_secret, null);
  select * into b from public.posts where id = p_id;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  if b.author_key <> k and not public._wf_is_admin(k) then
    raise exception '글을 쓴 사람만 할 수 있습니다' using errcode = 'P0001';
  end if;
  if b.board not in ('qna', 'give', 'bug') then  -- v13: 나눔 글은 '나눔 완료', v22: 버그 신고 글은 '해결됨' (둘 다 답 채택은 없음)
    raise exception '질문·나눔·버그 신고 글에서만 할 수 있습니다' using errcode = 'P0001';
  end if;
  if b.board <> 'qna' then
    p_comment_id := null;
  end if;
  update public.post_comments set accepted = false where post_id = p_id and accepted;
  if coalesce(p_on, false) and p_comment_id is not null then
    update public.post_comments set accepted = true where id = p_comment_id and post_id = p_id;
  end if;
  update public.posts set solved = coalesce(p_on, false) where id = p_id;
end $$;

-- ---------------------------------------------------------------- 댓글
drop function if exists public.wf_add_comment(uuid, text, text, integer, text);
create function public.wf_add_comment(p_post_id uuid, p_secret text, p_author text, p_mr integer, p_body text)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  new_id uuid;
begin
  perform public._wf_check_user(p_secret, p_author, p_mr);
  if coalesce(length(btrim(p_body)), 0) not between 1 and 2000 then
    raise exception '댓글은 1~2000자로 해 주세요' using errcode = 'P0001';
  end if;
  if not exists (select 1 from public.posts where id = p_post_id) then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  if (select count(*) from public.post_comments c where c.author_key = k and c.created_at > now() - interval '1 day') >= 200 then
    raise exception '하루에 쓸 수 있는 댓글은 200개까지입니다' using errcode = 'P0001';
  end if;
  insert into public.post_comments (post_id, author, author_mr, author_id, author_key, is_admin, body)
  values (p_post_id, btrim(p_author), coalesce(p_mr, 0), left(k, 16), k, public._wf_is_admin(k), btrim(p_body))
  returning id into new_id;
  update public.posts set comment_count = comment_count + 1 where id = p_post_id;
  return new_id;
end $$;

drop function if exists public.wf_delete_comment(uuid, text);
create function public.wf_delete_comment(p_id uuid, p_secret text) returns void
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  pid uuid;
begin
  perform public._wf_check_user(p_secret, null);
  delete from public.post_comments where id = p_id and (author_key = k or public._wf_is_admin(k))
  returning post_id into pid;
  if pid is null then
    raise exception '내가 쓴 댓글만 지울 수 있습니다' using errcode = 'P0001';
  end if;
  update public.posts set comment_count = greatest(comment_count - 1, 0) where id = pid;
end $$;

-- ---------------------------------------------------------------- 추천 (누르면 켜고, 다시 누르면 끔)
drop function if exists public.wf_toggle_like(uuid, text);
create function public.wf_toggle_like(p_post_id uuid, p_secret text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  n integer;
  on_now boolean;
begin
  perform public._wf_check_user(p_secret, null);
  if not exists (select 1 from public.posts where id = p_post_id) then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  delete from public.post_likes where post_id = p_post_id and voter_key = k;
  if found then
    on_now := false;
  else
    insert into public.post_likes (post_id, voter_id, voter_key) values (p_post_id, left(k, 16), k);
    on_now := true;
  end if;
  select count(*) into n from public.post_likes where post_id = p_post_id;
  update public.posts set likes = n where id = p_post_id;
  return jsonb_build_object('liked', on_now, 'likes', n);
end $$;

-- ---------------------------------------------------------------- 여러 PC에서 쓰기 (비밀값 바꾸기)
-- 열쇠 ko 로 쓴 글·댓글·추천·관리자 권한·체크를 열쇠 kn 으로 옮긴다 (kn 으로 이미 쓴 것은 그대로 두고 합침)
create or replace function public._wf_move_key(ko text, kn text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  mp integer := 0; mc integer := 0; ml integer := 0;
  pids uuid[];
begin
  if ko is null or kn is null or ko = kn then
    return jsonb_build_object('moved_posts', 0, 'moved_comments', 0, 'moved_likes', 0);
  end if;
  update public.posts set author_key = kn, author_id = left(kn, 16) where author_key = ko;
  get diagnostics mp = row_count;
  update public.post_comments set author_key = kn, author_id = left(kn, 16) where author_key = ko;
  get diagnostics mc = row_count;
  update public.post_edits set editor_id = left(kn, 16) where editor_id = left(ko, 16);  -- 수정 기록도 같은 사람으로
  select coalesce(array_agg(l.post_id), '{}') into pids from public.post_likes l where l.voter_key = ko;
  insert into public.post_likes (post_id, voter_id, voter_key, created_at)
    select l.post_id, left(kn, 16), kn, l.created_at from public.post_likes l where l.voter_key = ko
    on conflict do nothing;
  delete from public.post_likes where voter_key = ko;
  get diagnostics ml = row_count;
  update public.posts p set likes = (select count(*) from public.post_likes l where l.post_id = p.id)
    where p.id = any(pids);
  if public._wf_is_admin(ko) then
    insert into public.wf_admins (author_key, owner) select kn, a.owner from public.wf_admins a where a.author_key = ko
      on conflict (author_key) do update set owner = public.wf_admins.owner or excluded.owner;
    delete from public.wf_admins where author_key = ko;
  end if;
  if not exists (select 1 from public.wf_tags where author_key = kn) then  -- v14: 이름 태그도 같은 사람으로
    update public.wf_tags set author_key = kn, author_id = left(kn, 16) where author_key = ko;
  end if;
  if not exists (select 1 from public.user_data where owner_key = kn) then  -- 체크 (새 쪽에 없을 때만 옮김)
    update public.user_data set owner_key = kn where owner_key = ko;
  end if;
  update public.wf_push set owner_key = kn where owner_key = ko;  -- v16: 휴대폰 알림 구독도
  if to_regclass('public.wf_collections') is not null then  -- v19: 공개 컬렉션 (새 쪽에 없을 때만 옮김, 있으면 예전 것은 지움)
    if exists (select 1 from public.wf_collections where owner_key = kn) then
      delete from public.wf_collections where owner_key = ko;
    else
      update public.wf_collections set owner_key = kn, author_id = left(kn, 16) where owner_key = ko;
    end if;
  end if;
  return jsonb_build_object('moved_posts', mp, 'moved_comments', mc, 'moved_likes', ml);
end $$;

-- [여러 PC에서 쓰기] p_old = 이 PC의 지금 비밀값, p_new = 계정 + 비밀번호로 만든 비밀값, p_account = 계정 해시
--  · 처음: 이 비밀번호로 계정 등록
--  · 같은 비밀번호: 이 PC에서 쓴 것을 합침 (다른 PC에서 쓰던 계정 불러오기)
--  · 이 PC가 지금 비밀번호를 알고 있으면(p_old = 등록된 열쇠): 비밀번호 바꾸기
--  · 관리자가 초기화한 계정: 새 비밀번호로 등록하고, 초기화 전 글·체크를 옮겨 옴
--  · 그 밖의 다른 비밀번호: 거절
-- 예전 프로그램(2.9 이전)의 비밀번호 정하기: 계정 확인을 못 하므로 새 버전으로 안내
drop function if exists public.wf_link(text, text);
create function public.wf_link(p_old text, p_new text) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
  raise exception '프로그램을 새 버전으로 업데이트한 뒤 비밀번호를 정해 주세요.' using errcode = 'P0001';
end $$;
drop function if exists public.wf_link_account(text, text, text, text);
create function public.wf_link_account(p_old text, p_new text, p_account text, p_name text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  ko text := public._wf_key(p_old);
  kn text := public._wf_key(p_new);
  a public.wf_accounts%rowtype;
  bp integer; bc integer; bl integer; ba boolean;
  mv jsonb := '{}'::jsonb;
  state text;
  adm boolean;
begin
  perform public._wf_check_user(p_old, null);
  perform public._wf_check_user(p_new, null);
  if p_account is null or p_account !~ '^[0-9a-f]{64}$' then
    raise exception '워프레임 계정 정보가 올바르지 않습니다' using errcode = 'P0001';
  end if;
  select * into a from public.wf_accounts where account_hash = p_account for update;
  if not found then
    insert into public.wf_accounts (account_hash, owner_key, name) values (p_account, kn, left(coalesce(p_name, ''), 40));
    state := 'new';
  elsif a.owner_key is null then
    update public.wf_accounts set owner_key = kn, prev_key = null, name = left(coalesce(p_name, a.name), 40), updated_at = now()
      where account_hash = p_account;
    perform public._wf_move_key(a.prev_key, kn);
    state := 'reset';
  elsif a.owner_key = kn then
    update public.wf_accounts set name = left(coalesce(p_name, a.name), 40), updated_at = now() where account_hash = p_account;
    state := 'same';
  elsif a.owner_key = ko then
    update public.wf_accounts set owner_key = kn, name = left(coalesce(p_name, a.name), 40), updated_at = now()
      where account_hash = p_account;
    state := 'changed';
  else
    raise exception '이 워프레임 계정은 이미 다른 비밀번호로 쓰고 있습니다. 처음 정한 비밀번호를 넣어 주세요. 잊어버렸다면 관리자에게 비밀번호 초기화를 부탁하세요.'
      using errcode = 'P0001';
  end if;
  select count(*) into bp from public.posts where author_key = kn;
  select count(*) into bc from public.post_comments where author_key = kn;
  select count(*) into bl from public.post_likes where voter_key = kn;
  ba := public._wf_is_admin(kn);
  mv := public._wf_move_key(ko, kn);
  adm := public._wf_is_admin(kn);
  if adm then
    update public.posts set is_admin = true where author_key = kn and not is_admin;
    update public.post_comments set is_admin = true where author_key = kn and not is_admin;
  end if;
  return jsonb_build_object(
    'state', state, 'admin', adm, 'moved_posts', mv->'moved_posts', 'moved_comments', mv->'moved_comments',
    'moved_likes', mv->'moved_likes', 'before_posts', bp, 'before_comments', bc, 'before_likes', bl, 'before_admin', ba,
    'posts', (select count(*) from public.posts where author_key = kn),
    'comments', (select count(*) from public.post_comments where author_key = kn));
end $$;

-- ---------------------------------------------------------------- v14: 사람 관리 (관리자 지정·이름 태그)
-- 글·댓글을 쓴 사람 + 비밀번호를 정한 계정. 관리자만 봄. id = author_id (열쇠 앞 16글자)
create or replace function public.wf_list_people(p_secret text) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  if not public._wf_is_admin(public._wf_key(p_secret)) then
    raise exception '관리자만 할 수 있습니다' using errcode = 'P0001';
  end if;
  return coalesce((select jsonb_agg(jsonb_build_object(
      'id', left(x.k, 16), 'name', x.name, 'posts', x.posts, 'comments', x.comments, 'last', x.last,
      'admin', exists (select 1 from public.wf_admins a where a.author_key = x.k),
      'owner', exists (select 1 from public.wf_admins a where a.author_key = x.k and a.owner),
      'me', x.k = public._wf_key(p_secret),
      'tag', t.tag, 'color', t.color) order by x.last desc nulls last)
    from (
      select k, coalesce((array_agg(name order by at desc) filter (where name <> ''))[1], '') as name, sum(np)::int as posts, sum(nc)::int as comments, max(at) as last
      from (
        select author_key as k, author as name, created_at as at, 1 as np, 0 as nc from public.posts
        union all select author_key, author, created_at, 0, 1 from public.post_comments
        union all select owner_key, name, updated_at, 0, 0 from public.wf_accounts where owner_key is not null and name <> ''
        union all select author_key, '', created_at, 0, 0 from public.wf_admins
        -- v21: 글·댓글이 없어도 친구 통계에 올라온 사람 (PC 게임 동기화 = wf_collections, 예전 버전·휴대폰 = user_data 의 snapshot)
        union all select owner_key, left(btrim(name), 40), updated_at, 0, 0 from public.wf_collections where btrim(name) <> ''
        union all select owner_key, left(btrim(data #>> '{snapshot,name}'), 40), updated_at, 0, 0 from public.user_data
          where jsonb_typeof(data #> '{snapshot,name}') = 'string' and btrim(data #>> '{snapshot,name}') <> ''
      ) u where k is not null group by k
    ) x left join public.wf_tags t on t.author_key = x.k), '[]'::jsonb);
end $$;

-- author_id → 열쇠 (글·댓글·계정·관리자·친구 통계 중에서)
-- v21: plpgsql 로 (아래에서 만드는 wf_collections 를 읽어서 — sql 함수는 만들 때 표가 있어야 함)
create or replace function public._wf_key_of(p_id text) returns text
language plpgsql stable security definer set search_path = '' as $$
begin
  return (select k from (
    select author_key as k from public.posts where author_id = p_id
    union all select author_key from public.post_comments where author_id = p_id
    union all select owner_key from public.wf_accounts where left(owner_key, 16) = p_id
    union all select author_key from public.wf_admins where left(author_key, 16) = p_id
    union all select owner_key from public.wf_collections where left(owner_key, 16) = p_id
    union all select owner_key from public.user_data where left(owner_key, 16) = p_id and jsonb_typeof(data -> 'snapshot') = 'object'
  ) u where k is not null limit 1);
end $$;

-- 관리자 지정·해제: 최고 관리자만. 최고 관리자는 해제 못 함 (실수로 아무도 관리 못 하게 되는 것 막기)
create or replace function public.wf_set_admin(p_secret text, p_id text, p_on boolean) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  k text;
begin
  perform public._wf_check_user(p_secret, null);
  if not exists (select 1 from public.wf_admins a where a.author_key = public._wf_key(p_secret) and a.owner) then
    raise exception '최고 관리자만 관리자를 정할 수 있습니다' using errcode = 'P0001';
  end if;
  k := public._wf_key_of(p_id);
  if k is null then
    raise exception '그 사람을 찾지 못했습니다' using errcode = 'P0001';
  end if;
  if coalesce(p_on, false) then
    insert into public.wf_admins (author_key) values (k) on conflict do nothing;
  else
    if exists (select 1 from public.wf_admins a where a.author_key = k and a.owner) then
      raise exception '최고 관리자는 해제할 수 없습니다' using errcode = 'P0001';
    end if;
    delete from public.wf_admins where author_key = k;
  end if;
  update public.posts set is_admin = coalesce(p_on, false) where author_key = k;
  update public.post_comments set is_admin = coalesce(p_on, false) where author_key = k;
  return coalesce(p_on, false);
end $$;

-- 이름 태그: 관리자 누구나. 빈 태그 = 지우기. 10글자까지, 색은 정해 둔 것 중에서
create or replace function public.wf_set_tag(p_secret text, p_id text, p_tag text, p_color text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  k text;
  t text := btrim(coalesce(p_tag, ''));
begin
  perform public._wf_check_user(p_secret, null);
  if not public._wf_is_admin(public._wf_key(p_secret)) then
    raise exception '관리자만 할 수 있습니다' using errcode = 'P0001';
  end if;
  k := public._wf_key_of(p_id);
  if k is null then
    raise exception '그 사람을 찾지 못했습니다' using errcode = 'P0001';
  end if;
  if t = '' then
    delete from public.wf_tags where author_key = k;
    return false;
  end if;
  if char_length(t) > 10 then
    raise exception '태그는 10글자까지입니다' using errcode = 'P0001';
  end if;
  if coalesce(p_color, '') not in ('blue', 'green', 'purple', 'orange', 'red', 'pink', 'gray') then
    raise exception '알 수 없는 색입니다' using errcode = 'P0001';
  end if;
  insert into public.wf_tags (author_key, author_id, tag, color) values (k, left(k, 16), t, p_color)
    on conflict (author_key) do update set tag = excluded.tag, color = excluded.color, updated_at = now();
  return true;
end $$;

-- ---------------------------------------------------------------- 관리자 등록 (이 SQL Editor 에서만 실행 가능)
create or replace function public.wf_make_admin(p_key text) returns text
language plpgsql security definer set search_path = '' as $$
begin
  if p_key !~ '^[0-9a-f]{64}$' then
    raise exception '관리자 코드가 올바르지 않습니다';
  end if;
  insert into public.wf_admins (author_key, owner) values (p_key, true)  -- SQL Editor 로 등록 = 프로젝트 주인 = 최고 관리자 (v14)
    on conflict (author_key) do update set owner = true;
  update public.posts set is_admin = true where author_key = p_key;
  update public.post_comments set is_admin = true where author_key = p_key;
  return '관리자로 등록했습니다. 프로그램의 관리자 등록 창에서 [확인]을 누르세요.';
end $$;

-- ---------------------------------------------------------------- v16: 휴대폰 알림 (웹 푸시: 아이폰 '홈 화면에 추가' 앱 등)
-- 휴대폰이 알림을 켜면 그 기기의 구독 정보(푸시 주소 + 암호 열쇠)를 내 열쇠로 적어 둔다.
-- 보내기는 Edge Function push (supabase/functions/push, pg_cron 으로 10분마다 = supabase/push_cron.sql). 밖에서는 못 읽음.
create table if not exists public.wf_push (
  endpoint    text primary key,
  owner_key   text not null,
  sub         jsonb not null,
  sent        jsonb not null default '{}'::jsonb,    -- 이미 보낸 알림 {key: 시각}
  fails       integer not null default 0,
  created_at  timestamptz not null default now(),
  last_ok     timestamptz not null default now()
);
create index if not exists wf_push_owner on public.wf_push (owner_key);
alter table public.wf_push enable row level security;
revoke all on public.wf_push from anon, authenticated;

create or replace function public.wf_push_subscribe(p_secret text, p_account text, p_sub jsonb) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  ep text := p_sub ->> 'endpoint';
begin
  perform public._wf_check_user(p_secret, null);
  perform public._wf_account_ok(p_account, k, null);
  if p_sub is null or jsonb_typeof(p_sub) <> 'object' or length(p_sub::text) > 4000
     or ep is null or ep !~ '^https://' or length(ep) > 1000
     or coalesce(p_sub #>> '{keys,p256dh}', '') = '' or coalesce(p_sub #>> '{keys,auth}', '') = '' then
    raise exception '알림 구독 정보가 올바르지 않습니다' using errcode = 'P0001';
  end if;
  insert into public.wf_push (endpoint, owner_key, sub)
    values (ep, k, jsonb_build_object('endpoint', ep, 'keys', p_sub -> 'keys'))
    on conflict (endpoint) do update
      set sub = excluded.sub, fails = 0, last_ok = now(),
          sent = case when public.wf_push.owner_key = excluded.owner_key then public.wf_push.sent else '{}'::jsonb end,
          owner_key = excluded.owner_key;
  -- 한 사람에 기기 10개까지 (오래된 것부터 지움)
  delete from public.wf_push where owner_key = k and endpoint in (
    select endpoint from public.wf_push where owner_key = k order by last_ok desc offset 10);
  return true;
end $$;

create or replace function public.wf_push_unsubscribe(p_secret text, p_endpoint text) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  delete from public.wf_push where endpoint = p_endpoint and owner_key = public._wf_key(p_secret);
  return found;
end $$;

-- ---------------------------------------------------------------- v17: 같이 쓰는 빌드
-- 빌드 글 두 개를 '같이 쓰기'로 잇는다 (워프레임 빌드 + 그 익절 무기 빌드, 워프레임 + 주무기 등). 양쪽 글에 다 보임.
-- 한 쌍에 한 줄 (a < b). 두 글 중 하나라도 내 글이면 잇고 끊을 수 있음 (관리자는 아무 글이나). 글마다 8개까지.
-- 예전 프로그램은 이 표를 모름 (그냥 안 보임)
create table if not exists public.post_pairs (
  a           uuid not null references public.posts (id) on delete cascade,
  b           uuid not null references public.posts (id) on delete cascade,
  created_at  timestamptz not null default now(),
  by_id       text not null default '',     -- 이은 사람 (공개용 짧은 ID)
  primary key (a, b),
  check (a < b)
);
create index if not exists post_pairs_b_idx on public.post_pairs (b);
alter table public.post_pairs enable row level security;
drop policy if exists wf_read on public.post_pairs;
create policy wf_read on public.post_pairs for select to anon, authenticated using (true);
revoke all on public.post_pairs from anon, authenticated;
grant select (a, b, created_at, by_id) on public.post_pairs to anon, authenticated;

create or replace function public.wf_pair_posts(p_secret text, p_a uuid, p_b uuid, p_on boolean) returns boolean
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  x public.posts%rowtype;
  y public.posts%rowtype;
  lo uuid := least(p_a, p_b);
  hi uuid := greatest(p_a, p_b);
begin
  perform public._wf_check_user(p_secret, null);
  if p_a is null or p_b is null or p_a = p_b then
    raise exception '같은 글끼리는 이을 수 없습니다' using errcode = 'P0001';
  end if;
  select * into x from public.posts where id = p_a;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  select * into y from public.posts where id = p_b;
  if not found then
    raise exception '지워진 글입니다' using errcode = 'P0001';
  end if;
  if x.board <> 'build' or y.board <> 'build' then
    raise exception '빌드 글끼리만 이을 수 있습니다' using errcode = 'P0001';
  end if;
  if x.author_key <> k and y.author_key <> k and not public._wf_is_admin(k) then
    raise exception '둘 중 하나는 내가 쓴 빌드여야 합니다' using errcode = 'P0001';
  end if;
  if not coalesce(p_on, false) then
    delete from public.post_pairs where a = lo and b = hi;
    return false;
  end if;
  if exists (select 1 from public.post_pairs where a = lo and b = hi) then
    return true;
  end if;
  if (select count(*) from public.post_pairs where a = p_a or b = p_a) >= 8
     or (select count(*) from public.post_pairs where a = p_b or b = p_b) >= 8 then
    raise exception '같이 쓰는 빌드는 글마다 8개까지입니다' using errcode = 'P0001';
  end if;
  insert into public.post_pairs (a, b, by_id) values (lo, hi, left(k, 16)) on conflict do nothing;
  return true;
end $$;
revoke all on function public.wf_pair_posts(text, uuid, uuid, boolean) from public;
grant execute on function public.wf_pair_posts(text, uuid, uuid, boolean) to anon, authenticated;

-- ---------------------------------------------------------------- v18: 대댓글 (답글)
-- 댓글에 단 답글은 parent_id = 맨 위 댓글 (한 단계만 — 답글에 답글을 달면 같은 맨 위 댓글 아래로, 화면이 앞에 '@이름'을 붙임).
-- 맨 위 댓글을 지우면 답글은 보통 댓글로 남음 (on delete set null). 예전 프로그램은 답글을 보통 댓글처럼 순서대로 보여 줌.
-- 쓰기는 새 함수 wf_add_reply (예전 wf_add_comment 는 그대로). 알림은 예전 규칙 그대로 ('댓글 단 글의 새 댓글'에 들어감)
create or replace function public.wf_add_reply(p_post_id uuid, p_secret text, p_author text, p_mr integer, p_body text, p_parent uuid)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  par public.post_comments%rowtype;
  top uuid;
  new_id uuid;
begin
  if p_parent is null then
    return public.wf_add_comment(p_post_id, p_secret, p_author, p_mr, p_body);
  end if;
  select * into par from public.post_comments where id = p_parent;
  if not found or par.post_id <> p_post_id then
    raise exception '지워진 댓글입니다' using errcode = 'P0001';
  end if;
  top := coalesce(par.parent_id, par.id);
  new_id := public.wf_add_comment(p_post_id, p_secret, p_author, p_mr, p_body);  -- 같은 확인(길이·하루 200개)·댓글 수
  update public.post_comments set parent_id = top where id = new_id;
  return new_id;
end $$;
revoke all on function public.wf_add_reply(uuid, text, text, integer, text, uuid) from public;
grant execute on function public.wf_add_reply(uuid, text, text, integer, text, uuid) to anon, authenticated;

-- ---------------------------------------------------------------- v19: 컬렉션 통계 (친구 컬렉션 비교)
-- 사람(열쇠)마다 한 줄: 게임 닉네임·MR·게임 동기화 시각 + 마스터 완료한 것 목록만 (진행 중·랭크·체크는 안 올림).
-- v20: 공개 끄기 없앰 — 모두 보임 (hidden 열은 남지만 안 씀, 2.26.0 이 끄기를 불러도 아무것도 안 함).
--      wf_list_collections() 가 user_data 의 게임 동기화 결과(snapshot)도 같이 읽어서 예전 버전 사람도 보임.
-- 읽기는 wf_list_collections() 로만 (owner_key 는 안 보임). 예전 프로그램은 이 표를 모름 (아무 영향 없음)
create table if not exists public.wf_collections (
  owner_key  text primary key,
  author_id  text not null,
  name       text not null default '',
  mr         integer,
  at         bigint not null default 0,              -- 게임 동기화 시각 (ms) — 더 나중 것만 받음
  done       jsonb not null default '[]'::jsonb,     -- 마스터 완료한 것 (영문 이름 소문자, 워프레임 프라임은 '<이름> prime')
  hidden     boolean not null default false,
  updated_at timestamptz not null default now()
);
alter table public.wf_collections enable row level security;  -- 정책 없음 = 직접은 아무도 못 읽음
revoke all on public.wf_collections from anon, authenticated;

-- 올리기: 'ok' 저장 · 'old' 서버에 더 나중 것이 있음 ('hidden' 은 v19 에서만)
create or replace function public.wf_put_collection(p_secret text, p_name text, p_mr integer, p_at bigint, p_done jsonb)
returns text
language plpgsql security definer set search_path = '' as $$
declare
  k text := public._wf_key(p_secret);
  cur public.wf_collections%rowtype;
begin
  perform public._wf_check_user(p_secret, p_name, coalesce(p_mr, 0));
  if p_done is null or jsonb_typeof(p_done) <> 'array' or jsonb_array_length(p_done) > 3000 or length(p_done::text) > 200000
     or exists (select 1 from jsonb_array_elements(p_done) e where jsonb_typeof(e) <> 'string' or length(e #>> '{}') > 80) then
    raise exception '컬렉션 내용이 올바르지 않습니다' using errcode = 'P0001';
  end if;
  if coalesce(p_at, 0) <= 0 then
    raise exception '게임 동기화 시각이 올바르지 않습니다' using errcode = 'P0001';
  end if;
  select * into cur from public.wf_collections where owner_key = k for update;
  if found and cur.at > p_at then
    return 'old';
  end if;
  insert into public.wf_collections (owner_key, author_id, name, mr, at, done, updated_at)
    values (k, left(k, 16), btrim(p_name), p_mr, p_at, p_done, now())
    on conflict (owner_key) do update set name = excluded.name, mr = excluded.mr, at = excluded.at, done = excluded.done,
      hidden = false, updated_at = now()
    where public.wf_collections.at <= excluded.at;
  return 'ok';
end $$;

-- 공개 켜기·끄기 (v19 2.26.0 용) — v20 부터는 모두 보여서 아무것도 안 하고 늘 true(공개)
create or replace function public.wf_set_collection_public(p_secret text, p_on boolean) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
  perform public._wf_check_user(p_secret, null);
  update public.wf_collections set hidden = false where owner_key = public._wf_key(p_secret) and hidden;
  return true;
end $$;

-- 내 공개 상태: {public, at}
create or replace function public.wf_collection_state(p_secret text) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  cur public.wf_collections%rowtype;
begin
  perform public._wf_check_user(p_secret, null);
  select * into cur from public.wf_collections where owner_key = public._wf_key(p_secret);
  return jsonb_build_object('public', true, 'at', coalesce(cur.at, 0));
end $$;

-- 모든 사람 (최근 동기화 순, 200명까지). 열쇠마다 wf_collections 와 user_data.snapshot 중 게임 동기화가 나중 것.
-- snapshot.items: 무기 등 {열쇠: [코드, 랭크]}, 워프레임 {열쇠: [[기본], [프라임]]} — 코드 'm' = 마스터 완료,
-- 'c'(40랭크 확인 필요) + 체크 collection.<열쇠>.rank40 = 마스터 완료 (PC library.mastered_keys 와 같음)
create or replace function public.wf_list_collections() returns jsonb
language sql stable security definer set search_path = '' as $$
  with snap as (
    select d.owner_key, d.data -> 'snapshot' as s,
      case when jsonb_typeof(d.data -> 'collection') = 'object' then d.data -> 'collection' else '{}'::jsonb end as coll
    from public.user_data d
    where jsonb_typeof(d.data -> 'snapshot') = 'object' and jsonb_typeof(d.data #> '{snapshot,items}') = 'object'
      and jsonb_typeof(d.data #> '{snapshot,name}') = 'string' and jsonb_typeof(d.data #> '{snapshot,at}') = 'number'
  ), u as (
    select n.owner_key, left(n.owner_key, 16) as id, left(btrim(n.s ->> 'name'), 40) as name,
      case when jsonb_typeof(n.s -> 'mr') = 'number' and (n.s ->> 'mr')::numeric between 0 and 100
           then (n.s ->> 'mr')::numeric::integer end as mr,
      case when (n.s ->> 'at')::numeric between 1 and 1e14 then (n.s ->> 'at')::numeric::bigint else 0 end as at,
      coalesce((select jsonb_agg(z.k order by z.k) from (
          select e.key as k from jsonb_each(n.s -> 'items') e
          where jsonb_typeof(e.value) = 'array' and jsonb_typeof(e.value -> 0) = 'string'
            and (e.value ->> 0 = 'm' or (e.value ->> 0 = 'c' and jsonb_typeof(n.coll -> e.key) = 'object'
                                         and n.coll -> e.key -> 'rank40' = 'true'::jsonb))
          union all
          select e.key from jsonb_each(n.s -> 'items') e
          where jsonb_typeof(e.value) = 'array' and jsonb_typeof(e.value -> 0) = 'array' and e.value -> 0 ->> 0 = 'm'
          union all
          select e.key || ' prime' from jsonb_each(n.s -> 'items') e
          where jsonb_typeof(e.value) = 'array' and jsonb_typeof(e.value -> 1) = 'array' and e.value -> 1 ->> 0 = 'm'
        ) z), '[]'::jsonb) as done
    from snap n
  ), allp as (
    select c.owner_key, c.author_id as id, c.name, c.mr, c.at, c.done, 1 as pri
    from public.wf_collections c where c.at > 0 and c.name <> ''
    union all
    select u.owner_key, u.id, u.name, u.mr, u.at, u.done, 0 from u where u.at > 0 and u.name <> ''
  ), best as (
    select distinct on (owner_key) id, name, mr, at, done from allp order by owner_key, at desc, pri desc
  )
  select coalesce(jsonb_agg(to_jsonb(x) order by x.at desc), '[]'::jsonb)
  from (select * from best order by at desc limit 200) x
$$;
revoke all on function public.wf_put_collection(text, text, integer, bigint, jsonb) from public;
revoke all on function public.wf_set_collection_public(text, boolean) from public;
revoke all on function public.wf_collection_state(text) from public;
revoke all on function public.wf_list_collections() from public;
grant execute on function public.wf_put_collection(text, text, integer, bigint, jsonb) to anon, authenticated;
grant execute on function public.wf_set_collection_public(text, boolean) to anon, authenticated;
grant execute on function public.wf_collection_state(text) to anon, authenticated;
grant execute on function public.wf_list_collections() to anon, authenticated;

-- ---------------------------------------------------------------- 함수 권한
revoke all on function public._wf_key(text) from public, anon, authenticated;
revoke all on function public._wf_is_admin(text) from public, anon, authenticated;
revoke all on function public._wf_check_user(text, text, integer) from public, anon, authenticated;
revoke all on function public._wf_check_post(text, text, text, text, text, text, jsonb, jsonb, jsonb, integer, text)
  from public, anon, authenticated;
revoke all on function public.wf_make_admin(text) from public, anon, authenticated;

revoke all on function public.wf_whoami(text) from public;
revoke all on function public.wf_create_post(text, text, integer, text, text, text, text, text, text, jsonb, jsonb, jsonb, integer, text) from public;
revoke all on function public.wf_update_post(uuid, text, text, integer, text, text, jsonb, jsonb, jsonb, integer, text) from public;
revoke all on function public.wf_edit_post(uuid, text, text, integer, text, text, jsonb, jsonb, jsonb, integer, text, boolean) from public;
revoke all on function public._wf_diff(jsonb, jsonb) from public, anon, authenticated;
revoke all on function public._wf_log_edit() from public, anon, authenticated;
revoke all on function public.wf_delete_post(uuid, text) from public;
revoke all on function public.wf_set_pinned(uuid, text, boolean) from public;
revoke all on function public.wf_set_solved(uuid, text, boolean, uuid) from public;
revoke all on function public.wf_add_comment(uuid, text, text, integer, text) from public;
revoke all on function public.wf_delete_comment(uuid, text) from public;
revoke all on function public.wf_toggle_like(uuid, text) from public;
revoke all on function public.wf_link(text, text) from public;
revoke all on function public.wf_link_account(text, text, text, text) from public;
revoke all on function public._wf_account_ok(text, text, text) from public, anon, authenticated;
revoke all on function public._wf_move_key(text, text) from public, anon, authenticated;
revoke all on function public.wf_list_accounts(text) from public;
revoke all on function public._wf_key_of(text) from public, anon, authenticated;
revoke all on function public.wf_list_people(text) from public;
revoke all on function public.wf_set_admin(text, text, boolean) from public;
revoke all on function public.wf_set_tag(text, text, text, text) from public;
revoke all on function public.wf_check_login(text, text) from public;
revoke all on function public.wf_set_login(text, text, text) from public;
revoke all on function public.wf_find_login(text) from public;
revoke all on function public.wf_put_world(text, text, bigint, jsonb) from public;
revoke all on function public.wf_get_world() from public;
revoke all on function public.wf_reset_account(text, text) from public;
revoke all on function public.wf_set_images(uuid, text, jsonb) from public;
revoke all on function public.wf_set_files(uuid, text, jsonb) from public;
revoke all on function public.wf_load_data(text, text, text) from public;
revoke all on function public.wf_push_subscribe(text, text, jsonb) from public;
revoke all on function public.wf_push_unsubscribe(text, text) from public;
revoke all on function public.wf_save_data(text, text, integer, jsonb) from public;

grant execute on function public.wf_whoami(text) to anon, authenticated;
grant execute on function public.wf_list_people(text) to anon, authenticated;
grant execute on function public.wf_set_admin(text, text, boolean) to anon, authenticated;
grant execute on function public.wf_set_tag(text, text, text, text) to anon, authenticated;
grant execute on function public.wf_create_post(text, text, integer, text, text, text, text, text, text, jsonb, jsonb, jsonb, integer, text) to anon, authenticated;
grant execute on function public.wf_update_post(uuid, text, text, integer, text, text, jsonb, jsonb, jsonb, integer, text) to anon, authenticated;
grant execute on function public.wf_edit_post(uuid, text, text, integer, text, text, jsonb, jsonb, jsonb, integer, text, boolean) to anon, authenticated;
grant execute on function public.wf_delete_post(uuid, text) to anon, authenticated;
grant execute on function public.wf_set_pinned(uuid, text, boolean) to anon, authenticated;
grant execute on function public.wf_set_solved(uuid, text, boolean, uuid) to anon, authenticated;
grant execute on function public.wf_add_comment(uuid, text, text, integer, text) to anon, authenticated;
grant execute on function public.wf_delete_comment(uuid, text) to anon, authenticated;
grant execute on function public.wf_toggle_like(uuid, text) to anon, authenticated;
grant execute on function public.wf_link(text, text) to anon, authenticated;
grant execute on function public.wf_link_account(text, text, text, text) to anon, authenticated;
grant execute on function public.wf_list_accounts(text) to anon, authenticated;
grant execute on function public.wf_check_login(text, text) to anon, authenticated;
grant execute on function public.wf_set_login(text, text, text) to anon, authenticated;
grant execute on function public.wf_find_login(text) to anon, authenticated;
grant execute on function public.wf_put_world(text, text, bigint, jsonb) to anon, authenticated;
grant execute on function public.wf_get_world() to anon, authenticated;
grant execute on function public.wf_reset_account(text, text) to anon, authenticated;
grant execute on function public.wf_set_images(uuid, text, jsonb) to anon, authenticated;
grant execute on function public.wf_set_files(uuid, text, jsonb) to anon, authenticated;
grant execute on function public.wf_load_data(text, text, text) to anon, authenticated;
grant execute on function public.wf_push_subscribe(text, text, jsonb) to anon, authenticated;
grant execute on function public.wf_push_unsubscribe(text, text) to anon, authenticated;
grant execute on function public.wf_save_data(text, text, integer, jsonb) to anon, authenticated;

-- 프로그램이 새 함수를 바로 알아보게
notify pgrst, 'reload schema';

-- 끝! 아래에 "Success. No rows returned" 가 나오면 성공입니다.
