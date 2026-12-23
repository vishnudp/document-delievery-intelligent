import type { AtRule, Plugin, Rule } from "postcss";

/**
 * Light and dark by choice as well as by the computer's setting. Every `@media (prefers-color-scheme: dark)` block
 * also applies when <html data-theme="dark">, and stops applying when <html data-theme="light">.
 */
// one selector of a list (postcss splits the list without breaking :is(a, b))
const scopeOne = (t: string, root: string) => t.startsWith(":root") ? root + t.slice(5) : t.startsWith("html") ? root + t.slice(4) : `${root} ${t}`;
const scope = (r: Rule, root: string) => { r.selectors = r.selectors.map((t) => scopeOne(t.trim(), root)); };

export function themeSwitch(): Plugin {
  return {
    postcssPlugin: "theme-switch",
    Once(css) {
      css.walkAtRules("media", (at: AtRule) => {
        if (!/prefers-color-scheme:\s*dark/.test(at.params) || (at as AtRule & { done?: boolean }).done) return;
        const chosen = at.clone({ params: at.params.replace(/\(\s*prefers-color-scheme:\s*dark\s*\)/, "all") });
        chosen.walkRules((r: Rule) => { if (r.parent?.type !== "atrule" || (r.parent as AtRule).name !== "keyframes") scope(r, ':root[data-theme="dark"]'); });
        at.walkRules((r: Rule) => { if (r.parent?.type !== "atrule" || (r.parent as AtRule).name !== "keyframes") scope(r, ':root:not([data-theme="light"])'); });
        (at as AtRule & { done?: boolean }).done = true;
        const params = chosen.params.replace(/^all\s+and\s+|\s+and\s+all$/g, "").trim();
        if (params === "all" || params === "") at.after(chosen.nodes ?? []); else { chosen.params = params; at.after(chosen); }
      });
    },
  };
}
themeSwitch.postcss = true;
