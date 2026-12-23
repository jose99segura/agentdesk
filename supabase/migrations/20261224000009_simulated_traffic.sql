-- Simulated traffic that can run every day without piling up.
--
-- `expired`: a proposal nobody decided in time. It is closed without executing anything.
alter type proposal_status add value if not exists 'expired';

-- Old simulated tickets are dropped so the demo stays inside a small database. Only `sim-`
-- tickets, never one with a proposal a person approved. The API role has no delete grant on
-- these tables: it can only call this function.
create or replace function prune_simulated_traffic(keep_days integer) returns integer
language plpgsql security definer set search_path = public as $$
declare
  doomed uuid[];
begin
  if keep_days < 7 then
    raise exception 'keep_days must be at least 7';
  end if;
  select array_agg(t.id) into doomed
    from tickets t
   where t.external_id like 'sim-%'
     and t.created_at < now() - make_interval(days => keep_days)
     and not exists (select 1 from jobs j
                      where j.ticket_id = t.id and j.status in ('queued', 'running'))
     and not exists (select 1 from proposals p
                      where p.ticket_id = t.id and p.status in ('approved', 'executed'))
     and not exists (select 1 from outbound_messages m where m.ticket_id = t.id);
  if doomed is null then
    return 0;
  end if;
  delete from proposals where ticket_id = any(doomed);
  delete from runs where ticket_id = any(doomed);      -- run_steps go with them
  delete from jobs where ticket_id = any(doomed);
  delete from tickets where id = any(doomed);
  insert into audit_log (actor, action, subject, detail)
  values ('system:retention', 'pruned_simulated', 'sim-*',
          jsonb_build_object('tickets', cardinality(doomed), 'keep_days', keep_days));
  return cardinality(doomed);
end $$;

revoke all on function prune_simulated_traffic(integer) from public, anon, authenticated;
grant execute on function prune_simulated_traffic(integer) to desk_api;
