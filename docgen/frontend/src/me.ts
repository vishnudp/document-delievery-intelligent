import { createContext, useContext } from "react";
import type { Me } from "./types";

const NOBODY: Me = { mode: "local", user: null, display_name: null, is_admin: false, is_platform_admin: false, organisation: null, organisations: [], roles: {}, titles: {}, can: {} };
export const MeContext = createContext<{ me: Me; reload: () => Promise<void> }>({ me: NOBODY, reload: async () => undefined });
export const useMe = () => useContext(MeContext);

/** The names of the roles somebody has in a project. */
export const rolesIn = (me: Me, wsId: string | null | undefined): string[] => (wsId && me.titles[wsId]) || [];
/** Whether one of their roles has a permission (the keys of backend/app/roles.py). The server checks again. */
export const may = (me: Me, wsId: string | null | undefined, permission: string) => (me.mode === "password" && me.is_admin) || (!!wsId && (me.can[wsId] ?? []).includes(permission));
/** May see drafts and steps. Without sign-in the app shows everything; what a person may do is checked when they do it. */
export const canWork = (me: Me, wsId: string | null | undefined) => me.mode === "local" || may(me, wsId, "see");
export const canWorkSomewhere = (me: Me) => me.mode === "local" || me.is_admin || Object.keys(me.can).some((w) => canWork(me, w));
