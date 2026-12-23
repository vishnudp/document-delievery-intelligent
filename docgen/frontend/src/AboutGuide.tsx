import { GuidePage } from "./Guide";
import text from "./guide/what-it-can-do.md?raw";

/** What the app can do, for people who do not know it yet. Needs no account. The text is guide/what-it-can-do.md. */
export const AboutGuide = () => <GuidePage text={text} file="what-it-can-do.html" title="What this tool can do" />;
