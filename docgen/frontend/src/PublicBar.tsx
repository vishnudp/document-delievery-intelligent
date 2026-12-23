import { ThemeFab } from "./components/ThemeFab";

/** The top of the pages that need no account: the sparkle logo of the platform, the public docs site, and the way to log in. The assistant and the theme switch float at the side. */
export function PublicBar({ page }: { page: "login" | "guide" | "delivery-guide" | "assistant-guide" | "overview" | "about" | "delivery-about" | "assistant-about" }) {
  return (
    <>
      <header className="topbar topbar--public">
        <a className="brand brand--public" href="#login" aria-label="Home of the platform, log in" title="Delivery and documentation platform"><span className="spark-logo" aria-hidden="true" /></a>
        <nav className="topnav topnav--public" aria-label="Main">
          <a href="/public/">Docs site</a>
          <a href="#login" aria-current={page === "login" ? "page" : undefined}>Log in</a>
        </nav>
      </header>
      <ThemeFab />
    </>
  );
}
