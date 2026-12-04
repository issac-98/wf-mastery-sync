-- =====================================================================
-- 휴대폰 알림(웹 푸시) 10분마다 보내기 — setup.sql(v16)을 실행하고 Edge Function push 를 배포한 다음 한 번만 실행
-- Supabase → SQL Editor → New query → 이 파일 내용을 붙여 넣기 → Run   (여러 번 실행해도 괜찮습니다)
-- 끄려면: select cron.unschedule('wf-push');
-- =====================================================================
create extension if not exists pg_cron;
create extension if not exists pg_net;

select cron.unschedule(jobid) from cron.job where jobname = 'wf-push';
select cron.schedule('wf-push', '*/10 * * * *', $$
  select net.http_post(
    url := 'https://vqsbqnngvmjsprsnnowi.supabase.co/functions/v1/push',
    headers := '{"Content-Type": "application/json"}'::jsonb,
    body := '{}'::jsonb,
    timeout_milliseconds := 60000
  );
$$);

-- 끝! 아래에 jobid 숫자가 나오면 성공입니다.
