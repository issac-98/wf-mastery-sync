-- 워프레임 도우미: 빌드(모딩·샤드) 공유용 설정
-- Supabase → SQL Editor → New query → 이 내용을 전부 붙여 넣고 Run. 여러 번 실행해도 괜찮습니다.
--
-- 보안 방식
--  * 누구나 읽을 수 있지만, 쓰기는 아래 함수(rpc)로만 됩니다. 표에 직접 쓰기·고치기·지우기는 막혀 있습니다.
--  * 프로그램마다 무작위 비밀값을 만들어 두고, 서버에는 그 해시만 저장합니다.
--    그래서 내가 올린 빌드·댓글만 고치거나 지울 수 있습니다. (해시 열은 읽기 권한도 없음)
--  * 같은 프로그램에서 1시간에 빌드 10개, 댓글 30개까지만 올릴 수 있습니다 (도배 방지).

-- ---------------------------------------------------------------- 표
create table if not exists public.builds (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  author        text not null check (char_length(author) between 1 and 24),
  owner_hash    text not null,
  item_key      text not null check (char_length(item_key) between 1 and 80),
  item_name     text not null check (char_length(item_name) between 1 and 80),
  slot          text not null check (slot in ('warframe', 'primary', 'secondary', 'melee')),
  title         text not null check (char_length(title) between 1 and 60),
  build         jsonb not null default '{}'::jsonb check (pg_column_size(build) < 8000),
  notes         text not null default '' check (char_length(notes) <= 2000),
  likes         integer not null default 0,
  comment_count integer not null default 0
);
create index if not exists builds_item_idx on public.builds (item_key, likes desc, created_at desc);
create index if not exists builds_recent_idx on public.builds (created_at desc);
create index if not exists builds_owner_idx on public.builds (owner_hash, created_at desc);

create table if not exists public.build_comments (
  id          uuid primary key default gen_random_uuid(),
  build_id    uuid not null references public.builds (id) on delete cascade,
  created_at  timestamptz not null default now(),
  author      text not null check (char_length(author) between 1 and 24),
  owner_hash  text not null,
  body        text not null check (char_length(body) between 1 and 500)
);
create index if not exists build_comments_build_idx on public.build_comments (build_id, created_at);
create index if not exists build_comments_owner_idx on public.build_comments (owner_hash, created_at desc);

create table if not exists public.build_likes (
  build_id    uuid not null references public.builds (id) on delete cascade,
  voter_hash  text not null,
  created_at  timestamptz not null default now(),
  primary key (build_id, voter_hash)
);

-- ---------------------------------------------------------------- 권한: 읽기만 (해시 열 제외)
alter table public.builds enable row level security;
alter table public.build_comments enable row level security;
alter table public.build_likes enable row level security;

drop policy if exists "anyone can read builds" on public.builds;
create policy "anyone can read builds" on public.builds for select to anon, authenticated using (true);
drop policy if exists "anyone can read comments" on public.build_comments;
create policy "anyone can read comments" on public.build_comments for select to anon, authenticated using (true);

revoke all on public.builds, public.build_comments, public.build_likes from anon, authenticated;
grant select (id, created_at, updated_at, author, item_key, item_name, slot, title, build, notes, likes, comment_count)
  on public.builds to anon, authenticated;
grant select (id, build_id, created_at, author, body) on public.build_comments to anon, authenticated;

-- ---------------------------------------------------------------- 함수 (쓰기는 전부 여기로)
create or replace function public.wfms_hash(p_secret text) returns text
language sql immutable set search_path = public as $$
  select encode(sha256(convert_to(coalesce(p_secret, ''), 'UTF8')), 'hex')
$$;
revoke execute on function public.wfms_hash(text) from public, anon, authenticated;

create or replace function public.wfms_check_secret(p_secret text) returns text
language plpgsql set search_path = public as $$
begin
  if char_length(coalesce(p_secret, '')) < 32 then
    raise exception '프로그램 식별값이 올바르지 않습니다.';
  end if;
  return public.wfms_hash(p_secret);
end $$;
revoke execute on function public.wfms_check_secret(text) from public, anon, authenticated;

create or replace function public.save_build(
  p_secret text, p_author text, p_item_key text, p_item_name text, p_slot text,
  p_title text, p_build jsonb, p_notes text, p_id uuid default null
) returns uuid
language plpgsql security definer set search_path = public as $$
declare
  h text := public.wfms_check_secret(p_secret);
  v_id uuid;
