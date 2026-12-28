import s from "./ui.module.css";

export type ChainNode = { label: string; bad?: string | null };

/** The model chain: the first model of a tier, then its backups, linked. It is
 *  the one signature detail of the console, so only a TIER draws it (§4.4).
 *  `bad` says why a model cannot answer now. */
export function Chain({ nodes }: { nodes: ChainNode[] }) {
  if (nodes.length === 0) return null;
  return (
    <ol className={s.chain}>
      {nodes.map((n, i) => (
        <li key={`${i}-${n.label}`} className={n.bad ? s.nodeBad : s.node} data-tip={n.bad ?? undefined}>
          {n.label}
          {n.bad && <span className={s.hidden}>, {n.bad}</span>}
        </li>
      ))}
    </ol>
  );
}
