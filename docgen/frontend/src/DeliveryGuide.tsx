import { GuidePage, withPictures } from "./Guide";
import text from "./guide/delivery/how-to-use.md?raw";
import overview from "./guide/platform.md?raw";
import agileCycle from "./guide/agile-cycle.md?raw";
import { glossaryText } from "./glossary";
import demoText from "./guide/demo-walkthrough.md?raw";

/** How to use Delivery Intelligence, the second vertical. The text is guide/delivery/how-to-use.md. */
export const DeliveryGuide = () => <GuidePage text={withPictures(text)} file="how-to-use-delivery.html" title="How to use Delivery Intelligence" />;

/** Both verticals and how they are connected. The text is guide/platform.md. */
export const PlatformGuide = () => <GuidePage text={overview} file="platform.html" title="The platform: two verticals" />;
import assistantText from "./guide/assistant.md?raw";
import deliveryAbout from "./guide/delivery/what-it-can-do.md?raw";
import assistantAbout from "./guide/assistant-what-it-can-do.md?raw";
export const AssistantGuide = () => <GuidePage text={withPictures(assistantText)} file="how-to-use-assistant.html" title="How to use the Assistant" />;

/** What Delivery Intelligence can do, for people who do not know it yet. Needs no account. The text is guide/delivery/what-it-can-do.md. */
export const DeliveryAbout = () => <GuidePage text={deliveryAbout} file="what-delivery-can-do.html" title="What Delivery Intelligence can do" />;

/** What the Assistant can do. Needs no account. The text is guide/assistant-what-it-can-do.md. */
export const AssistantAbout = () => <GuidePage text={assistantAbout} file="what-the-assistant-can-do.html" title="What the Assistant can do" />;

/** The whole agile cycle, from project to incident and back, and where each step is done. The text is guide/agile-cycle.md. */
export const AgileCycleGuide = () => <GuidePage text={agileCycle} file="agile-cycle.html" title="Agile process intelligence: the complete cycle" />;

/** The words of the platform; the same text as the hover help (glossary.tsx). */
export const GlossaryGuide = () => <GuidePage text={glossaryText()} file="glossary.html" title="Glossary" />;

/** A 10-minute demo of the whole cycle, with what to prepare and what to say. The text is guide/demo-walkthrough.md. */
export const DemoGuide = () => <GuidePage text={demoText} file="demo-walkthrough.html" title="Demo walkthrough" />;