begin
  if p_id is null then
    if (select count(*) from builds where owner_hash = h and created_at > now() - interval '1 hour') >= 10 then
      raise exception '너무 자주 올렸습니다. 잠시 뒤에 다시 해 주세요.';
    end if;
    insert into builds (author, owner_hash, item_key, item_name, slot, title, build, notes)
    values (btrim(p_author), h, lower(btrim(p_item_key)), btrim(p_item_name), p_slot, btrim(p_title),
            coalesce(p_build, '{}'::jsonb), coalesce(p_notes, ''))
    returning id into v_id;
  else
    update builds
       set author = btrim(p_author), item_key = lower(btrim(p_item_key)), item_name = btrim(p_item_name),
           slot = p_slot, title = btrim(p_title), build = coalesce(p_build, '{}'::jsonb),
           notes = coalesce(p_notes, ''), updated_at = now()
     where id = p_id and owner_hash = h
    returning id into v_id;
    if v_id is null then
      raise exception '내가 올린 빌드만 고칠 수 있습니다.';
    end if;
  end if;
  return v_id;
end $$;

create or replace function public.delete_build(p_secret text, p_id uuid) returns boolean
language plpgsql security definer set search_path = public as $$
declare h text := public.wfms_check_secret(p_secret);
begin
  delete from builds where id = p_id and owner_hash = h;
  if not found then
    raise exception '내가 올린 빌드만 지울 수 있습니다.';
  end if;
  return true;
end $$;

create or replace function public.add_comment(p_secret text, p_author text, p_build_id uuid, p_body text) returns uuid
language plpgsql security definer set search_path = public as $$
declare
  h text := public.wfms_check_secret(p_secret);
  v_id uuid;
begin
  if (select count(*) from build_comments where owner_hash = h and created_at > now() - interval '1 hour') >= 30 then
    raise exception '댓글을 너무 자주 달았습니다. 잠시 뒤에 다시 해 주세요.';
  end if;
  insert into build_comments (build_id, author, owner_hash, body)
  values (p_build_id, btrim(p_author), h, btrim(p_body))
  returning id into v_id;
  update builds set comment_count = comment_count + 1 where id = p_build_id;
  return v_id;
end $$;

create or replace function public.delete_comment(p_secret text, p_id uuid) returns boolean
language plpgsql security definer set search_path = public as $$
declare
  h text := public.wfms_check_secret(p_secret);
  v_build uuid;
begin
  delete from build_comments where id = p_id and owner_hash = h returning build_id into v_build;
  if v_build is null then
    raise exception '내가 단 댓글만 지울 수 있습니다.';
  end if;
  update builds set comment_count = greatest(0, comment_count - 1) where id = v_build;
  return true;
end $$;

create or replace function public.toggle_like(p_secret text, p_build_id uuid) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  h text := public.wfms_check_secret(p_secret);
  v_liked boolean;
  v_likes integer;
begin
  delete from build_likes where build_id = p_build_id and voter_hash = h;
  if found then
    v_liked := false;
    update builds set likes = greatest(0, likes - 1) where id = p_build_id returning likes into v_likes;
  else
    insert into build_likes (build_id, voter_hash) values (p_build_id, h);
    v_liked := true;
    update builds set likes = likes + 1 where id = p_build_id returning likes into v_likes;
  end if;
  return jsonb_build_object('liked', v_liked, 'likes', coalesce(v_likes, 0));
end $$;

create or replace function public.liked_builds(p_secret text) returns setof uuid
language sql stable security definer set search_path = public as $$
  select build_id from build_likes where voter_hash = public.wfms_hash(p_secret)
$$;

grant execute on function public.save_build(text, text, text, text, text, text, jsonb, text, uuid) to anon, authenticated;
grant execute on function public.delete_build(text, uuid) to anon, authenticated;
grant execute on function public.add_comment(text, text, uuid, text) to anon, authenticated;
grant execute on function public.delete_comment(text, uuid) to anon, authenticated;
grant execute on function public.toggle_like(text, uuid) to anon, authenticated;
grant execute on function public.liked_builds(text) to anon, authenticated;

-- PostgREST가 새 표·함수를 바로 알아보게
notify pgrst, 'reload schema';
