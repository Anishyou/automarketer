"use client";

import * as React from "react";
import type { UploadItem } from "@/components/assets/types";

const DURATION = 2000; // ms per file
const STAGGER = 400;
const TICK = 100;
const FAIL_AT = 60; // percent

type Pending = { name: string; size: number; thumb: string | null; error?: string };
type Row = UploadItem & { startAt: number; failAt: number | null };

let nextId = 0;

// Prototype stand-in for an upload: progress fills over ~2 s per file, staggered, in local
// state only. `fail` makes the first file of the batch stop with a retryable error.
export function useSimulatedUploads(failMessage: string, onDone: (item: UploadItem) => void) {
  const [rows, setRows] = React.useState<Row[]>([]);
  const reported = React.useRef(new Set<string>());
  const done = React.useRef(onDone);
  React.useEffect(() => {
    done.current = onDone;
  });

  const uploading = rows.some((r) => r.status === "uploading");
  React.useEffect(() => {
    if (!uploading) return;
    const timer = window.setInterval(() => {
      const now = Date.now();
      setRows((current) =>
        current.map((r) => {
          if (r.status !== "uploading") return r;
          const progress = Math.max(0, Math.min(100, ((now - r.startAt) / DURATION) * 100));
          if (r.failAt !== null && progress >= r.failAt)
            return {
              ...r,
              progress: r.failAt,
              status: "error",
              error: failMessage,
              retryable: true,
            };
          return progress >= 100 ? { ...r, progress: 100, status: "done" } : { ...r, progress };
        }),
      );
    }, TICK);
    return () => window.clearInterval(timer);
  }, [uploading, failMessage]);

  React.useEffect(() => {
    for (const r of rows) {
      if (r.status === "done" && !reported.current.has(r.id)) {
        reported.current.add(r.id);
        done.current(r);
      }
    }
  }, [rows]);

  const add = (files: Pending[], fail = false) => {
    const now = Date.now();
    let started = 0;
    const added = files.map((f): Row => {
      const valid = !f.error;
      const row: Row = {
        id: `upload-${++nextId}`,
        name: f.name,
        size: f.size,
        thumb: f.thumb,
        progress: 0,
        status: valid ? "uploading" : "error",
        error: f.error ?? null,
        retryable: false,
        startAt: now + started * STAGGER,
        failAt: valid && fail && started === 0 ? FAIL_AT : null,
      };
      if (valid) started += 1;
      return row;
    });
    setRows((current) => [...current, ...added]);
  };

  // Rows that start finished, e.g. sample photos already sent.
  const addDone = (files: Pending[]) => {
    const added = files.map((f): Row => ({
      id: `upload-${++nextId}`,
      name: f.name,
      size: f.size,
      thumb: f.thumb,
      progress: 100,
      status: "done",
      error: null,
      retryable: false,
      startAt: 0,
      failAt: null,
    }));
    added.forEach((r) => reported.current.add(r.id));
    setRows((current) => [...current, ...added]);
  };

  const retry = (id: string) =>
    setRows((current) =>
      current.map((r) =>
        r.id === id
          ? {
              ...r,
              status: "uploading",
              error: null,
              progress: 0,
              startAt: Date.now(),
              failAt: null,
            }
          : r,
      ),
    );
  const remove = (id: string) => setRows((current) => current.filter((r) => r.id !== id));
  const clear = (filter: (r: UploadItem) => boolean) =>
    setRows((current) => current.filter((r) => !filter(r)));

  return { items: rows as UploadItem[], add, addDone, retry, remove, clear };
}
