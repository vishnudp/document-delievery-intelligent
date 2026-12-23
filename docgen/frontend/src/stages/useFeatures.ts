import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { DocType, Feature, StageRun } from "../types";

/** Features for the run, reloaded whenever the step's status changes or after an edit. */
export function useFeatures(runId: string, stage: StageRun | undefined) {
  const [features, setFeatures] = useState<Feature[]>([]);
  const [docTypes, setDocTypes] = useState<DocType[]>([]);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    try {
      const r = await api.features(runId);
      setFeatures(r.features);
      setDocTypes(r.document_types);
      setVersion((v) => v + 1);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [runId]);
  useEffect(() => { if (stage?.status !== "running") reload(); }, [reload, stage?.status, stage?.attempt]);
  return { features, docTypes, reload, version, error, setError };
}

export function useAction(onAfter: () => Promise<void>, setError: (e: string | null) => void) {
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await onAfter();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { busy, run };
}
