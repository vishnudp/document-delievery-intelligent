import type { ModelInfo } from "../types";
import { useModels } from "./ModelPicker";

/** The models that can do a task in this project, and the one that does it when nobody chooses. */
export function useTask(workspaceId: string, route: string): { models: ModelInfo[]; automatic: string | null } {
  const { models, automatic } = useModels(workspaceId, route);
  return { models: models.filter((m) => !m.why), automatic };
}
