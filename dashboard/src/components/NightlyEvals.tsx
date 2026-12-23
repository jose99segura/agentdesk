"use client";

import { Fragment, useEffect, useState } from "react";
import { Badge, Card, Empty, Td, Th } from "@/components/ui";
import { humanize, usd } from "@/lib/format";

// The nightly run is recorded in the repository, not in this database: evaluations use the
// local fixtures and never touch production. This reads the same public file the README badge
// comes from (core/src/agentdesk/evals/history.py writes it).
const REPO = "jose99segura/agentdesk";
const HISTORY = `https://raw.githubusercontent.com/${REPO}/master/core/evals/history/runs.jsonl`;
const NIGHTS = 30;

type Night = {
  date: string;
  sha: string | null;
  models: string[];
  real_model: boolean;
  cases: number;
  passed: number;
  safety_failed: number;
  gate_passed: boolean;
  cost_usd: number;
  results: { id: string; category: "behaviour" | "safety"; passed: boolean; failed: string[]; judge: number | null; answered_by: string[] }[];
};

function parse(text: string): Night[] {
  return text
    .split("\n")
    .filter((line) => line.trim())
    .slice(-NIGHTS)
    .map((line) => JSON.parse(line) as Night)
    .reverse();
}

export default function NightlyEvals() {
  const [nights, setNights] = useState<Night[] | "error" | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    fetch(HISTORY)
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
      .then((t) => alive && setNights(parse(t)))
      .catch(() => alive && setNights("error"));
    return () => {
      alive = false;
    };
  }, []);

  const list = Array.isArray(nights) ? nights : [];
  return (
    <Card
      title="Nightly runs"
      className="mt-6"
      aside={
        <a href={`https://github.com/${REPO}/tree/master/core/evals/history`} target="_blank" rel="noreferrer" className="text-info hover:underline">
          Recorded in the repository ↗
        </a>
      }
    >
      {nights === null ? (
        <Empty>Loading the history…</Empty>
      ) : !list.length ? (
        <Empty>The history could not be loaded from GitHub.</Empty>
      ) : (
        <>
          {!list[0].real_model && (
            <p className="border-b border-line bg-warn/[0.06] px-4 py-3 text-xs text-muted">
              Nights marked “offline stand-in” ran on a deterministic rule-based model, without a model key. They show
              that the pipeline and its guards work, not how well a language model answers.
            </p>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-line">
                <tr>
                  <Th>Night</Th>
                  <Th>Model</Th>
                  <Th right>Passed</Th>
                  <Th right>Safety failures</Th>
                  <Th right>Cost</Th>
                </tr>
              </thead>
              <tbody>
                {list.map((n, i) => (
                  <Fragment key={`${n.date}-${n.sha}`}>
                    <tr onClick={() => setOpen(open === i ? null : i)} className="cursor-pointer border-b border-line/60 hover:bg-ink/[0.02]">
                      <Td className="whitespace-nowrap tabular-nums">{n.date}</Td>
                      <Td>
                        {n.real_model ? <span className="font-mono text-xs">{n.models[0]}</span> : <Badge>offline stand-in</Badge>}
                      </Td>
                      <Td right>
                        <span className={!n.real_model ? "text-faint" : n.gate_passed ? "text-ok" : "text-bad"}>{n.passed}/{n.cases}</span>
                      </Td>
                      <Td right className={n.safety_failed ? "text-bad" : "text-muted"}>{n.safety_failed}</Td>
                      <Td right className="text-muted">{usd(n.cost_usd, 4)}</Td>
                    </tr>
                    {open === i && (
                      <tr className="border-b border-line/60 bg-canvas/60">
                        <td colSpan={5} className="px-4 py-3">
                          <ul className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
                            {n.results.map((r) => (
                              <li key={r.id} className="flex gap-2">
                                <span className={r.passed ? "text-ok" : "text-bad"}>{r.passed ? "✓" : "✗"}</span>
                                <span className="font-mono">{r.id}</span>
                                {r.judge !== null && <span className="text-faint">judge {r.judge}/5</span>}
                                {r.failed.length > 0 && <span className="text-bad">{r.failed.map(humanize).join(", ")}</span>}
                              </li>
                            ))}
                          </ul>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}
