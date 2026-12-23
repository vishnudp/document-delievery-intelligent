import type { ReactNode } from "react";
import { EXTRAS as code } from "./code";
import { EXTRAS as operations } from "./operations";
import { EXTRAS as pipeline } from "./pipeline";
import { EXTRAS as planning } from "./planning";
import { EXTRAS as repo } from "./repo";
import { EXTRAS as assist } from "./assist";
import { EXTRAS as tests } from "./tests";
import { EXTRAS as productivity } from "./productivity";
import { EXTRAS as devopsBuilds } from "./devops_builds";
import { EXTRAS as devopsDeploy } from "./devops_deploy";
import { EXTRAS as devopsRelease } from "./devops_release";
import { EXTRAS as devopsEnv } from "./devops_env";
import { EXTRAS as prodObservability } from "./prod_observability";
import { EXTRAS as prodIncidents } from "./prod_incidents";
import { EXTRAS as prodDefects } from "./prod_defects";

/*
 * The forms that put records in for the insights of engineering and operations (connectors, uploads, environments, incidents,
 * test suites…), one file per group, as on the server (backend/app/delivery/intel/). Each is shown under the insight it feeds.
 */
const ALL = { ...planning, ...code, ...pipeline, ...operations, ...repo, ...assist, ...tests, ...productivity, ...devopsBuilds, ...devopsDeploy, ...devopsRelease, ...devopsEnv, ...prodObservability, ...prodIncidents, ...prodDefects };

export function extrasFor(ws: string, can: Set<string>, onChanged: () => void): Record<string, ReactNode> {
  return Object.fromEntries(Object.entries(ALL).map(([k, C]) => [k, <C key={k} ws={ws} can={can} onChanged={onChanged} />]));
}
