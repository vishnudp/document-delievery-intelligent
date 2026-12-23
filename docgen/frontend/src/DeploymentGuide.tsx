import { GuidePage } from "./Guide";
import text from "./guide/deployment.md?raw";

/** How to run the app on a server. A file of its own, so the public site does not carry it. The text is guide/deployment.md. */
export const DeploymentGuide = () => <GuidePage text={text} file="deployment-guide.html" title="Deployment guide" />;
