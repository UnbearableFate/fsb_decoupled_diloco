import type { ReactNode } from "react";

type ReferenceKind = "class" | "function" | "method";

function slugId(value: string): string {
  return value.replaceAll(/[^A-Za-z0-9_-]/g, "-").toLowerCase();
}

export function apiReferenceHref({
  module,
  symbol,
  owner,
  kind = "function",
}: {
  module: string;
  symbol?: string;
  owner?: string;
  kind?: ReferenceKind;
}): string {
  const route = `/reference/${module.replaceAll(".", "/")}`;
  if (!symbol) return route;
  if (kind === "class") return `${route}#${slugId(`class-${symbol}`)}`;
  return `${route}#${slugId(owner ? `${owner}-${symbol}` : symbol)}`;
}

export function CodeReference({
  module,
  symbol,
  owner,
  kind,
  children,
}: {
  module: string;
  symbol?: string;
  owner?: string;
  kind?: ReferenceKind;
  children?: ReactNode;
}) {
  const label = children ?? (owner && symbol ? `${owner}.${symbol}` : symbol ?? module);
  return (
    <a
      className="code-reference"
      href={apiReferenceHref({ module, symbol, owner, kind })}
    >
      <code>{label}</code>
    </a>
  );
}
