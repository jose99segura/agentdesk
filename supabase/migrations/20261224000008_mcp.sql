-- desk_mcp: the role behind the MCP server (`agentdesk mcp`).
--
-- An MCP client is somebody else's model. It gets a role that can read and nothing else, so
-- no tool, prompt or injected ticket text can create, decide or send anything through it.
-- Login password is set outside migrations (supabase/seed.sql in local dev).

do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'desk_mcp') then
    create role desk_mcp nologin;
  end if;
end $$;

-- A second line of defence: every transaction starts read-only, whatever the grants say.
alter role desk_mcp set default_transaction_read_only = on;

grant usage on schema public to desk_mcp;
grant select on customers, products, orders, order_items, refunds, agents,
  tickets, jobs, runs, run_steps, proposals to desk_mcp;
grant select on dashboard_kpis to desk_mcp;

do $$
declare t text;
begin
  foreach t in array array['customers','products','orders','order_items','refunds','agents',
    'tickets','jobs','runs','run_steps','proposals']
  loop
    execute format('create policy mcp_read on %I for select to desk_mcp using (true)', t);
  end loop;
end $$;
